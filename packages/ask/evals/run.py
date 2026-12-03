import argparse
import asyncio
import json
import os
import re
from pathlib import Path

import httpx
import yaml

# Standard USD per million input, cached input, cache-write and output tokens.
# https://developers.openai.com/api/docs/models
PRICES = {
    "gpt-6-luna": (0.10, 0.01, 0.125, 0.50),
    "gpt-6.2-sol": (2.00, 0.10, 2.50, 10.00),
    "gpt-5.4-mini": (0.75, 0.075, 0.75, 4.50),
}


def parse_events(response):
    return [(lines[0][7:], json.loads(lines[1][6:]))
            for block in response.text.split("\n\n")
            if (lines := block.splitlines()) and lines[0].startswith("event: ")]


def failures(events, turn):
    if not events:
        return ["no answer event"]
    if events[-1][0] == "error":
        code = events[-1][1].get("error")
        if code in {"ungrounded", "unavailable", "spend_limit"}:
            return [f"stream error {code}"]
    if events[-1][0] != "answer":
        return ["no answer event"]
    if any(name != "status" for name, _ in events[:-1]):
        return ["unexpected event before the answer"]
    answer = events[-1][1]
    lead = answer["lead"].replace("{{", "").replace("}}", "")
    errors = [f"missing pattern {pattern!r}" for pattern in turn["must"]
              if not re.search(pattern, lead, re.IGNORECASE)]
    errors += [f"forbidden pattern {pattern!r}" for pattern in turn["must_not"]
               if re.search(pattern, lead, re.IGNORECASE)]
    if answer["tag"] != turn["tag"]:
        errors.append(f"expected tag {turn['tag']}")
    return errors


async def evaluate(conversations, model):
    from floodlight_ask.app import create_app

    os.environ["ASK_MODEL"] = model
    totals = []

    def record(usage):
        details = usage.input_tokens_details
        totals.append((usage.input_tokens, details.cached_tokens or 0,
                       getattr(details, "cache_write_tokens", 0) or 0, usage.output_tokens))

    app = create_app(usage_recorded=record)
    rates = PRICES.get(model)
    passed, size = 0, 0
    print(f"\nModel {model}")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://localhost:8787",
                                 headers={"Authorization": f"Bearer {os.environ['ASK_DEV_TOKEN']}"}) as client:
        for index, conversation in enumerate(conversations, 1):
            identifier = None
            totals.clear()
            for n, turn in enumerate(conversation["turns"], 1):
                size += 1
                if identifier is None and n > 1:
                    print(f"{index}.{n} BLOCKED — {conversation['name']} (prior turn produced no answer)")
                    continue
                response = await client.post("/ask", json={
                    "conversation_id": identifier,
                    "subject": turn.get("subject", conversation["subject"]),
                    "question": turn["question"],
                })
                events = parse_events(response)
                problems = failures(events, turn) if response.is_success else [f"HTTP {response.status_code}"]
                if events and events[-1][0] == "answer":
                    identifier = events[-1][1]["conversation_id"]
                if not problems:
                    passed += 1
                finding = "; ".join(problems) if problems else "pass"
                print(f"{index}.{n} {'FAIL' if problems else 'PASS'} — {conversation['name']} ({finding})")
            inputs, cached, writes, outputs = map(sum, zip(*totals)) if totals else (0, 0, 0, 0)
            tokens = (inputs - cached - writes, cached, writes, outputs)
            usd = sum(token * rate for token, rate in zip(tokens, rates)) / 1_000_000 if rates else None
            cost = f"${usd:.6f}" if usd is not None else "unknown (add the model to PRICES)"
            print(f"    {inputs} input ({cached} cached, {writes} cache writes), {outputs} output; {cost}")
    print(f"{passed}/{size} turns passed")
    return passed == size


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--stage", type=int, choices=(0, 1), default=1)
    parser.add_argument("--models", nargs="+", default=None)
    args = parser.parse_args()
    models = args.models or [os.environ.get("ASK_MODEL")]
    required = ("OPENAI_API_KEY", "ASK_DEV_TOKEN")
    missing = [key for key in required if not os.environ.get(key)]
    if not all(models):
        missing.append("ASK_MODEL (or --models)")
    if missing:
        parser.exit(2, "Set " + ", ".join(missing) + " to run provider evals.\n")
    if os.environ.get("DATABASE_URL") or "RENDER" in os.environ:
        parser.exit(2, "Run evals in local development mode.\n")
    suite = yaml.safe_load(Path(__file__).with_name("conversations.yaml").read_text())
    os.environ.setdefault("ASK_DATA_URL",
                          f"https://raw.githubusercontent.com/hediblk/floodlight/{suite['data_commit']}/site/data")
    os.environ["ASK_CHAT_LIMIT"], os.environ["ASK_DAY_LIMIT"] = "5", "40"
    conversations = suite["conversations"][:5] if args.stage == 0 else suite["conversations"]
    results = [asyncio.run(evaluate(conversations, model)) for model in models]
    return 0 if all(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
