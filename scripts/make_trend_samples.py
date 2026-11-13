"""Writes docs/sample-reports/trends/visit_N.csv: invented patients whose results drift steadily, so
the trend check can be seen in the app (D-110). Fixed values, no randomness.

    backend/.venv/Scripts/python scripts/make_trend_samples.py docs/sample-reports/trends [PREFIX]

PREFIX (default TRND) starts every patient reference, so a second copy for another database, such
as the defence set, has patients and files of its own.
"""
import sys
from pathlib import Path

OUT = Path(sys.argv[1])
PREFIX = sys.argv[2] if len(sys.argv) > 2 else "TRND"
DATES = ["2026-05-12 09:00", "2026-06-16 09:30", "2026-07-21 10:00", "2026-08-25 09:15", "2026-09-29 09:45"]
PATIENTS = [
    ("TRND-0001", "F", "1958-03-04", [  # kidney function slowly falling
        ("Creatinine", "umol/L", [88, 98, 110, 121, 134]),
        ("eGFR", "mL/min/1.73m2", [62, 55, 48, 43, 38]),
        ("Urea", "mmol/L", ["5.8", "6.8", "7.9", "8.9", "10.0"]),
        ("Na", "mmol/L", [139, 140, 139, 140, 139]),
        ("K", "mmol/L", ["4.4", "4.5", "4.4", "4.6", "4.5"]),
    ]),
    ("TRND-0002", "M", "1966-11-20", [  # glucose control and LDL worsening
        ("HbA1c", "mmol/mol", [41, 44, 47, 50, 53]),
        ("FBS", "mmol/L", ["5.5", "6.1", "6.7", "7.3", "7.9"]),
        ("LDL", "mmol/L", ["2.8", "3.1", "3.4", "3.7", "4.0"]),
        ("CHOL", "mmol/L", ["4.6", "4.7", "4.6", "4.7", "4.6"]),
    ]),
    ("TRND-0003", "F", "1972-06-30", [  # liver: ALT creeping up, albumin creeping down
        ("ALT", "U/L", [28, 36, 45, 53, 62]),
        ("Albumin", "g/L", [42, 40, 38, 36, 34]),
        ("HCO3", "mmol/L", [25, 24, 25, 24, 25]),
    ]),
    ("TRND-0004", "M", "1975-01-15", [  # control: values wobble, no trend
        ("Creatinine", "umol/L", [90, 94, 89, 93, 91]),
        ("ALT", "U/L", [25, 30, 24, 28, 26]),
        ("HbA1c", "mmol/mol", [38, 39, 38, 39, 38]),
    ]),
]
for visit, when in enumerate(DATES):
    rows = ["patient_ref,sex,dob,age,collected_at,test,value,unit,ref_range"]
    for ref, sex, dob, tests in PATIENTS:
        for name, unit, values in tests:
            rows.append(f"{ref.replace('TRND', PREFIX, 1)},{sex},{dob},,{when},{name},{values[visit]},{unit},")
    (OUT / f"visit_{visit + 1}_{when[:10]}.csv").write_text("\n".join(rows) + "\n", encoding="utf-8")
