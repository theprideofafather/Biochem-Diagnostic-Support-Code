# Test reports for the demonstration

Every file is in `test-reports/`. All of them are **invented**: no real patient appears in any of
them. Each folder has an `answer_key.csv` that says what the system should do with every row.

The numbers below were checked on 5 November 2026. Every file was uploaded, in this order, into a
fresh database built from this zip, and every count matched its answer key.

Sign in as a **lab scientist**, open **Upload**, and upload one file at a time.

## Suggested order for the defence

| # | File | What it shows | What you should see |
|---|---|---|---|
| 1 | `l1/report.csv` | CSV, one row per result. Critical values, and a possible critical sent to review. | 274 stored, 48 to review, 15 out of scope, 1 duplicate. 40 range flags, **2 critical** (potassium 7.1 mmol/L, patient **CSVA-0007**), 13 comments. The review queue puts CSVA-0007's triglycerides "108 mmol/L" (a misplaced decimal point) **at the top**, as a possible critical. |
| 2 | `l3/reports/report_0001.pdf` to `report_0007.pdf` | Typed PDF reports for 3 patients, uploaded in order. | 69 stored, 16 to review, 7 out of scope, 1 duplicate in total. `report_0001.pdf` has no sex, so all 4 rows go to review. `report_0007.pdf` puts a fasting glucose read as 5.0 mg/dL (0.3 mmol/L) at the top of the review queue as a possible critical (patient **PDF-0003**). |
| 3 | `l4/reports/report_0001.txt` to `report_0009.txt` | Analyser slips saved as plain text. | 57 stored, 38 to review, 8 out of scope. `report_0006.txt` is clean (18 stored, nothing to review). Slips with no hospital number or an impossible date go to review, with the reason shown. |
| 4 | `l2/report.csv` | CSV, one row per visit, one column per test. Change since the last result. | 157 stored, 84 to review, 8 out of scope, 1 duplicate. 20 range flags and **2 change flags**: LDL rose 2.3 to 3.1 mmol/L (**CSVB-0001**); HbA1c rose 41 to 46 mmol/mol (**CSVB-0002**). |
| 5 | `trends/visit_1_…csv` to `visit_5_…csv`, **in order** | Five visits five weeks apart. Trends over time. | Nothing goes to review. No trend flag until visit 3, then 8 per visit: **24 trend flags** after visit 5. Open **TRND-0001** and choose **Creatinine** to see the rise on the chart. **TRND-0004** is the control: no trend. |
| 6 | Any file above, uploaded a second time | Duplicate protection. | Refused: the system recognises the file by its contents. |

## Every file, one by one

| File | Patients | Stored | To review | Out of scope | Duplicate | Flags raised | Comments |
|---|---|---|---|---|---|---|---|
| `l1/report.csv` | CSVA-0001 to 0008 | 274 | 48 | 15 | 1 | 40 range (2 critical) | 13 |
| `l2/report.csv` | CSVB-0001 to 0006 | 157 | 84 | 8 | 1 | 20 range, 2 change | 6 |
| `l3/reports/report_0001.pdf` | PDF-0001 | 0 | 4 | 0 | 0 | none | 0 |
| `l3/reports/report_0002.pdf` | PDF | 8 | 0 | 0 | 0 | none | 0 |
| `l3/reports/report_0003.pdf` | PDF | 17 | 1 | 1 | 1 | 2 range | 0 |
| `l3/reports/report_0004.pdf` | PDF | 15 | 3 | 2 | 0 | 2 range | 0 |
| `l3/reports/report_0005.pdf` | PDF | 5 | 2 | 0 | 0 | 1 range | 0 |
| `l3/reports/report_0006.pdf` | PDF | 14 | 5 | 2 | 0 | 1 range | 0 |
| `l3/reports/report_0007.pdf` | PDF-0003 | 10 | 1 (possible critical) | 2 | 0 | none | 0 |
| `l4/reports/report_0001.txt` | SLIP | 3 | 2 | 0 | 0 | 1 range | 0 |
| `l4/reports/report_0002.txt` | SLIP | 15 | 1 | 2 | 0 | 2 range | 0 |
| `l4/reports/report_0003.txt` | SLIP | 0 | 3 | 0 | 0 | none | 0 |
| `l4/reports/report_0004.txt` | SLIP | 9 | 2 | 2 | 0 | 2 range | 1 |
| `l4/reports/report_0005.txt` | SLIP | 0 | 13 | 0 | 0 | none | 0 |
| `l4/reports/report_0006.txt` | SLIP | 18 | 0 | 0 | 0 | 1 range | 0 |
| `l4/reports/report_0007.txt` | SLIP | 12 | 0 | 2 | 0 | none | 0 |
| `l4/reports/report_0008.txt` | SLIP | 0 | 8 | 0 | 0 | none | 0 |
| `l4/reports/report_0009.txt` | SLIP | 0 | 9 | 2 | 0 | none | 0 |
| `trends/visit_1_2026-05-12.csv` | TRND-0001 to 0004 | 15 | 0 | 0 | 0 | 1 range | 0 |
| `trends/visit_2_2026-06-16.csv` | TRND | 15 | 0 | 0 | 0 | 5 range | 3 |
| `trends/visit_3_2026-07-21.csv` | TRND | 15 | 0 | 0 | 0 | 7 range, 8 trend | 5 |
| `trends/visit_4_2026-08-25.csv` | TRND | 15 | 0 | 0 | 0 | 7 range, 8 trend | 5 |
| `trends/visit_5_2026-09-29.csv` | TRND | 15 | 0 | 0 | 0 | 8 range, 8 trend | 6 |

PDF patients are PDF-0001 to 0003 and slip patients SLIP-0001 to 0003; the answer keys say which
row belongs to whom. The counts for a PDF, slip or trend file assume the files before it in its
folder were uploaded first.

## What the four outcomes mean

- **Stored**: read with certainty, checked against the patient's reference range, flagged if needed.
- **To review**: something is wrong or unsure (missing sex, misspelt test name, missing unit, a
  value that cannot be real, a date in the future). A person decides; the reason is shown.
- **Out of scope**: a test the system does not cover (for example a full blood count). Set aside
  with a reason, never silently dropped.
- **Duplicate**: the same result twice in one file, kept once.

About 1 row in 10 in the CSV, PDF and slip files carries a deliberate fault, so the review queue
fills up. That is intended: it shows that the system never silently accepts a wrong value.

How the files were generated: `test-reports/HOW_THEY_WERE_MADE.md`.
