from dataclasses import dataclass, field
from importlib.resources import files
import json
import sqlite3
from uuid import uuid4

import httpx
from agents.memory import Session

SCHEMA = files("floodlight_ask").joinpath("d1-schema.sql")
DAY = ("SELECT count(*) FROM ask_turns AS t JOIN ask_conversations AS c ON c.id = t.conversation_id "
       "WHERE c.user_id = ? AND t.created_at >= date('now')")
SAVED = "EXISTS (SELECT 1 FROM ask_turns WHERE conversation_id = ? AND n = ?)"


class UnknownConversation(LookupError):
    pass


class Rejected(Exception):
    def __init__(self, code):
        self.code = code


class TurnSession(Session):
    def __init__(self, conversation, items):
        self.session_id = str(conversation)
        self.items = list(items)

    async def get_items(self, limit=None):
        return self.items[:] if limit is None else self.items[-limit:] if limit > 0 else []

    async def add_items(self, items):
        self.items.extend(items)

    async def pop_item(self):
        return self.items.pop() if self.items else None

    async def clear_session(self):
        self.items.clear()


@dataclass
class Conversation:
    id: object
    user: object
    revision: str | None = None
    turns: list = field(default_factory=list)
    items: list = field(default_factory=list)
    registry: dict = field(default_factory=dict)
    day: int = 0

    def session(self):
        return TurnSession(self.id, self.items)


def sqlite_transport(path=":memory:", *, log=None):
    db = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
    db.row_factory = sqlite3.Row
    db.executescript(SCHEMA.read_text(encoding="utf-8"))

    def handle(request):
        batch = json.loads(request.content)["batch"]
        if log is not None:
            log.append(batch)
        db.execute("BEGIN")
        try:
            results = [{"results": [dict(row) for row in db.execute(q["sql"], q["params"])]} for q in batch]
        except sqlite3.IntegrityError as exc:
            db.execute("ROLLBACK")
            return httpx.Response(400, json={"success": False, "result": [], "errors": [{"code": 7500, "message": str(exc)}]})
        except Exception:
            db.execute("ROLLBACK")
            raise
        db.execute("COMMIT")
        return httpx.Response(200, json={"success": True, "result": results, "errors": []})

    return db, httpx.MockTransport(handle)


class D1Client:
    def __init__(self, account, database, token, transport=None):
        self.url = f"https://api.cloudflare.com/client/v4/accounts/{account}/d1/database/{database}/query"
        self.client = httpx.AsyncClient(headers={"Authorization": f"Bearer {token}"}, timeout=10, transport=transport)

    async def query(self, *statements):
        response = await self.client.post(self.url, json={"batch": [{"sql": sql, "params": params} for sql, params in statements]})
        if response.status_code == 400 and "UNIQUE constraint failed" in response.text:
            raise Rejected("unavailable")
        response.raise_for_status()
        return [result["results"] for result in response.json()["result"]]


class D1Store(D1Client):
    def __init__(self, account, database, token, day_limit, transport=None):
        super().__init__(account, database, token, transport)
        self.day_limit = day_limit

    @classmethod
    def local(cls, day_limit=40):
        _, transport = sqlite_transport()
        return cls("local", "local", "local", day_limit, transport=transport)

    async def load(self, user, identifier, *, include_session=True, questions_only=False):
        cid = str(identifier)
        chat_columns = "revision, items, registry" if include_session else "1"
        turn_columns = "question" if questions_only else "question, subject, answer"
        owner, turns, day = await self.query(
            (f"SELECT {chat_columns} FROM ask_conversations WHERE id = ? AND user_id = ?", [cid, user]),
            (f"SELECT {turn_columns} FROM ask_turns WHERE conversation_id = ? ORDER BY n", [cid]),
            (f"SELECT ({DAY}) AS day", [user]),
        )
        if not owner:
            raise UnknownConversation
        chat = Conversation(identifier, user, turns=turns, day=day[0]["day"])
        if include_session:
            row = owner[0]
            chat.revision = row["revision"]
            chat.items = json.loads(row["items"])
            chat.registry = json.loads(row["registry"])
        if not questions_only:
            for turn in turns:
                turn["subject"] = json.loads(turn["subject"])
                turn["answer"] = json.loads(turn["answer"])
        return chat

    async def open(self, user, identifier):
        if identifier:
            return await self.load(user, identifier, questions_only=True)
        [[row]] = await self.query((f"SELECT ({DAY}) AS day", [user]))
        return Conversation(uuid4(), user, day=row["day"])

    async def get(self, user, identifier, *, include_session=True):
        chat = await self.load(user, identifier, include_session=include_session)
        return chat, chat.day

    async def save(self, chat, question, subject, answer, revision, items, registry):
        cid, n, user = str(chat.id), answer["turn"], chat.user
        # Even at quota, duplicates must hit the primary key constraint.
        # Otherwise the later EXISTS checks mistake another request's turn for ours.
        *_, [row] = await self.query(
            ("INSERT INTO ask_turns (conversation_id, n, question, subject, answer, revision) "
             f"SELECT ?, ?, ?, ?, ?, ? WHERE ({DAY}) < ? OR {SAVED}",
             [cid, n, question, json.dumps(subject), json.dumps(answer), revision, user, self.day_limit, cid, n]),
            (f"INSERT INTO ask_conversations (id, user_id, revision, items, registry) SELECT ?, ?, ?, ?, ? WHERE {SAVED} "
             "ON CONFLICT (id) DO UPDATE SET revision = excluded.revision, items = excluded.items, registry = excluded.registry",
             [cid, user, revision, json.dumps(items), json.dumps(registry), cid, n]),
            (f"SELECT {SAVED} AS saved, ({DAY}) AS day", [cid, n, user]),
        )
        if not row["saved"]:
            raise Rejected("day_limit")
        return row["day"]
