# Label review notes

Decisions made while reviewing the draft `labels.json`. These replace the
`_review_flags` block that was in the draft.

## Notifiable rule set

What counts as notifiable is defined in `notifiable_conditions.json`. It is a
demo rule set for this evaluation only, not any real jurisdiction's notifiable
disease list. It includes Influenza A (msg_006 and msg_018) and Shigella (msg_019).

## Decisions

| Message(s) | Decision | Reasoning |
|---|---|---|
| msg_009 – msg_017 | `is_positive` stays `null` | "Positive" does not apply to numeric chemistry and blood-count results. `null` means "not applicable", not "negative". |
| msg_018 | `result_value` stays the raw `"POS"`; `is_positive` is `true` | The label records what was sent. Turning "POS" into "Positive" is scored through `is_positive`, not by rewriting the value. |
| msg_019 | `is_notifiable` is `true` | Shigella is on the demo list, even though it was not one of the 8 original notifiable organisms. |
| msg_020 | `is_notifiable` is `false`; `organism` is `null` | The TB test was negative, so there is nothing to report and no organism was found. The organism the test looked for is not counted as found. |

## Resolved

### Code check

The LOINC and SNOMED CT codes were written from memory when the data was
generated. After review, these three corrections were applied to the message
(OBR-4 and OBX-3), `labels.json` and the case definitions in
`scripts/build_synthetic_data.py`:

| Message | Field | Before | After |
|---|---|---|---|
| msg_002 | LOINC code | 7966-5 | 21503-8 (name unchanged: "Measles virus IgM Ab [Presence] in Serum") |
| msg_004 | Test name | Legionella pneumophila 1 Ag [Presence] in Urine | Legionella sp Ag [Presence] in Urine (LOINC 32781-7 unchanged) |
| msg_006 | Test name | Influenza virus A RNA [Presence] in Respiratory specimen by NAA with probe detection | Influenza virus A RNA [Presence] in Respiratory system specimen by NAA with probe detection (LOINC 92142-9 unchanged) |

### msg_004 organism

`organism` changed from "Legionella pneumophila serogroup 1" to "Legionella",
in `labels.json` and in the generator's case definition. The message itself
was not changed.

Reason: the label must only contain what can be read from the message, and
the test name is genus-level ("Legionella sp Ag [Presence] in Urine"). Nothing
in the message names the species or serogroup.
