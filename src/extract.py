"""Extract surveillance fields from each HL7 message with Claude.

- Patient identifiers in PID (ID, name, DOB, address, phone) are blanked before
  any message leaves this machine, and the outgoing text is checked to make sure
  none of the original values survive.
- Output comes back through a strict tool (JSON schema), so it always parses.
- Raw outputs go to results/<run>/extractions.json (never overwritten); token usage and estimated cost
  are printed at the end.

The labels are never read or sent: the model sees only the redacted message,
the field definitions, and the demo notifiable-conditions list.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import anthropic

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from config import DATA_DIR, MESSAGES_DIR, MODEL, PROJECT_ROOT  # noqa: E402

RESULTS_DIR = PROJECT_ROOT / "results"  # each run writes to results/<run>/extractions.json
CONDITIONS_PATH = DATA_DIR / "notifiable_conditions.json"

# USD per million tokens for claude-sonnet-5-5 (Anthropic first-party API).
# Update these if MODEL changes.
PRICE_PER_MTOK = {
    "input": 2.00,
    "output": 10.00,
    "cache_write": 2.50,  # 5-minute cache write = 1.25x input
    "cache_read": 0.10,
}

MAX_ATTEMPTS = 2  # tool_choice "auto" does not guarantee a tool call; retry once

# PID fields holding patient identifiers (PID-n is at index n after splitting on "|").
PID_IDENTIFIER_FIELDS = {3: "patient ID", 5: "name", 7: "date of birth", 11: "address", 13: "phone"}

TOOL_NAME = "record_lab_result"


def nullable(schema: dict) -> dict:
    return {"anyOf": [schema, {"type": "null"}]}


EXTRACTION_TOOL = {
    "name": TOOL_NAME,
    "description": "Record the surveillance fields extracted from one HL7 v2 lab result message.",
    "strict": True,
    "input_schema": {
        "type": "object",
        "properties": {
            "test_name": {"type": "string", "description": "OBX-3 text component, exactly as sent."},
            "loinc_code": nullable({"type": "string", "description":
                                    "OBX-3 identifier if its coding system is LN (LOINC), otherwise null."}),
            "result_value": {"type": "string", "description":
                             "OBX-5 exactly as sent, not normalised. For a coded result, its text component."},
            "organism": nullable({"type": "string", "description":
                                  "Organism identified by the result, only as specifically as the message "
                                  "supports. null if no organism was identified."}),
            "is_positive": nullable({"type": "boolean", "description":
                                     "true/false for qualitative infectious-disease tests; null where it "
                                     "does not apply (e.g. numeric chemistry or blood counts)."}),
            "is_notifiable": {"type": "boolean", "description":
                              "true only if a positive result identifies an organism on the notifiable list."},
            "collection_date": nullable({"type": "string", "format": "date", "description":
                                         "Specimen collection date from OBR-7, as YYYY-MM-DD."}),
            "facility_region": nullable({"type": "string", "description":
                                         "District named in the sending facility (MSH-4), e.g. 'North District'."}),
        },
        "required": ["test_name", "loinc_code", "result_value", "organism", "is_positive",
                     "is_notifiable", "collection_date", "facility_region"],
        "additionalProperties": False,
    },
}


def build_system_prompt() -> str:
    conditions = json.loads(CONDITIONS_PATH.read_text(encoding="utf-8"))
    organisms = ", ".join(conditions["notifiable_organisms"])
    return (
        "You extract public health surveillance data from HL7 v2.5.1 ORU^R01 lab result messages.\n"
        f"Always answer by calling the {TOOL_NAME} tool exactly once. Do not answer in text.\n\n"
        "Report only what can be read from the message. Do not infer details the message does not "
        "state, such as a species when only a genus is given.\n\n"
        f"Notifiable organisms for this evaluation: {organisms}. "
        f"{conditions['note']} A result is notifiable only if it is positive and identifies one of these.\n\n"
        "Patient identifiers in the PID segment have been removed on purpose; ignore those empty fields."
    )


def redact_pid(message: str) -> tuple[str, dict[int, str]]:
    """Blank PID identifier fields. Returns the redacted text and {PID field number: removed value}."""
    removed: dict[int, str] = {}
    out_lines = []
    for line in message.splitlines():
        if line.startswith("PID|"):
            fields = line.split("|")
            for idx in PID_IDENTIFIER_FIELDS:
                if idx < len(fields) and fields[idx]:
                    removed[idx] = fields[idx]
                    fields[idx] = ""
            line = "|".join(fields)
        out_lines.append(line)
    return "\n".join(out_lines) + "\n", removed


def identifying_values(removed: dict[int, str]) -> list[str]:
    """The distinctive parts of the removed fields: patient ID, family and given name, DOB,
    street, ZIP code and phone number. Generic parts (assigning authority, country, city,
    phone use codes) are left out: a city can legitimately appear in a facility name."""
    def comps(idx: int) -> list[str]:
        return removed.get(idx, "").split("^")

    def pick(parts: list[str], i: int) -> str:
        return parts[i] if i < len(parts) else ""

    phone = comps(13)
    values = [
        pick(comps(3), 0),                 # PID-3.1 patient ID
        pick(comps(5), 0), pick(comps(5), 1),  # PID-5 family, given name
        removed.get(7, ""),                # PID-7 date of birth
        pick(comps(11), 0), pick(comps(11), 4),  # PID-11 street, ZIP code
        next((p for p in reversed(phone) if p), ""),  # PID-13 local number
    ]
    return [v for v in values if v]


def assert_no_identifiers(redacted: str, removed: dict[int, str]) -> None:
    """Fail closed: stop before the API call if a PID identifier field is still filled,
    or any identifying value appears anywhere in the outgoing text."""
    pid = next((l.split("|") for l in redacted.splitlines() if l.startswith("PID|")), None)
    if pid is None:
        raise RuntimeError("No PID segment found; nothing was sent.")
    if any(idx < len(pid) and pid[idx] for idx in PID_IDENTIFIER_FIELDS):
        raise RuntimeError("A PID identifier field is still filled after redaction; nothing was sent.")
    if any(value in redacted for value in identifying_values(removed)):
        raise RuntimeError("Patient identifier still present after redaction; nothing was sent.")


def cost_usd(u: dict) -> float:
    return (u["input_tokens"] * PRICE_PER_MTOK["input"]
            + u["output_tokens"] * PRICE_PER_MTOK["output"]
            + u["cache_creation_input_tokens"] * PRICE_PER_MTOK["cache_write"]
            + u["cache_read_input_tokens"] * PRICE_PER_MTOK["cache_read"]) / 1_000_000


def extract_one(client: anthropic.Anthropic, system: str, message_id: str, redacted: str) -> dict:
    record: dict = {"message_id": message_id, "attempts": []}
    user_text = (f"Extract the surveillance fields from this HL7 message using the {TOOL_NAME} tool.\n\n"
                 f"<hl7_message>\n{redacted}</hl7_message>")
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            response = client.messages.create(
                model=MODEL,
                max_tokens=16000,
                system=system,
                tools=[EXTRACTION_TOOL],
                # Why "auto": not because thinking is on. claude-sonnet-5-5 rejects forced tool use
                # ({"type": "any"} or {"type": "tool", ...}) with a 400; Anthropic documents this as a
                # restriction of the model, not of the thinking setting.
                # Observed in testing on 2026-12-17 (default thinking settings): both forced modes
                # returned HTTP 400
                # invalid_request_error 'tool_choice: type "tool" and "any" are not supported for
                # this model.'
                # "auto" does not guarantee a tool call, so the prompt asks for one and extract_one()
                # retries once if none comes back. strict=True on the tool still guarantees the
                # arguments match the schema.
                tool_choice={"type": "auto"},
                output_config={"effort": "high"},  # the model's default, set explicitly for reproducibility
                messages=[{"role": "user", "content": user_text}],
            )
        except anthropic.APIStatusError as e:
            record["attempts"].append({"attempt": attempt, "error": f"{type(e).__name__} {e.status_code}: {e.message}"})
            continue
        except anthropic.APIConnectionError as e:
            record["attempts"].append({"attempt": attempt, "error": f"APIConnectionError: {e}"})
            continue

        usage = {k: getattr(response.usage, k, 0) or 0 for k in
                 ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")}
        tool_inputs = [b.input for b in response.content if b.type == "tool_use" and b.name == TOOL_NAME]
        record["attempts"].append({
            "attempt": attempt,
            "request_id": response._request_id,
            "model": response.model,
            "stop_reason": response.stop_reason,
            "stop_details": response.stop_details.to_dict() if getattr(response, "stop_details", None) else None,
            "usage": usage,
            "tool_calls": len(tool_inputs),
            "text": "".join(b.text for b in response.content if b.type == "text") or None,
        })
        if response.stop_reason == "tool_use" and tool_inputs:
            record["extraction"] = tool_inputs[0]
            return record
    record["extraction"] = None
    return record


def main() -> None:
    ap = argparse.ArgumentParser(description="Extract surveillance fields with Claude.")
    ap.add_argument("--run", required=True, help="run name; output goes to results/<run>/extractions.json")
    args = ap.parse_args()
    run_dir = RESULTS_DIR / args.run
    output_path = run_dir / "extractions.json"
    if output_path.exists():
        sys.exit(f"{output_path.relative_to(PROJECT_ROOT)} already exists; runs are never overwritten. "
                 "Pick a new --run name.")

    files = sorted(MESSAGES_DIR.glob("msg_*.hl7"))
    if not files:
        sys.exit(f"No messages found in {MESSAGES_DIR}")
    system = build_system_prompt()
    client = anthropic.Anthropic()

    records = []
    for path in files:
        redacted, removed = redact_pid(path.read_text(encoding="utf-8"))
        assert_no_identifiers(redacted, removed)
        rec = extract_one(client, system, path.stem, redacted)
        rec["redacted_pid_fields"] = sorted(PID_IDENTIFIER_FIELDS.values())
        status = "ok" if rec["extraction"] is not None else "FAILED"
        print(f"{path.stem}: {status} ({len(rec['attempts'])} attempt(s))")
        records.append(rec)

    totals = {k: 0 for k in ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")}
    for rec in records:
        for att in rec["attempts"]:
            for k in totals:
                totals[k] += att.get("usage", {}).get(k, 0)
    total_cost = cost_usd(totals)

    run_dir.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps({
        "model": MODEL,
        "run_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "price_per_mtok_usd": PRICE_PER_MTOK,
        "usage_totals": totals,
        "estimated_cost_usd": round(total_cost, 6),
        "system_prompt": system,
        "tool": EXTRACTION_TOOL,
        "records": records,
    }, indent=2) + "\n", encoding="utf-8")

    failed = [r["message_id"] for r in records if r["extraction"] is None]
    print(f"\nWrote {output_path.relative_to(PROJECT_ROOT)} ({len(records) - len(failed)}/{len(records)} extracted)")
    if failed:
        print(f"No extraction for: {', '.join(failed)}")
    print("\nToken usage")
    for k, v in totals.items():
        print(f"  {k:30} {v:>10,}")
    print(f"Estimated cost: ${total_cost:.4f} "
          f"(at ${PRICE_PER_MTOK['input']:.2f} in / ${PRICE_PER_MTOK['output']:.2f} out per million tokens)")


if __name__ == "__main__":
    main()
