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

### Notifiable list names (after run 1)

All four of run 1's errors were in `organism` (msg_002, msg_005, msg_006,
msg_018). The model answered "Measles", "Hepatitis A" and "Influenza A" where
the labels say "Measles virus", "Hepatitis A virus" and "Influenza A virus".
Those short names came from `notifiable_conditions.json`, which the extraction
prompt includes: the list and the labels used different names for the same
organisms. Run 1's results are kept unchanged in `results/run1/`.

Fix: three list entries were renamed to match the label strings exactly. The
prompt template and the labels were not changed, but the list text inside the
prompt changes with them.

| Before | After |
|---|---|
| Measles | Measles virus |
| Hepatitis A | Hepatitis A virus |
| Influenza A | Influenza A virus |

Check of every list entry against every notifiable label after the rename:

| List entry | Notifiable labels | Match |
|---|---|---|
| Salmonella | msg_001 "Salmonella" | exact |
| Measles virus | msg_002 "Measles virus" | exact |
| Mycobacterium tuberculosis | msg_003 "Mycobacterium tuberculosis complex" | **differs** (list is broader) |
| Legionella | msg_004 "Legionella" | exact |
| Hepatitis A virus | msg_005 "Hepatitis A virus" | exact |
| Influenza A virus | msg_006, msg_018 "Influenza A virus" | exact |
| Campylobacter | msg_007 "Campylobacter jejuni" | **differs** (list is genus, label is species) |
| Neisseria meningitidis | msg_008 "Neisseria meningitidis" | exact |
| Shigella | msg_019 "Shigella sonnei" | **differs** (list is genus, label is species) |

Decision: the three broader entries stay as they are. Renaming them would
narrow the rule (for example, "Campylobacter jejuni" would no longer cover a
Campylobacter coli result), not just change its spelling. They caused no
errors in run 1 or run 2.

### is_notifiable matching rule

Used by `src/evaluate.py` to check labels and to explain `is_notifiable` errors:

A result is notifiable when `is_positive` is `true` **and** its organism
contains a list entry as whole words, ignoring case (for example
"Mycobacterium tuberculosis complex" contains "Mycobacterium tuberculosis";
"Legionellaceae" does not contain "Legionella").

For every current label the entry appears at the start of the organism, so
"label organism starts with the list entry" gives the same answers here.
All 20 labels agree with this rule. The extraction prompt states the rule in
words ("notifiable only if it is positive and identifies one of these"); the
model is not given this exact matching procedure.
