# Test reports for the demonstration

Every file is in `test-reports/`. All of them are **invented**: no real patient appears in any of
them. Each folder has an `answer_key.csv` that says what the system should do with every result.

This is the **defence set**: new files, with patients of their own (prefixes DEFA, DEFB, DEFP, DEFS,
DEFT, DEFC and DEFX). None of them is the same file as the samples in the project's
`docs/sample-reports/`, so none has been uploaded to the app before and none is refused as a
duplicate.

The numbers below were checked on 13 November 2026: every file was uploaded, in this order, into a
fresh test database, against the version of the system in this zip, and every count matched its
answer key. Together the files raise every one of the 25 comment rules at least once, and show
critical values both high and low.

Sign in as a **lab scientist**, open **Upload**, and upload one file at a time.

## Suggested order for the defence

| # | File | What it shows | What you should see |
|---|---|---|---|
| 1 | `l1/report.csv` | CSV, one row per result. Critical values, and a possible critical sent to review. | 222 stored, 32 to review, 19 out of scope. 58 range flags, **3 critical**: potassium 7.0 mmol/L for **DEFA-0001**, **DEFA-0003** and **DEFA-0007**. 1 change flag (DEFA-0007's HDL, 1.37 to 1.66 mmol/L), 18 comments. The review queue puts DEFA-0007's potassium "6.9 mEq/L" (in a row with an extra column) **at the top**, as a possible critical. |
| 2 | `l3/reports/report_0001.pdf` to `report_0011.pdf`, in order | Typed PDF reports for 3 patients. | 67 stored, 7 to review, 10 out of scope in total. `report_0001.pdf` and `report_0002.pdf` hold only tests the system doesn't cover, so every row is set aside as out of scope. `report_0003.pdf` sends DEFP-0002's random glucose "116" with **no unit** to the top of the review queue: in mmol/L it would be critical. `report_0008.pdf` has a **critical** potassium of 6.9 mmol/L (**DEFP-0003**). |
| 3 | `l4/reports/report_0001.txt` to `report_0013.txt`, in order | Analyser slips saved as plain text. | 104 stored, 20 to review, 4 out of scope. `report_0007.txt` sends all 8 of its rows to review, with the reason shown. |
| 4 | `l2/report.csv` | CSV, one row per visit, one column per test. Change since the last result. | 164 stored, 11 to review, 25 out of scope, 1 duplicate. 20 range flags, **1 critical** (potassium 6.7 mmol/L, **DEFB-0002**) and **2 change flags**: HbA1c 34 to 39 mmol/mol (**DEFB-0002**); LDL 3.6 to 4.7 mmol/L (**DEFB-0004**). Two triglycerides with a slipped decimal point ("9100.00" and "18100.00" mmol/L) go to the top of the review queue as possible criticals. |
| 5 | `trends/visit_1_…csv` to `visit_5_…csv`, **in order** | Five visits five weeks apart. Trends over time. | Nothing goes to review. No trend flag until visit 3, then 8 per visit: **24 trend flags** after visit 5. Open **DEFT-0001** and choose **Creatinine** to see the rise on the chart. **DEFT-0004** is the control: no trend. |
| 6 | `cough/reports/report_0001.pdf` to `slip_0002.txt` | The respiratory tests in PDFs and slips: CRP, procalcitonin, pleural fluid ADA. | Everything stored, nothing to review. **DEFC-0001** bacterial pneumonia (CRP 186, procalcitonin 2.40); **DEFC-0002** viral (CRP 41, procalcitonin 0.08); **DEFC-0003** tuberculous pleurisy (pleural ADA 74, with the comment that a low procalcitonin does not exclude TB); **DEFC-0004** CRP printed in mg/dL and stored as 126.0 mg/L; **DEFC-0005** the control. |
| 7 | `cough/tb_clinic.csv` | The TB tests, which report a word, not a number. | 12 stored, 1 to review. **DEFC-0007**: rifampicin resistance detected, a **critical** flag. **DEFC-0009**: GeneXpert "ERROR" goes to review ("repeat the test"), and the repeat two days later is stored. **DEFC-0010**: rifampicin resistance indeterminate, abnormal but not critical. |
| 8 | `extra/report.csv` | Comment rules and critical lows the other files don't reach. Written by hand. | 23 stored, nothing to review. 15 range flags, **4 critical, all low**: **DEFX-0004**'s eGFR 9 (with the comment that eGFR is at or below 15); **DEFX-0006**'s sodium 116, potassium 2.3 and random glucose 1.9 mmol/L. Comments: **DEFX-0001** cholestatic pattern (ALP and bilirubin both raised); **DEFX-0002** bilirubin raised with normal liver enzymes; **DEFX-0003** urea raised with normal creatinine; **DEFX-0005** triglycerides 4.52 or higher, so a calculated LDL is unreliable. |
| 9 | Any file above, uploaded a second time | Duplicate protection. | Refused: the system recognises the file by its contents. |

## Every file, one by one

| File | Patients | Stored | To review | Out of scope | Duplicate | Flags raised | Comments |
|---|---|---|---|---|---|---|---|
| `l1/report.csv` | DEFA-0001 to 0008 | 222 | 32 | 19 | 0 | 58 range (3 critical), 1 change | 18 |
| `l3/reports/report_0001.pdf` | DEFP-0001 | 0 | 0 | 3 | 0 | none | 0 |
| `l3/reports/report_0002.pdf` | DEFP-0001 | 0 | 0 | 3 | 0 | none | 0 |
| `l3/reports/report_0003.pdf` | DEFP-0002 | 11 | 2 (one possible critical) | 2 | 0 | 3 range | 0 |
| `l3/reports/report_0004.pdf` | DEFP-0002 | 7 | 0 | 0 | 0 | 3 range | 1 |
| `l3/reports/report_0005.pdf` | DEFP-0002 | 3 | 0 | 0 | 0 | none | 0 |
| `l3/reports/report_0006.pdf` | DEFP-0002 | 13 | 2 | 1 | 0 | 2 range | 1 |
| `l3/reports/report_0007.pdf` | DEFP-0003 | 5 | 0 | 1 | 0 | none | 0 |
| `l3/reports/report_0008.pdf` | DEFP-0003 | 9 | 1 | 0 | 0 | 2 range (1 critical) | 1 |
| `l3/reports/report_0009.pdf` | DEFP-0003 | 7 | 0 | 0 | 0 | none | 0 |
| `l3/reports/report_0010.pdf` | DEFP-0003 | 4 | 1 | 0 | 0 | none | 0 |
| `l3/reports/report_0011.pdf` | DEFP-0003 | 8 | 1 | 0 | 0 | 2 range | 0 |
| `l4/reports/report_0001.txt` | DEFS-0001 | 9 | 1 | 0 | 0 | 1 range | 1 |
| `l4/reports/report_0002.txt` | DEFS-0001 | 6 | 1 | 0 | 0 | 4 range | 2 |
| `l4/reports/report_0003.txt` | DEFS-0001 | 12 | 1 | 0 | 0 | 4 range | 3 |
| `l4/reports/report_0004.txt` | DEFS-0001 | 15 | 2 | 0 | 0 | 3 range | 1 |
| `l4/reports/report_0005.txt` | DEFS-0001 | 12 | 1 | 0 | 0 | 3 range | 1 |
| `l4/reports/report_0006.txt` | DEFS-0002 | 4 | 0 | 2 | 0 | 1 range | 0 |
| `l4/reports/report_0007.txt` | DEFS-0002 | 0 | 8 | 0 | 0 | none | 0 |
| `l4/reports/report_0008.txt` | DEFS-0002 | 10 | 3 | 0 | 0 | 3 range | 1 |
| `l4/reports/report_0009.txt` | DEFS-0002 | 3 | 0 | 0 | 0 | none | 0 |
| `l4/reports/report_0010.txt` | DEFS-0002 | 8 | 0 | 1 | 0 | 1 range | 0 |
| `l4/reports/report_0011.txt` | DEFS-0003 | 7 | 2 | 1 | 0 | 1 range | 0 |
| `l4/reports/report_0012.txt` | DEFS-0003 | 1 | 0 | 0 | 0 | none | 0 |
| `l4/reports/report_0013.txt` | DEFS-0003 | 17 | 1 | 0 | 0 | 4 range | 2 |
| `l2/report.csv` | DEFB-0001 to 0006 | 164 | 11 | 25 | 1 | 20 range (1 critical), 2 change | 11 |
| `trends/visit_1_2026-05-12.csv` | DEFT-0001 to 0004 | 15 | 0 | 0 | 0 | 1 range | 0 |
| `trends/visit_2_2026-06-16.csv` | DEFT | 15 | 0 | 0 | 0 | 5 range | 3 |
| `trends/visit_3_2026-07-21.csv` | DEFT | 15 | 0 | 0 | 0 | 7 range, 8 trend | 5 |
| `trends/visit_4_2026-08-25.csv` | DEFT | 15 | 0 | 0 | 0 | 7 range, 8 trend | 5 |
| `trends/visit_5_2026-09-29.csv` | DEFT | 15 | 0 | 0 | 0 | 8 range, 8 trend | 6 |
| `cough/reports/report_0001.pdf` | DEFC-0001 | 7 | 0 | 0 | 0 | 6 range | 4 |
| `cough/reports/report_0002.pdf` | DEFC-0002 | 2 | 0 | 0 | 0 | 1 range | 2 |
| `cough/reports/report_0003.pdf` | DEFC-0003 | 4 | 0 | 0 | 0 | 3 range | 4 |
| `cough/reports/slip_0001.txt` | DEFC-0004 | 2 | 0 | 0 | 0 | 2 range | 2 |
| `cough/reports/slip_0002.txt` | DEFC-0005 | 2 | 0 | 0 | 0 | none | 0 |
| `cough/tb_clinic.csv` | DEFC-0006 to 0010 | 12 | 1 | 0 | 0 | 8 range (1 critical) | 11 |
| `extra/report.csv` | DEFX-0001 to 0006 | 23 | 0 | 0 | 0 | 15 range (4 critical) | 7 |

The counts for a PDF, slip or trend file assume the files before it in its folder were uploaded
first. In `l2/report.csv`, one row has an extra column, so its 7 results go to review as one record;
the answer key lists them one by one.

## What the four outcomes mean

- **Stored**: read with certainty, checked against the patient's reference range, flagged if needed.
- **To review**: something is wrong or unsure (missing sex, misspelt test name, missing unit, a
  value that cannot be real, a date in the future, a failed GeneXpert run). A person decides; the
  reason is shown.
- **Out of scope**: a test the system does not cover (for example a full blood count). Set aside
  with a reason, never silently dropped.
- **Duplicate**: the same result twice in one file, kept once.

About 1 row in 10 in the generated CSV, PDF and slip files carries a deliberate fault, so the review
queue fills up. That is intended: it shows that the system never silently accepts a wrong value.

How the files were made: `test-reports/HOW_THEY_WERE_MADE.md`.
