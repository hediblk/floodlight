import asyncio
from datetime import date
import json
import logging
import os
from typing import Annotated, Literal
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from openai import APIStatusError
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError, field_validator

from . import agent
from .auth import Auth
from .data import Data, UnknownSubject
from .football import football_reader
from .store import D1Store, Rejected, UnknownConversation
from .tools import Registry


class Ticket(BaseModel):
    model_config = ConfigDict(strict=True)
    label: str
    detail: str


class Match(Ticket):
    kind: Literal["match"]
    competition: str
    fixture_id: int


class Ranking(Ticket):
    kind: Literal["ranking"]
    club_id: int
    metric: Literal["rating", "attack", "defense"]
    baseline: Annotated[str, StringConstraints(pattern=r"^\d{4}-\d{2}-\d{2}$")] | None

    @field_validator("baseline")
    @classmethod
    def calendar_date(cls, value):
        if value is not None:
            date.fromisoformat(value)
        return value


class ChampionsLeague(Ticket):
    kind: Literal["cl"]


class ChampionsLeagueClub(Ticket):
    kind: Literal["cl_club"]
    club_id: int


class ChampionsLeagueTie(Ticket):
    kind: Literal["cl_tie"]
    stage: str
    team1_id: int
    team2_id: int


Subject = Annotated[Match | Ranking | ChampionsLeague | ChampionsLeagueClub | ChampionsLeagueTie, Field(discriminator="kind")]


class Ask(BaseModel):
    conversation_id: UUID | None
    subject: Subject | None
    question: Annotated[str, StringConstraints(strict=True, strip_whitespace=True, min_length=1, max_length=500)]


MESSAGES = {
    "bad_request": "Send a question between 1 and 500 characters and a valid subject.",
    "signed_out": "Sign in again to ask Floodlight.",
    "unknown_conversation": "This chat could not be found.",
    "unknown_subject": "That subject is missing from the published data.",
    "chat_limit": "This chat has reached its question limit. Start a new chat to keep going.",
    "day_limit": "You have reached today's question limit. Try again after midnight UTC.",
    "ungrounded": "I could not attach the supporting evidence for that answer. Try asking again.",
    "unavailable": "Floodlight Ask is temporarily unavailable. Try again in a moment.",
    "spend_limit": "Floodlight Ask has reached its provider spending limit.",
}
LOGGER = logging.getLogger(__name__)
SPEND_CODES = {"insufficient_quota", "billing_hard_limit_reached", "billing_not_active",
               "project_spend_limit_exceeded", "organization_spend_limit_exceeded",
               "credit_balance_exhausted", "usage_limit_reached"}


def _keep_access_log(record):
    if record.levelno != logging.INFO or record.exc_info or record.exc_text or record.stack_info:
        return True
    # Match Uvicorn's HTTP format exactly so unfamiliar records stay visible.
    match record.msg, record.args:
        case '%s - "%s %s HTTP/%s" %d', (str(), "GET", "/health", str(), 200):
            return False
    return True


def error_payload(code):
    return {"error": code, "message": MESSAGES[code]}


def error(code, status):
    return JSONResponse(error_payload(code), status_code=status)


def sse(event, payload):
    return f"event: {event}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"


def stream(events):
    return StreamingResponse(events, media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


async def stream_unavailable():
    yield sse("error", error_payload("unavailable"))


async def stream_answer(produce, events):
    async def run():
        try:
            async with asyncio.timeout(100):
                response = await produce()
        except agent.Ungrounded:
            events.put_nowait(("error", error_payload("ungrounded")))
        except Rejected as exc:
            events.put_nowait(("error", error_payload(exc.code)))
        except APIStatusError as exc:
            code = "spend_limit" if exc.status_code == 402 or exc.code in SPEND_CODES else "unavailable"
            events.put_nowait(("error", error_payload(code)))
        except Exception as exc:  # noqa: BLE001
            LOGGER.warning("Ask turn failed (%s)", type(exc).__name__)
            events.put_nowait(("error", error_payload("unavailable")))
        else:
            events.put_nowait(("answer", response))

    task = asyncio.create_task(run())
    try:
        while True:
            try:
                event, payload = await asyncio.wait_for(events.get(), 15)
            except TimeoutError:
                yield ": keep-alive\n\n"
                continue
            yield sse(event, payload)
            if event != "status":
                break
    finally:
        if not task.done():
            task.cancel()
        await asyncio.gather(task, return_exceptions=True)


async def resolve_subject(data, subject):
    if subject is None:
        return None
    attached = subject.model_dump(mode="json", exclude={"label", "detail"})
    if isinstance(subject, Match):
        row = await data.match(subject.competition, subject.fixture_id)
        attached["match"] = f"{row['home']} v {row['away']}"
    elif isinstance(subject, Ranking):
        attached["club"] = (await data.club(subject.club_id))["name"]
        if subject.baseline is not None:
            await data.week(subject.baseline)
    elif isinstance(subject, ChampionsLeagueClub):
        attached["club"] = (await data.cl_club(subject.club_id))["name"]
    elif isinstance(subject, ChampionsLeagueTie):
        tie, _ = await data.cl_tie(subject.stage, subject.team1_id, subject.team2_id)
        attached["tie"] = f"{tie['team1']} v {tie['team2']}"
    else:
        await data.read("champions-league.json")
    return attached


def create_app():
    origins = os.environ.get("ASK_ALLOWED_ORIGINS", "https://floodlightstats.com")
    if "RENDER" not in os.environ and "ASK_ALLOWED_ORIGINS" not in os.environ:
        origins += ",http://localhost:8000,http://localhost:8765"
    origins = [o.strip() for o in origins.split(",")]
    auth = Auth(origins)
    d1 = [os.environ.get(n) for n in ("CLOUDFLARE_ACCOUNT_ID", "ASK_D1_DATABASE_ID", "ASK_D1_TOKEN")]
    if "RENDER" in os.environ and not all(d1):
        raise RuntimeError("Set CLOUDFLARE_ACCOUNT_ID, ASK_D1_DATABASE_ID and ASK_D1_TOKEN on Render.")
    data_root = os.environ.get("ASK_DATA_URL", "site/data" if os.path.isdir("site/data") else "../../site/data")
    if "RENDER" in os.environ and urlsplit(data_root).scheme != "https":
        raise RuntimeError("Set a published HTTPS ASK_DATA_URL on Render.")
    data = Data(data_root)
    if os.environ.get("POSTHOG_API_KEY"):
        from . import tracing
        tracing.start()
    football = football_reader(*d1)
    model_agent = agent.make_agent(os.environ.get("ASK_MODEL") or agent.DEFAULT_MODEL, football=bool(football))
    chat_limit = int(os.environ.get("ASK_CHAT_LIMIT", "5"))
    day_limit = int(os.environ.get("ASK_DAY_LIMIT", "40"))
    store = D1Store(*d1, day_limit) if all(d1) else D1Store.local(day_limit)
    app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None)
    app.add_middleware(CORSMiddleware, allow_origins=origins, allow_methods=["GET", "POST"],
                       allow_headers=["Authorization", "Content-Type"])

    remaining = lambda n, count: {"chat": max(0, chat_limit - n), "day": max(0, day_limit - count)}

    @app.get("/health")
    async def health():
        return {"ok": True}

    @app.get("/conversations/{identifier}")
    async def restore(identifier: str, request: Request):
        user = await auth.user(request.headers.get("Authorization"))
        if user is None:
            return error("signed_out", 401)
        try:
            chat, count = await store.get(user, UUID(identifier), include_session=False)
        except (ValueError, UnknownConversation):
            return error("unknown_conversation", 404)
        except Exception as exc:  # noqa: BLE001
            LOGGER.warning("Ask restore failed (%s)", type(exc).__name__)
            return error("unavailable", 503)
        turns = [{k: t[k] for k in ("question", "subject", "answer")} for t in chat.turns]
        return {"conversation_id": str(chat.id), "turns": turns, "remaining": remaining(len(turns), count)}

    @app.post("/ask")
    async def ask(request: Request):
        user = await auth.user(request.headers.get("Authorization"))
        if user is None:
            return error("signed_out", 401)
        try:
            body = Ask.model_validate(await request.json())
        except (ValidationError, ValueError, RecursionError):
            return error("bad_request", 400)
        try:
            chat = await store.open(user, body.conversation_id)
            published, revision = await data.snapshot()
            attached = await resolve_subject(published, body.subject)
            n = len(chat.turns)
            if n >= chat_limit:
                return error("chat_limit", 429)
            if chat.day >= day_limit:
                return error("day_limit", 429)
        except UnknownConversation:
            return error("unknown_conversation", 404)
        except UnknownSubject:
            return error("unknown_subject", 404)
        except Exception as exc:  # noqa: BLE001
            LOGGER.warning("Ask preflight failed (%s)", type(exc).__name__)
            return stream(stream_unavailable())

        events = asyncio.Queue()
        registry = Registry(published, data.weights, lambda text: events.put_nowait(("status", {"text": text})),
                            namespace=f"turn-{n + 1}", facts=chat.registry.get("facts", {}).copy(),
                            charts=chat.registry.get("charts", {}).copy(), football=football)

        async def produce():
            response, items = await agent.answer(model_agent, body, attached, chat, registry, n + 1 < chat_limit)
            answer = {"conversation_id": str(chat.id), "turn": n + 1,
                      "data_refreshed": n > 0 and chat.revision != revision, **response}
            remembered = {"facts": registry.facts, "charts": registry.charts}
            subject = body.subject.model_dump(mode="json") if body.subject else None
            count_after = await store.save(chat, body.question, subject, answer, revision, items, remembered)
            return {**answer, "remaining": remaining(n + 1, count_after)}

        return stream(stream_answer(produce, events))

    return app


app = create_app()
if "RENDER" in os.environ:
    logging.getLogger("uvicorn.access").addFilter(_keep_access_log)
