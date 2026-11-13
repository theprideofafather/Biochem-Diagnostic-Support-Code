# Seed data

These files are the starting reference data. They are loaded into the database, where the
system reads them (AGENTS.md: ranges and thresholds live in the database, not in code).
Keeping them as files means every change is version-controlled and can be reviewed.

| File | What it holds |
|---|---|
| `biomarkers.csv` | The 19 routine biomarkers (REQUIREMENTS §4) and 3 respiratory ones (D-143), canonical units and decimal places, plausibility limits |
| `biomarker_aliases.csv` | Test names labs use, and what each one actually measured (D-011) |
| `unit_conversions.csv` | The allow-list of accepted units, with factor, offset and source |
| `out_of_scope_tests.csv` | Known tests we don't cover, recorded but not reviewed (D-013) |
| `reference_ranges.csv` | Adult reference intervals and critical limits, with sources (D-034, D-040) |
| `analysis_thresholds.csv` | Delta and trend thresholds per test, with sources (Stage 3, D-047, D-052) |
| `insight_rules.json` | The 16 reviewed interpretive comment rules, reviewer's role and date (D-052) |
| `guidance_rules.json` | The 9 respiratory and tuberculosis comment rules, checked against the published guidance each cites (D-143, D-145) |
| `coded_answers.csv` | The answers of the coded tests, GeneXpert MTB/RIF and sputum AFB smear, in order, with sources (D-145) |
| `coded_answer_names.csv` | The wordings labs print for each answer, or the reason a wording goes to review (D-145) |
| `printed_range_checks.csv` | Printed ranges that show a value is really another measurement (A2, D-052) |

## Status: provisional, to be reviewed

- **Plausibility limits are set wide on purpose.** They only catch impossible values, such as a
  typing error or a value in the wrong unit column. They are not clinical thresholds and are
  never used for flagging. Each upper limit must sit beyond any extreme but survivable value, or
  a critical result would be quarantined instead of flagged. After Gemini review 2 (F-08), ALT and
  AST went to 30000 U/L (paracetamol poisoning can exceed 10000), triglycerides to 250 mmol/L
  (severe hypertriglyceridaemia can exceed 100), and glucose to 150 mmol/L (survivors above 140
  are recorded). Lower limits sit above zero where a value is easily typed in the wrong unit
  (HbA1c 5.8 is a % value; D-024), but stay low for glucose and bicarbonate, which have critical
  low values. The expert response (D-029) agreed with 15 of the 19 and widened four: ALP to
  10000 U/L, total bilirubin to 1500 µmol/L (sickle cell crisis with hepatitis), HDL down to
  0.05 mmol/L, HbA1c to 9–250 mmol/mol.
- **`canonical_places`** is how many decimal places a converted value is rounded to, following
  common SI reporting (whole numbers for U/L, µmol/L, g/L, mmol/mol; one place for urea, K,
  glucose, cholesterol, LDL; two for HDL and triglycerides). Confirmed in the expert response
  (D-029). Cholesterol and LDL stay at one place while the cut-offs they are checked against are
  written to one place (5.2, 3.4); see D-023.
- **Conversion factors** are derived from molar masses, as shown in each `source`. The expert
  response confirmed every factor (D-029); those rows say "confirmed by the consulting scientist".
  Tietz is cited without page or chapter numbers (D-135). Source and reason text shown to users
  carries no decision numbers or dates; this README and DECISIONS.md keep the history (D-159). The urea-as-BUN check in `printed_range_checks.csv` dropped its
  page number too (D-137).
- **LOINC codes are blank** until each one has been checked on loinc.org.
- **Reference ranges** (`reference_ranges.csv`) are the consulting scientist's Stage 2 adult
  intervals and critical limits (D-034), with sources as given. `high_is_cutoff` marks NCEP lipid
  cut-offs written "< x", where x itself is High. The `conventional_*` columns hold the lipid
  limits as NCEP writes them in mg/dL (200, 130, 150, TG critical 1000), so a result printed in
  mg/dL is compared as printed (D-075). HDL has none: the scientist's 1.00 and 1.20 mmol/L are not
  roundings of NCEP's 40 and 50 mg/dL, so HDL is compared in mmol/L until she confirms (D-082). Ages run from 18 to 130 (`age_max_years` 131 is
  exclusive). ALP has a range for each sex (men 40-129, women 35-104 U/L; D-047). Tietz is cited without page or chapter
  numbers, which could not be checked against the book (D-135). The loader refuses the file
  if limits are out of order, rows overlap, an adult of either sex has no range, or a limit has
  more decimal places than the biomarker is rounded to (D-040).
- **Analysis thresholds and comment rules** come from the scientist's Stage 3 answers (D-047), each with
  the source she gave. One trend guard is ours (D-052); it was agreed in the signed follow-up, which was prepared with
  an AI tool, so it is recorded as their confirmation, not an independent expert check (D-105).
- **Changing a comment rule** (D-111): edit the rule in `insight_rules.json`, keep its `code`, set
  `reviewed_by` and `reviewed_on` to the review that approved the change, then run
  `seed_db.py --update-rules`. The stored version is retired and kept, and the change is loaded
  as the next version. If any changed rule's `reviewed_on` is not later than its stored version's
  review, the whole run is refused and nothing changes (R48-01). A change to a rule's citation
  (`source_reference`) alone keeps the review date, since it does not change what was reviewed (D-135). Without `--update-rules`, a
  changed rule is only listed.
- **The respiratory panel** (D-143): CRP, procalcitonin (PCT) and pleural fluid adenosine
  deaminase (ADA_PF). Their ranges and the five rules in `guidance_rules.json` were checked against
  the published sources each row cites (Mayo Clinic Laboratories test catalog, NICE CG191, the
  procalcitonin trials, two ADA meta-analyses); no expert has reviewed them, so they name no
  reviewer and the database records them as checked against published guidance. Each range is
  written "< x" (`high_is_cutoff`), so x itself is High. Pleural ADA's limit is a diagnostic cut-off,
  not a population interval. They get no delta or trend thresholds yet (`NO_DELTA_OR_TREND`): CRP
  and procalcitonin move within hours to days in an acute illness, and pleural fluid is rarely
  sampled twice. A bare "ADA" is out of scope, because the specimen isn't stated; "hs-CRP" is too,
  because it is used for cardiovascular risk with different cut-offs.
- **The coded tests** (D-145): GeneXpert MTB/RIF and sputum AFB smear report a finding, not a
  number. Each has a list of answers in order (`coded_answers.csv`), and a result is stored as its
  answer's rank, so the ranges, flags and comment rules for numbers work on it unchanged; the
  screens and the AI assistant only ever show the answer. A coded test's plausible limits are its
  first and last rank, it has no unit (one conversion row, for no unit), and it gets no delta or
  trend check. Its range is a cut-off on the ranks: GeneXpert 2 and above (MTB detected) is
  abnormal and 4 (rifampicin resistance detected) critical; smear 2 and above (scanty or more) is
  abnormal. `coded_answer_names.csv` lists the wordings: matching ignores case and punctuation and
  the GeneXpert level words (very low, low, medium, high), and is otherwise exact; "trace" (Xpert
  Ultra only) goes to review. A wording
  can instead name a reason to review, for an invalid run or a result missing its rifampicin part
  or its grade.
- **Changing a guidance rule**: as for an expert rule, but the date to move on is `checked_on`.
- **Test names** come from the expert response and the sample templates (D-029), each listed
  exactly. Brackets are not stripped automatically, because "Glucose (fasting)" would become
  "Glucose", which means random glucose. "Total CO2" and "tCO2" are bicarbonate; a bare "CO2" is
  not, because on a blood-gas report it can mean pCO₂.
