"""Thin Message Batches helper: cached system prompt, JSON-schema output, usage log."""
import json
import time
from datetime import datetime, timezone
from pathlib import Path

MODEL = "claude-opus-5-5"
# Claude Opus 5.5 list prices per million tokens; batches are half price.
PRICE = {"input": 4.0, "output": 20.0, "cache_write": 5.0, "cache_read": 0.20}
ROOT = Path(__file__).resolve().parents[1]
USAGE_LOG = ROOT / "runs/usage.jsonl"


def cost_usd(u):
    full = (u["input_tokens"] * PRICE["input"] + u["output_tokens"] * PRICE["output"]
            + u["cache_creation_input_tokens"] * PRICE["cache_write"]
            + u["cache_read_input_tokens"] * PRICE["cache_read"]) / 1e6
    return round(full / 2, 4)


def params(system, user, schema, effort="medium", max_tokens=16000):
    return {
        "model": MODEL,
        "max_tokens": max_tokens,
        "system": [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
        "output_config": {"effort": effort, "format": {"type": "json_schema", "schema": schema}},
        "messages": [{"role": "user", "content": user}],
    }


def run_batch(reqs, label, poll=20):
    """reqs: list of (custom_id, params). Returns ({custom_id: parsed_json}, failed_ids, usage)."""
    import anthropic
    client = anthropic.Anthropic()
    batch = client.messages.batches.create(requests=[{"custom_id": cid, "params": p} for cid, p in reqs])
    print(f"{label}: batch {batch.id}, {len(reqs)} requests", flush=True)
    while True:
        batch = client.messages.batches.retrieve(batch.id)
        if batch.processing_status == "ended":
            break
        time.sleep(poll)
    out, failed = {}, []
    usage = {"input_tokens": 0, "output_tokens": 0, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0}
    for r in client.messages.batches.results(batch.id):
        if r.result.type != "succeeded":
            print(f"  {r.custom_id}: {r.result.type}")
            failed.append(r.custom_id)
            continue
        msg = r.result.message
        for k in usage:
            usage[k] += getattr(msg.usage, k, 0) or 0
        if msg.stop_reason in ("refusal", "max_tokens"):
            print(f"  {r.custom_id}: {msg.stop_reason}")
            failed.append(r.custom_id)
            continue
        try:
            text = next(b.text for b in msg.content if b.type == "text")
            out[r.custom_id] = json.loads(text)
        except (StopIteration, json.JSONDecodeError):
            failed.append(r.custom_id)
    usage["cost_usd"] = cost_usd(usage)
    USAGE_LOG.parent.mkdir(exist_ok=True)
    with USAGE_LOG.open("a") as f:
        f.write(json.dumps({"label": label, "batch_id": batch.id, "requests": len(reqs), "failed": len(failed),
                            "at": datetime.now(timezone.utc).isoformat(timespec="seconds"), **usage}) + "\n")
    print(f"{label}: ok {len(out)}, failed {len(failed)}, usage {usage}", flush=True)
    return out, failed, usage
