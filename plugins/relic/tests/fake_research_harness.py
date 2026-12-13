"""A stand-in for a model's command-line client in research call tests: it answers in Claude Code's stream-json shape.

RELIC_FAKE_SCENARIO names a JSON file: a list of outcomes, taken one per call in order (a counter file beside it says
which is next). Each outcome: {"kind": "ok", "text": ..., "model": ...} | {"kind": "max_output"} | {"kind": "auth"} |
{"kind": "empty"} | {"kind": "crash"} (exits without output) | {"kind": "sleep", "seconds": n, "text": ...} (answers
after a while, printing a partial message every second) | {"kind": "quiet", "seconds": n, "text": ...} (silent, then
answers). Every call appends the prompt it got to <scenario>.prompts.
"""
import argparse
import json
import os
import sys
import time
from pathlib import Path


def emit(event):
    sys.stdout.write(json.dumps(event, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--prompt", required=True)
    a = parser.parse_args()
    scenario = Path(os.environ["RELIC_FAKE_SCENARIO"])
    outcomes = json.loads(scenario.read_text(encoding="utf-8"))
    counter = scenario.with_suffix(".next")
    index = int(counter.read_text()) if counter.exists() else 0
    counter.write_text(str(index + 1))
    prompt = Path(a.prompt).read_text(encoding="utf-8")
    with open(scenario.with_suffix(".prompts"), "a", encoding="utf-8") as log:
        log.write(json.dumps({"index": index, "prompt": prompt, "env_keys": sorted(
            k for k in os.environ if k.startswith(("ANTHROPIC", "OPENAI", "GEMINI", "CLAUDE_CODE_MAX")))},
            ensure_ascii=False) + "\n")
    outcome = outcomes[index] if index < len(outcomes) else {"kind": "ok", "text": "extra call %d" % index}
    kind = outcome.get("kind")
    model = outcome.get("model", "claude-test-model")
    emit({"type": "system", "subtype": "init", "session_id": "fake-session-%d" % index, "model": model})
    if kind == "crash":
        sys.exit(3)
    if kind == "sleep":
        for i in range(int(outcome.get("seconds", 2))):
            emit({"type": "stream_event", "event": {"type": "content_block_delta", "index": i}})
            time.sleep(1)
    if kind == "quiet":
        time.sleep(float(outcome.get("seconds", 2)))
    usage = {"input_tokens": 100, "output_tokens": 200, "cache_read_input_tokens": 50}
    if kind == "max_output":
        emit({"type": "result", "subtype": "success", "is_error": True, "api_error": "max_output_tokens",
              "result": "API Error: Claude's response exceeded the 12000 output token maximum.",
              "usage": dict(usage, output_tokens=12000), "modelUsage": {model: {"outputTokens": 12000}}})
        return 1
    if kind == "auth":
        emit({"type": "result", "subtype": "success", "is_error": True, "api_error_status": 403,
              "result": "Failed to authenticate. API Error: 403", "usage": {}, "modelUsage": {}})
        return 1
    if kind == "empty":
        emit({"type": "result", "subtype": "success", "is_error": False, "result": "", "usage": usage,
              "modelUsage": {model: {}}})
        return 0
    text = outcome.get("text", "A lemma\nproof ...")
    emit({"type": "assistant", "message": {"model": model, "content": [{"type": "text", "text": text}]}})
    emit({"type": "result", "subtype": "success", "is_error": False, "result": text, "usage": usage,
          "modelUsage": {model: {"outputTokens": 200}}, "session_id": "fake-session-%d" % index})
    return 0


if __name__ == "__main__":
    sys.exit(main())
