# hl7-lab-surveillance-eval

Tests how accurately Claude extracts public health surveillance fields from HL7 v2.5.1 ORU^R01 lab messages.
**All data is synthetic** — no real patient information.

- `config.py` — model name (`MODEL`) and paths; loads `ANTHROPIC_API_KEY` from `.env`.
- `data/messages/msg_001..020.hl7` — 8 notifiable, 8 non-notifiable, 4 deliberately messy messages.
  Segments are separated by `\n` for readability (HL7 uses `\r`); parsers should accept both.
- `data/labels.json` — gold answers. **DRAFT until hand-reviewed**; see `_review_flags` inside.
- `scripts/build_synthetic_data.py` — regenerates the messages. It will not overwrite an existing
  `labels.json` unless you pass `--force` (which would discard hand corrections).
