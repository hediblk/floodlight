import json
import os

from agents import set_trace_processors
from agents.tracing.span_data import ResponseSpanData, TaskSpanData, TurnSpanData
from posthog import Posthog
from posthog.ai.openai_agents import PostHogTracingProcessor

# Turn and task spans only wrap one model call and its tools, so traces skip them.
HIDDEN = (TaskSpanData, TurnSpanData)


def plain(item):
    return item.model_dump(exclude_none=True) if hasattr(item, "model_dump") else item


def parsed(value):
    if isinstance(value, str) and value[:1] in "[{":
        try:
            return json.loads(value)
        except ValueError:
            pass
    return value


def chat(items):
    messages = []
    for item in map(plain, items or []):
        kind = item.get("type", "message")
        if kind == "function_call":
            call = {"id": item.get("call_id"), "type": "function",
                    "function": {"name": item.get("name"), "arguments": item.get("arguments")}}
            if messages and messages[-1].get("tool_calls") is not None:
                messages[-1]["tool_calls"].append(call)
            else:
                messages.append({"role": "assistant", "content": "", "tool_calls": [call]})
        elif kind == "function_call_output":
            messages.append({"role": "tool", "tool_call_id": item.get("call_id"),
                             "content": parsed(item.get("output"))})
        elif kind == "message":
            content = item.get("content")
            if isinstance(content, list):
                content = "\n".join(part.get("text", "") for part in map(plain, content))
            messages.append({"role": item.get("role", "assistant"), "content": parsed(content)})
    return messages


class AskTracing(PostHogTracingProcessor):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.hidden = {}
        self.turns = {}
        self.response = None

    def record(self, trace_id, name, question, outcome):
        self.turns[trace_id] = (name, question, outcome)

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
        for key in [key for key, (_, trace_id) in self.hidden.items() if trace_id == trace.trace_id]:
            del self.hidden[key]

    def _capture_event(self, event, properties, distinct_id=None):
        parent = properties.get("$ai_parent_id")
        while parent in self.hidden:
            parent = self.hidden[parent][0]
        if "$ai_parent_id" in properties:
            properties["$ai_parent_id"] = parent
        private = self._privacy_enabled()
        if event == "$ai_generation" and self.response is not None and self.response.input and not private:
            data = self.response
            response = data.response
            instructions = getattr(response, "instructions", None)
            system = [{"role": "system", "content": instructions}] if isinstance(instructions, str) else []
            properties["$ai_input"] = system + chat(data.input if isinstance(data.input, list)
                                                    else [{"role": "user", "content": data.input}])
            properties["$ai_output_choices"] = chat(getattr(response, "output", None))
        elif event == "$ai_span" and properties.get("$ai_span_type") == "tool" and not private:
            for key in ("$ai_input_state", "$ai_output_state"):
                properties[key] = parsed(properties.get(key))
        elif event == "$ai_trace":
            name, question, outcome = self.turns.get(properties["$ai_trace_id"], (None, None, None))
            if name:
                properties["$ai_trace_name"] = name
            if not private and question is not None:
                properties["$ai_input_state"] = question
                properties["$ai_output_state"] = outcome
        super()._capture_event(event, properties, distinct_id)


PROCESSOR = None


def start():
    global PROCESSOR
    key = os.environ.get("POSTHOG_API_KEY")
    if not key:
        return
    client = Posthog(key, host=os.environ.get("POSTHOG_HOST", "https://us.i.posthog.com"))
    PROCESSOR = AskTracing(
        client=client, distinct_id=lambda trace: (trace.metadata or {}).get("user"),
        privacy_mode=os.environ.get("POSTHOG_PRIVACY_MODE") == "1",
    )
    # Replaces the SDK's OpenAI trace exporter, so traces go only to PostHog.
    set_trace_processors([PROCESSOR])


def record(trace_id, name, question, outcome):
    if PROCESSOR is not None:
        PROCESSOR.record(trace_id, name, question, outcome)
