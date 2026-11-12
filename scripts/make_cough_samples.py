"""Writes docs/sample-reports/cough/: the respiratory and TB tests (D-143, D-145) in every layout
that can carry them, for showing at the defence. Fixed, invented values; no randomness.

    backend/.venv/Scripts/python scripts/make_cough_samples.py docs/sample-reports/cough [PREFIX]

PREFIX (default COUGH) starts every patient reference, so a second copy for another database, such
as the defence set, has patients and files of its own.

- reports/report_0001.pdf to 0003 (L3, typed PDFs) and reports/slip_0001.txt to 0002 (L4, analyser
  slips): CRP, procalcitonin and pleural fluid ADA, the numeric tests, beside routine tests.
- tb_clinic.csv (L2, one row per report, a column per test): GeneXpert MTB/RIF and sputum AFB smear.
  These report a word, not a number, and only the CSV layouts read them (D-145); the column's
  "[result]" is there because L2 needs a unit in brackets, and a coded test's unit is not used.
- answer_key.csv: what the system should do with every result, by file, printed test name and unit.

Patients are COUGH-0001 to COUGH-0010, so these files never meet the other samples' patients.
"""

import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import report_documents  # noqa: E402

OUT = Path(sys.argv[1])
PREFIX = sys.argv[2] if len(sys.argv) > 2 else "COUGH"
NAME = "SYNTHETIC PATIENT"
FOOTER = ["Comment: synthetic report for testing; no real patient data.", "Reviewed By: MLS (synthetic)"]
KEY_HEADER = ["file", "test", "unit", "expected", "patient_ref", "sex", "dob", "age", "collected_at",
              "biomarker_code", "comparator", "value", "note"]

# One printed report each: file, title, column headings, grid lines, header pairs, patient (for the
# key), and sections of (heading, rows). A row is (printed test, value, unit, lab's flag, code,
# stored value, note); the stored value is in the system's unit.
PRINTED = [
    ("report_0001.pdf",
     ["LAGOS METROPOLITAN UNIVERSITY TEACHING HOSPITAL (LMUTH)", "DEPARTMENT OF CHEMICAL PATHOLOGY"],
     ["Investigation", "Result", "Unit", "Flag", "Adult Reference Interval"], True,
     [("Patient Name", NAME), ("Lab Accession No", "CHM/26/40871"), ("Hospital No", "COUGH-0001"),
      ("Sample Collected", "04/11/2026  09:15 AM"), ("Age / DOB", "58 Yrs"), ("Report Authorised", "04/11/2026"),
      ("Sex", "Male")],
     ("COUGH-0001", "M", "", "58", "2026-11-04 09:15"),
     [("INFECTION MARKERS", [
         ("C-reactive protein (CRP)", "186", "mg/L", "H", "CRP", "186", "bacterial pneumonia pattern"),
         ("Procalcitonin (PCT)", "2.40", "ng/mL", "H", "PCT", "2.40", ""),
      ]),
      ("RENAL FUNCTION", [
          ("Urea", "9.8", "mmol/L", "H", "UREA", "9.8", ""),
          ("Creatinine", "118", "µmol/L", "H", "CREA", "118", ""),
      ]),
      ("ELECTROLYTES", [
          ("Sodium", "132", "mmol/L", "L", "NA", "132", ""),
          ("Potassium", "4.1", "mmol/L", "", "K", "4.1", ""),
      ]),
      ("LIVER FUNCTION TEST (LFT)", [
          ("Albumin", "32", "g/L", "L", "ALB", "32", ""),
      ])]),
    ("report_0002.pdf",
     ["LIFECARE MEDICAL DIAGNOSTICS & BIOMEDICAL SERVICES LTD."],
     ["Test Name", "Result", "Units", "Remark", "Reference Value (Kit Insert)"], True,
     [("Patient Name", NAME), ("Sample Date", "04-11-2026 10:30"), ("Age / Gender", "27 Years / Female"),
      ("Report Date", "04-11-2026"), ("Patient ID", "COUGH-0002")],
     ("COUGH-0002", "F", "", "27", "2026-11-04 10:30"),
     [("INFECTION MARKERS", [
         ("C-reactive protein", "41", "mg/L", "High", "CRP", "41", "viral chest infection pattern"),
         ("Procalcitonin", "0.08", "ng/mL", "Normal", "PCT", "0.08", ""),
      ])]),
    ("report_0003.pdf",
     ["APEXCARE REFERENCE LABORATORIES NIGERIA"],
     ["Assay Code / Name", "Result", "Units", "Flag", "Reference Interval"], True,
     [("Patient ID / Name", f"COUGH-0003 / {NAME}"), ("Collected", "04/11/2026 11:00"),
      ("DOB / Age / Sex", "(46 Yrs) / Male"), ("Reported", "04/11/2026")],
     ("COUGH-0003", "M", "", "46", "2026-11-04 11:00"),
     [("PLEURAL FLUID ANALYSIS", [
         ("Pleural fluid ADA", "74", "U/L", "H", "ADA_PF", "74", "tuberculous pleurisy pattern"),
      ]),
      ("SERUM", [
          ("CRP", "48", "mg/L", "H", "CRP", "48", ""),
          ("PCT", "0.11", "ng/mL", "", "PCT", "0.11", ""),
          ("Albumin", "30", "g/L", "L", "ALB", "30", ""),
      ])]),
    ("slip_0001.txt",
     ["MINDRAY BS-240 AUTO ANALYSER", "BIOCHEMISTRY DEPT SLIP"], ["ITEM", "RESULT", "UNIT", "FLAG", "REF.R"], False,
     [("SAMPLE ID", "0412"), ("POS", "A-7"), ("PAT ID", "COUGH-0004"), ("SEX", "F"), ("AGE", "63"),
      ("DATE", "04/11/2026"), ("TIME", "13:20")],
     ("COUGH-0004", "F", "", "63", "2026-11-04 13:20"),
     [("", [
         ("CRP", "12.6", "mg/dL", "H", "CRP", "126.0", "printed in mg/dL, stored as 126.0 mg/L"),
         ("PCT", "0.92", "µg/L", "H", "PCT", "0.92", "printed in µg/L, the same as ng/mL"),
      ])]),
    ("slip_0002.txt",
     ["MINDRAY BS-240 AUTO ANALYSER", "BIOCHEMISTRY DEPT SLIP"], ["ITEM", "RESULT", "UNIT", "FLAG", "REF.R"], False,
     [("SAMPLE ID", "0418"), ("POS", "A-12"), ("PAT ID", "COUGH-0005"), ("SEX", "M"), ("AGE", "35"),
      ("DATE", "04/11/2026"), ("TIME", "14:05")],
     ("COUGH-0005", "M", "", "35", "2026-11-04 14:05"),
     [("", [
         ("CRP", "2.1", "mg/L", "", "CRP", "2.1", "control: nothing raised"),
         ("PCT", "0.04", "ng/mL", "", "PCT", "0.04", ""),
      ])]),
]

# The TB clinic's export: one row per report. Each result: (printed text, expected, code, rank, note).
WIDE_COLUMNS = ["GeneXpert MTB/RIF [result]", "Sputum AFB smear [result]", "CRP [mg/L]", "Procalcitonin [ng/mL]"]
CODES = ["XPERT", "AFB", "CRP", "PCT"]
WIDE = [
    (("COUGH-0006", "M", "", "39", "2026-11-05 09:00"),
     ["MTB DETECTED HIGH; RIF Resistance NOT DETECTED", "3+", "62", "0.14"],
     ["2", "5", "62", "0.14"], "pulmonary TB, rifampicin-susceptible; procalcitonin low, as TB doesn't raise it"),
    (("COUGH-0007", "F", "", "44", "2026-11-05 09:20"),
     ["MTB DETECTED MEDIUM; RIF Resistance DETECTED", "2+", "", ""],
     ["4", "4", "", ""], "rifampicin-resistant TB: a critical result"),
    (("COUGH-0008", "M", "", "67", "2026-11-05 09:40"),
     ["MTB NOT DETECTED", "Scanty 4", "", ""],
     ["1", "2", "", ""], "smear positive, GeneXpert negative"),
    (("COUGH-0009", "F", "", "31", "2026-11-05 10:00"),
     ["ERROR", "Negative", "", ""],
     ["", "1", "", ""], "the GeneXpert run failed: to review, repeat the test"),
    (("COUGH-0009", "F", "", "31", "2026-11-07 10:00"),
     ["MTB NOT DETECTED", "", "", ""],
     ["1", "", "", ""], "the repeat, two days later"),
    (("COUGH-0010", "M", "", "52", "2026-11-05 10:20"),
     ["MTB DETECTED LOW; RIF Resistance INDETERMINATE", "1+", "", ""],
     ["3", "3", "", ""], "rifampicin result indeterminate: abnormal, not critical"),
]


def _ref(text: str) -> str:
    return text.replace("COUGH-", f"{PREFIX}-")


def main() -> None:
    (OUT / "reports").mkdir(parents=True, exist_ok=True)
    key: list[list[str]] = []
    for file, title, columns, ruled, header, patient, sections in PRINTED:
        header = [(label, _ref(value)) for label, value in header]
        patient = (_ref(patient[0]), *patient[1:])
        rows: list[list[str]] = []
        for heading, results in sections:
            if heading:
                rows.append([heading])
            for test, value, unit, flag, code, stored, note in results:
                rows.append([test, value, unit, flag, ""])
                key.append([f"reports/{file}", test, unit, "accepted", *patient, code, "=", stored, note])
        printed = report_documents.PrintedReport(title=title, header=header, columns=columns, rows=rows,
                                                 footer=["* END OF ANALYSER PRINT-OUT *"] if file.endswith(".txt")
                                                 else FOOTER, ruled=ruled)
        if file.endswith(".pdf"):
            (OUT / "reports" / file).write_bytes(report_documents.render_pdf(printed))
        else:
            (OUT / "reports" / file).write_text(report_documents.render_slip(printed), encoding="utf-8")

    with (OUT / "tb_clinic.csv").open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(["patient_ref", "sex", "dob", "age", "collected_at", *WIDE_COLUMNS])
        for patient, printed, stored, note in WIDE:
            patient = (_ref(patient[0]), *patient[1:])
            writer.writerow([*patient, *printed])
            for column, code, text, rank in zip(WIDE_COLUMNS, CODES, printed, stored, strict=True):
                if text:
                    expected = "accepted" if rank else "needs_review"
                    key.append(["tb_clinic.csv", column, "", expected, *patient, code, "=" if rank else "", rank,
                                f'printed "{text}"; {note}'])

    with (OUT / "answer_key.csv").open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(KEY_HEADER)
        writer.writerows(key)


if __name__ == "__main__":
    main()
