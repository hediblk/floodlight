import asyncio
import json
import sqlite3
from pathlib import Path

import pytest

httpx = pytest.importorskip("httpx")
store_module = pytest.importorskip("floodlight_ask.store")

SCHEMA = Path(__file__).parents[1] / "sql" / "d1-schema.sql"


def fake_d1():
    # A real SQLite behind D1's HTTP batch shape: each batch is one transaction.
    db = sqlite3.connect(":memory:", isolation_level=None)
    db.row_factory = sqlite3.Row
    db.executescript(SCHEMA.read_text())
    calls = []

    def handle(request):
        batch = json.loads(request.content)["batch"]
        calls.append(batch)
        db.execute("BEGIN")
        try:
            results = [{"results": [dict(row) for row in db.execute(q["sql"], q["params"])]} for q in batch]
        except sqlite3.IntegrityError as exc:
            db.execute("ROLLBACK")
            return httpx.Response(400, json={"success": False, "result": [],
                                             "errors": [{"code": 7500, "message": str(exc)}]})
        db.execute("COMMIT")
        return httpx.Response(200, json={"success": True, "result": results, "errors": []})

    return db, calls, httpx.MockTransport(handle)


def make(day_limit=40):
    db, calls, transport = fake_d1()
    return store_module.D1Store("acct", "db", "token", day_limit, transport=transport), db, calls


async def turn(store, user, identifier=None, question="q", items=None):
    async with store.open(user, identifier) as chat:
        answer = {"conversation_id": str(chat.id), "turn": len(chat.turns) + 1, "text": question}
        await store.save(chat, question, {"kind": "cl"}, answer, "rev1", items or [question],
                         {"facts": {question: 1}})
        return chat.id


def test_session_round_trip_and_counts():
    store, _, calls = make()

    async def run():
        chat_id = await turn(store, "user_a", question="first")
        await turn(store, "user_a", chat_id, question="second", items=["first", "second"])
        chat, day = await store.get("user_a", chat_id)
        return chat, day

    chat, day = asyncio.run(run())
    assert [t["question"] for t in chat.turns] == ["first", "second"]
    assert chat.turns[0]["subject"] == {"kind": "cl"} and chat.turns[1]["answer"]["turn"] == 2
    assert chat.items == ["first", "second"] and chat.registry == {"facts": {"second": 1}}
    assert chat.revision == "rev1" and day == 2
    assert len(calls) == 5  # two calls per turn, one per restore


def test_other_user_cannot_read_or_continue_a_chat():
    store, _, _ = make()
    chat_id = asyncio.run(turn(store, "user_a"))

    with pytest.raises(store_module.UnknownConversation):
        asyncio.run(store.get("user_b", chat_id))
    with pytest.raises(store_module.UnknownConversation):
        asyncio.run(turn(store, "user_b", chat_id))


def test_day_limit_rechecked_at_save_writes_nothing():
    store, db, _ = make(day_limit=1)

    async def run():
        # Both turns pass the pre-turn check before either is saved.
        async with store.open("user_a", None) as first, store.open("user_a", None) as second:
            assert first.day == second.day == 0
            answer = {"turn": 1}
            assert await store.save(first, "q", None, answer, "rev", ["a"], {}) == 1
            with pytest.raises(store_module.Rejected) as rejected:
                await store.save(second, "q", None, answer, "rev", ["b"], {})
            return first.id, second.id, rejected.value.code

    first_id, second_id, code = asyncio.run(run())
    assert code == "day_limit"
    for table, column in [("ask_turns", "conversation_id"), ("ask_conversations", "id"),
                          ("ask_agent_sessions", "conversation_id")]:
        assert db.execute(f"SELECT count(*) FROM {table} WHERE {column} = ?", [str(second_id)]).fetchone()[0] == 0
    assert asyncio.run(store.get("user_a", first_id))[1] == 1


def test_concurrent_duplicate_turn_loses_cleanly():
    store, _, _ = make()
    chat_id = asyncio.run(turn(store, "user_a", question="first"))

    async def run():
        async with store.open("user_a", chat_id) as one, store.open("user_a", chat_id) as two:
            answer = {"turn": len(one.turns) + 1}
            await store.save(one, "winner", None, answer, "rev", ["winner"], {"w": 1})
            with pytest.raises(store_module.Rejected) as rejected:
                await store.save(two, "loser", None, answer, "rev", ["loser"], {"l": 1})
            return rejected.value.code

    assert asyncio.run(run()) == "unavailable"
    chat, day = asyncio.run(store.get("user_a", chat_id))
    assert [t["question"] for t in chat.turns] == ["first", "winner"]
    assert chat.items == ["winner"] and chat.registry == {"w": 1} and day == 2
