import json
import os

from agents import set_trace_processors
from agents.tracing.span_data import ResponseSpanData, TaskSpanData, TurnSpanData
from posthog import Posthog
from posthog.ai.openai_agents import PostHogTracingProcessor

HIDDEN = (TaskSpanData, TurnSpanData)
PROCESSOR = None


def _plain(item):
    return item.model_dump(exclude_none=True) if hasattr(item, "model_dump") else item


def _parsed(value):
    if isinstance(value, str) and value[:1] in "[{":
        try:
            return json.loads(value)
        except ValueError:
            pass
    return value


def _chat(items):
    msgs = []
    for item in map(_plain, items or []):
        kind = item.get("type", "message")
        if kind == "function_call":
            call = {"id": item.get("call_id"), "type": "function",
                    "function": {"name": item.get("name"), "arguments": item.get("arguments")}}
            if msgs and msgs[-1].get("tool_calls") is not None:
                msgs[-1]["tool_calls"].append(call)
            else:
                msgs.append({"role": "assistant", "content": "", "tool_calls": [call]})
        elif kind == "function_call_output":
            msgs.append({"role": "tool", "tool_call_id": item.get("call_id"), "content": _parsed(item.get("output"))})
        elif kind == "message":
            content = item.get("content")
            if isinstance(content, list):
                content = "\n".join(p.get("text", "") for p in map(_plain, content))
            msgs.append({"role": item.get("role", "assistant"), "content": _parsed(content)})
    return msgs


class AskTracing(PostHogTracingProcessor):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.hidden, self.turns, self.response = {}, {}, None

    def on_span_start(self, span):
        if isinstance(span.span_data, HIDDEN):
            self.hidden[span.span_id] = (span.parent_id, span.trace_id)
        super().on_span_start(span)

    def on_span_end(self, span):
        if span.span_id in self.hidden:
            self._span_start_times.pop(span.span_id, None)
            return
        self.response = span.span_data if isinstance(span.span_data, ResponseSpanData) else None
        try:
            super().on_span_end(span)
        finally:
            self.response = None

    def on_trace_end(self, trace):
        super().on_trace_end(trace)
        self.turns.pop(trace.trace_id, None)
        for k in [k for k, (_, tid) in self.hidden.items() if tid == trace.trace_id]:
            del self.hidden[k]

    def _capture_event(self, event, properties, distinct_id=None):
        parent = properties.get("$ai_parent_id")
        while parent in self.hidden:
            parent = self.hidden[parent][0]
        if "$ai_parent_id" in properties:
            properties["$ai_parent_id"] = parent
        private = self._privacy_enabled()
        if event == "$ai_generation" and self.response is not None and self.response.input and not private:
            resp = self.response.response
            inst = getattr(resp, "instructions", None)
            system = [{"role": "system", "content": inst}] if isinstance(inst, str) else []
            inp = self.response.input if isinstance(self.response.input, list) else [{"role": "user", "content": self.response.input}]
            properties["$ai_input"] = system + _chat(inp)
            properties["$ai_output_choices"] = _chat(getattr(resp, "output", None))
        elif event == "$ai_span" and properties.get("$ai_span_type") == "tool" and not private:
            for k in ("$ai_input_state", "$ai_output_state"):
                properties[k] = _parsed(properties.get(k))
        elif event == "$ai_trace":
            name, question, outcome = self.turns.get(properties["$ai_trace_id"], (None, None, None))
            if name:
                properties["$ai_trace_name"] = name
            if not private and question is not None:
                properties["$ai_input_state"], properties["$ai_output_state"] = question, outcome
        super()._capture_event(event, properties, distinct_id)


def start():
    global PROCESSOR
    if not (key := os.environ.get("POSTHOG_API_KEY")):
        return
    client = Posthog(key, host=os.environ.get("POSTHOG_HOST", "https://us.i.posthog.com"))
    PROCESSOR = AskTracing(client=client, distinct_id=lambda t: (t.metadata or {}).get("user"),
                           privacy_mode=os.environ.get("POSTHOG_PRIVACY_MODE") == "1")
    set_trace_processors([PROCESSOR])


def record(trace_id, name, question, outcome):
    if PROCESSOR is not None:
        PROCESSOR.turns[trace_id] = (name, question, outcome)
