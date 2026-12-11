import asyncio
from collections import defaultdict
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from hashlib import blake2b
from uuid import uuid4

from agents.memory import Session
from psycopg import AsyncConnection
from psycopg.types.json import Jsonb


def today():
    return datetime.now(UTC).date()


class UnknownConversation(LookupError):
    pass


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


@dataclass
class PostgresConversation(Conversation):
    connection: AsyncConnection | None = None


class PostgresStore:
    def __init__(self, url):
        self.url = url

    @asynccontextmanager
    async def connect(self):
        conn = await AsyncConnection.connect(self.url, connect_timeout=5, prepare_threshold=None)
        try:
            yield conn
        finally:
            await conn.close()

    async def owned(self, conn, user, identifier, *, lock=False):
        sql = "SELECT revision FROM ask.conversations WHERE id = %s AND user_id = %s"
        if lock:
            sql += " FOR UPDATE"
        row = await (await conn.execute(sql, (identifier, user))).fetchone()
        if row is None:
            raise UnknownConversation
        chat = PostgresConversation(identifier, user, row[0], connection=conn)
        turns = await conn.execute(
            "SELECT question, subject, answer FROM ask.turns WHERE conversation_id = %s ORDER BY n",
            (identifier,),
        )
        chat.turns = [{"question": q, "subject": s, "answer": a} for q, s, a in await turns.fetchall()]
        if lock:
            session = await (await conn.execute(
                "SELECT items, registry FROM ask.agent_sessions WHERE conversation_id = %s", (identifier,)
            )).fetchone()
            if session:
                chat.items, chat.registry = session
        return chat

    @asynccontextmanager
    async def open(self, user, identifier):
        async with self.connect() as conn:
            await conn.execute("SET LOCAL statement_timeout = '105s'")
            await conn.execute("SET LOCAL idle_in_transaction_session_timeout = '120s'")
            if identifier:
                chat = await self.owned(conn, user, identifier, lock=True)
            else:
                chat = PostgresConversation(uuid4(), user, connection=conn)
                await conn.execute("INSERT INTO ask.conversations (id, user_id) VALUES (%s, %s)",
                                   (chat.id, user))
            yield chat

    @staticmethod
    async def day_count(conn, user):
        row = await (await conn.execute(
            """
            SELECT count(*) FROM ask.turns AS t
            JOIN ask.conversations AS c ON c.id = t.conversation_id
            WHERE c.user_id = %s AND t.created_at >= date_trunc('day', statement_timestamp(), 'UTC')
            """, (user,),
        )).fetchone()
        return row[0]

    async def get(self, user, identifier):
        async with self.connect() as conn:
            await conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            chat = await self.owned(conn, user, identifier)
            return chat, await self.day_count(conn, user)

    async def count(self, chat):
        # Serialize the day-limit check across this account's different chats.
        key = int.from_bytes(blake2b(chat.user.encode(), digest_size=8, person=b"floodlight-ask").digest(),
                             byteorder="big", signed=True)
        await chat.connection.execute("SELECT pg_advisory_xact_lock(%s)", (key,))
        return await self.day_count(chat.connection, chat.user)

    async def save(self, chat, question, subject, answer, revision, items, registry):
        conn = chat.connection
        await conn.execute(
            """
            INSERT INTO ask.turns (conversation_id, n, question, subject, answer, revision)
            VALUES (%s, %s, %s, %s, %s, %s)
            """, (chat.id, answer["turn"], question, Jsonb(subject), Jsonb(answer), revision),
        )
        await conn.execute("UPDATE ask.conversations SET revision = %s WHERE id = %s", (revision, chat.id))
        await conn.execute(
            """
            INSERT INTO ask.agent_sessions (conversation_id, items, registry) VALUES (%s, %s, %s)
            ON CONFLICT (conversation_id) DO UPDATE SET items = EXCLUDED.items, registry = EXCLUDED.registry
            """, (chat.id, Jsonb(items), Jsonb(registry)),
        )
        count = await self.day_count(conn, chat.user)
        await conn.commit()
        return count
