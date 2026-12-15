"""Read one Claude attempt's own usage record from its stream-json output, and say which models did the work.

The finding is read after the attempt has ended; it is a report about the run, never a gate before its effects. It is
redacted: model names, counts and how the attempt ended, never a prompt, answer, path, session or request id.

finding, in order of precedence:
  mixed             a model other than the requested one did work (output tokens, an answer or an advisor turn),
                    seen in the usage record or anywhere in the stream, complete or not
  incomplete        the attempt's answer was lost or cut short: no final result with a usage record, a signal to
                    the CLI or the pool, a cut-off last line, or output still held open after the CLI exited; or
                    the usage record does not name the model the stream shows working
  model_work        the complete usage record names the requested model, and only it, doing work
  bookkeeping_only  the complete record shows no model work at all, only entries without output (or none)
Entries without output tokens (token counting and similar bookkeeping) are listed apart and never count as work.
"""
import hashlib
import json
import sys

SCHEMA = "rer.attempt-usage/1"
SYNTHETIC = "<synthetic>"  # the CLI's own text, such as a limit notice; no model produced it
HELPER_TOOLS = ("Agent", "Task", "WebFetch", "WebSearch")
MAX_LINE = 32 * 1024 * 1024


def _count(value):
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else 0


class UsageRecord:
    def __init__(self, requested):
        self.requested = requested
        self.digest = hashlib.sha256()
        self.partial = b""
        self.overlong = False
        self.events = self.unparsed = self.synthetic = self.subagent = 0
        self.init = None
        self.results = []
        self.messages = {}       # model -> distinct assistant message ids
        self.advisors = {}       # model -> output tokens in advisor iterations
        self.refusals = 0

    def feed(self, chunk):
        self.digest.update(chunk)
        data = self.partial + chunk
        *lines, self.partial = data.split(b"\n")
        for line in lines:
            self._line(line)
        if len(self.partial) > MAX_LINE:
            self.partial, self.overlong = b"", True

    def _line(self, line):
        if self.overlong:
            self.overlong = False
            self.unparsed += 1
            return
        line = line.strip()
        if not line:
            return
        try:
            event = json.loads(line)
        except (ValueError, RecursionError):
            event = None
        if not isinstance(event, dict):
            self.unparsed += 1  # stderr is merged into the stream: a warning line is noise, not evidence
            return
        self.events += 1
        tag = event.get("type")
        if tag == "system" and event.get("subtype") == "init" and self.init is None:
            tools = event.get("tools")
            self.init = {
                "model": event.get("model") if isinstance(event.get("model"), str) else None,
                "version": event.get("claude_code_version") if isinstance(event.get("claude_code_version"), str) else None,
                "helper_tools_offered": sorted(t for t in tools if t in HELPER_TOOLS) if isinstance(tools, list) else None,
            }
        elif tag == "assistant":
            message = event.get("message")
            if not isinstance(message, dict):
                return
            model = message.get("model")
            if model == SYNTHETIC:
                self.synthetic += 1
                return
            if isinstance(model, str):
                self.messages.setdefault(model, set()).add(str(message.get("id")))
            if event.get("parent_tool_use_id"):
                self.subagent += 1
            if message.get("stop_reason") == "refusal":
                self.refusals += 1
            self._iterations(message.get("usage"))
        elif tag == "result":
            self.results.append(event)
            self._iterations(event.get("usage"))

    def _iterations(self, usage):
        iterations = usage.get("iterations") if isinstance(usage, dict) else None
        for entry in iterations if isinstance(iterations, list) else ():
            if isinstance(entry, dict) and entry.get("type") != "message" and isinstance(entry.get("model"), str):
                self.advisors[entry["model"]] = self.advisors.get(entry["model"], 0) + _count(entry.get("output_tokens"))

    def finding(self, exit_code=None, signal=None, held_open=False, interrupted_by=None):
        if self.partial.strip():
            self.unparsed += 1
        cut_off = bool(self.partial.strip()) or self.overlong
        last = self.results[-1] if self.results else None
        usage = last.get("modelUsage") if isinstance(last, dict) else None
        complete = (isinstance(usage, dict) and signal is None and not held_open and not cut_off
                    and isinstance(exit_code, int) and interrupted_by is None)
        work, bookkeeping = {}, {}
        for key, entry in (usage.items() if isinstance(usage, dict) else ()):
            if not isinstance(entry, dict):
                continue
            canonical = entry.get("canonicalModel")
            name = canonical if isinstance(canonical, str) and canonical else key
            counts = {"input_tokens": _count(entry.get("inputTokens")), "output_tokens": _count(entry.get("outputTokens")),
                      "cache_read_tokens": _count(entry.get("cacheReadInputTokens")),
                      "cache_write_tokens": _count(entry.get("cacheCreationInputTokens")),
                      "web_search_requests": _count(entry.get("webSearchRequests"))}
            if name == SYNTHETIC:
                continue
            side = work if counts["output_tokens"] or counts["web_search_requests"] else bookkeeping
            side.setdefault(name, {k: 0 for k in counts})
            for k, v in counts.items():
                side[name][k] += v
        recorded = set(work)
        # Answers or advisor turns are work even where the usage record has the model without output.
        for model, ids in self.messages.items():
            work.setdefault(model, bookkeeping.pop(model, {}))["messages"] = len(ids)
        for model, tokens in self.advisors.items():
            work.setdefault(model, bookkeeping.pop(model, {}))["advisor_output_tokens"] = tokens
        others = sorted(m for m in work if m != self.requested)
        if others:
            finding = "mixed"
        elif not complete:
            finding = "incomplete"
        elif self.requested in recorded:
            finding = "model_work"
        elif not work:
            finding = "bookkeeping_only"
        else:
            finding = "incomplete"
        result = None
        if isinstance(last, dict):
            result = {"subtype": last.get("subtype") if isinstance(last.get("subtype"), str) else None,
                      "is_error": last.get("is_error") if isinstance(last.get("is_error"), bool) else None,
                      "num_turns": _count(last.get("num_turns")) if "num_turns" in last else None,
                      "usage_record": isinstance(usage, dict)}
        return {
            "schema": SCHEMA, "requested": self.requested, "finding": finding,
            "record": "complete" if complete else ("incomplete" if self.events else "absent"),
            "other_models": others, "work": work, "bookkeeping": bookkeeping,
            "end": {"exit": exit_code, "signal": signal, "interrupted_by": interrupted_by,
                    "output_held_open": held_open, "cut_off": cut_off},
            "result": result, "results": len(self.results), "init": self.init,
            "events": self.events, "unparsed_lines": self.unparsed, "synthetic_messages": self.synthetic,
            "subagent_messages": self.subagent, "model_refusals": self.refusals,
            "stream_sha256": self.digest.hexdigest(),
        }


def read(stream, requested, **end):
    record = UsageRecord(requested)
    for chunk in iter(lambda: stream.read(1 << 16), b""):
        record.feed(chunk)
    return record.finding(**end)


if __name__ == "__main__":
    # Re-read a kept log after the pool itself was lost. How the attempt ended is unknown from a log the pass can
    # write, so at best this says incomplete or mixed, never model_work.
    if len(sys.argv) != 3:
        sys.exit("attempt_usage.py LOG MODEL")
    with open(sys.argv[1], "rb") as log:
        found = read(log, sys.argv[2])
    print(json.dumps({**found, "source": "log"}, sort_keys=True))
