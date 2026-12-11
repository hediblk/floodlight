import asyncio
import json
from collections import defaultdict
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from uuid import uuid4

import httpx
from agents.memory import Session


def today():
    return datetime.now(UTC).date()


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

    def append(self, question, subject, answer, revision, items, registry):
        self.turns.append({"question": question, "subject": subject, "answer": answer, "day": today()})
        self.revision, self.items, self.registry = revision, items, registry


class MemoryStore:
    def __init__(self):
        self.chats = {}
        self.users = defaultdict(asyncio.Lock)

    def owned(self, user, identifier):
        chat = self.chats.get(identifier)
        if chat is None or chat.user != user:
            raise UnknownConversation
        return chat

    @asynccontextmanager
    async def open(self, user, identifier):
        async with self.users[user]:
            chat = self.owned(user, identifier) if identifier else Conversation(uuid4(), user)
            yield chat

    async def get(self, user, identifier):
        return self.owned(user, identifier), self.day_count(user)

    def day_count(self, user):
        now = today()
        return sum(turn["day"] == now for chat in self.chats.values() if chat.user == user
                   for turn in chat.turns)

    async def count(self, chat):
        return self.day_count(chat.user)

    async def save(self, chat, question, subject, answer, revision, items, registry):
        chat.append(question, subject, answer, revision, items, registry)
        self.chats[chat.id] = chat
        return self.day_count(chat.user)


DAY = """SELECT count(*) FROM ask_turns AS t JOIN ask_conversations AS c ON c.id = t.conversation_id
         WHERE c.user_id = ? AND t.created_at >= date('now')"""
SAVED = "EXISTS (SELECT 1 FROM ask_turns WHERE conversation_id = ? AND n = ?)"


class D1Store:
    # D1's HTTP API has no open transactions, so a turn is one atomic batch at save time:
    # the day limit is re-checked in the INSERT, and the (conversation_id, n) key rejects a
    # concurrent duplicate turn.
    def __init__(self, account, database, token, day_limit, transport=None):
        self.url = f"https://api.cloudflare.com/client/v4/accounts/{account}/d1/database/{database}/query"
        self.client = httpx.AsyncClient(headers={"Authorization": f"Bearer {token}"}, timeout=10,
                                        transport=transport)
        self.day_limit = day_limit

    async def query(self, *statements):
        response = await self.client.post(self.url, json={"batch": [{"sql": sql, "params": params}
                                                                     for sql, params in statements]})
        if response.status_code == 400 and "UNIQUE constraint failed" in response.text:
            raise Rejected("unavailable")
        response.raise_for_status()
        return [result["results"] for result in response.json()["result"]]

    async def load(self, user, identifier):
        cid = str(identifier)
        owner, turns, session, day = await self.query(
            ("SELECT revision FROM ask_conversations WHERE id = ? AND user_id = ?", [cid, user]),
            ("SELECT question, subject, answer FROM ask_turns WHERE conversation_id = ? ORDER BY n", [cid]),
            ("SELECT items, registry FROM ask_agent_sessions WHERE conversation_id = ?", [cid]),
            (f"SELECT ({DAY}) AS day", [user]),
        )
        if not owner:
            raise UnknownConversation
        chat = Conversation(identifier, user, owner[0]["revision"], day=day[0]["day"])
        chat.turns = [{"question": row["question"], "subject": json.loads(row["subject"]),
                       "answer": json.loads(row["answer"])} for row in turns]
        if session:
            chat.items, chat.registry = json.loads(session[0]["items"]), json.loads(session[0]["registry"])
        return chat

    @asynccontextmanager
    async def open(self, user, identifier):
        if identifier:
            yield await self.load(user, identifier)
        else:
            [[row]] = await self.query((f"SELECT ({DAY}) AS day", [user]))
            yield Conversation(uuid4(), user, day=row["day"])

    async def get(self, user, identifier):
        chat = await self.load(user, identifier)
        return chat, chat.day

    async def count(self, chat):
        return chat.day

    async def save(self, chat, question, subject, answer, revision, items, registry):
        cid, n, user = str(chat.id), answer["turn"], chat.user
        *_, [row] = await self.query(
            ("INSERT INTO ask_turns (conversation_id, n, question, subject, answer, revision) "
             f"SELECT ?, ?, ?, ?, ?, ? WHERE ({DAY}) < ?",
             [cid, n, question, json.dumps(subject), json.dumps(answer), revision, user, self.day_limit]),
            (f"INSERT INTO ask_conversations (id, user_id, revision) SELECT ?, ?, ? WHERE {SAVED} "
             "ON CONFLICT (id) DO UPDATE SET revision = excluded.revision", [cid, user, revision, cid, n]),
            (f"INSERT INTO ask_agent_sessions (conversation_id, items, registry) SELECT ?, ?, ? WHERE {SAVED} "
             "ON CONFLICT (conversation_id) DO UPDATE SET items = excluded.items, registry = excluded.registry",
             [cid, json.dumps(items), json.dumps(registry), cid, n]),
            (f"SELECT {SAVED} AS saved, ({DAY}) AS day", [cid, n, user]),
        )
        if not row["saved"]:
            raise Rejected("day_limit")
        return row["day"]
