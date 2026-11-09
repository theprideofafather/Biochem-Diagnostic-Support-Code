"""Layouts L3 (PDF) and L4 (analyser slip), read from the five sample templates (D-029, D-070).

Each template is typed out as the LASU contact sent it, with an invented hospital number where
hers says "[REDACTED]", printed to a PDF or a slip, and run through the whole pipeline.
"""

import importlib.util
from datetime import date
from pathlib import Path

import pytest

from app.ingestion.parsers import LayoutError
from app.ingestion.parsers.report_text import Chunk, Line, parse_report_lines
from app.ingestion.pipeline import ingest_pdf_report, ingest_text_slip
from app.ingestion.records import SetAsideKind

SCRIPTS_DIR = Path(__file__).resolve().parents[3] / "scripts"
TODAY = date(2026, 10, 29)

spec = importlib.util.spec_from_file_location("report_documents", SCRIPTS_DIR / "report_documents.py")
documents = importlib.util.module_from_spec(spec)
spec.loader.exec_module(documents)
PrintedReport = documents.PrintedReport


def template_1(**header) -> PrintedReport:
    pairs = {"Patient Name": "DUMMY PATIENT 01", "Lab Accession No": "CHM/26/08419",
             "Hospital No": "LMU-000123", "Sample Collected": "14/10/2026  08:35 AM",
             "Age / DOB": "54 Yrs (DOB: 12/05/1972)", "Report Authorised": "14/10/2026  02:15 PM",
             "Sex": "Male", "Requesting Clinic": "Medical Outpatient Dept (MOPD) / Specimen: Serum"} | header
    return PrintedReport(
        title=["LAGOS METROPOLITAN UNIVERSITY TEACHING HOSPITAL (LMUTH)",
               "DEPARTMENT OF CHEMICAL PATHOLOGY & METABOLIC MEDICINE"],
        header=[(label, value) for label, value in pairs.items() if value is not None],
        columns=["Investigation", "Result", "Unit", "Flag", "Adult Reference Interval"],
        rows=[
            ["ELECTROLYTES, UREA & CREATININE (E/U/Cr)"],
            ["Sodium (Na+)", "133", "mmol/L", "L", "135 – 145"],
            ["Potassium (K+)", "6.4", "mmol/L", "H*", "3.5 – 5.1"],
            ["Chloride (Cl-)", "101", "mmol/L", "", "98 – 107"],
            ["Bicarbonate (HCO3-)", "16", "mmol/L", "L", "22 – 29"],
            ["Urea", "18.6", "mmol/L", "H", "2.5 – 7.8"],
            ["Creatinine", "342", "umol/L", "H", "62 – 106 (Male)"],
            ["eGFR (CKD-EPI)", "17", "mL/min/1.73m²", "L", "> 60"],
            ["Uric Acid", "490", "umol/L", "H", "202 – 416"],
            ["LIVER FUNCTION TEST (LFT)"],
            ["Bilirubin (Total)", "28", "umol/L", "H", "3 – 21"],
            ["Direct Bilirubin", "14", "umol/L", "H", "0 – 5"],
            ["AST (SGOT)", "68", "U/L", "H", "0 – 40"],
            ["ALT (SGPT)", "84", "U/L", "H", "0 – 41"],
            ["ALP (Alkaline Phosphatase)", "142", "U/L", "H", "40 – 129"],
            ["Total Protein", "68", "g/L", "", "64 – 83"],
            ["Albumin", "31", "g/L", "L", "35 – 52"],
            ["Globulin", "37", "g/L", "", "23 – 35"],
        ],
        footer=["Comment: Critical Hyperkalaemia (K+ = 6.4 mmol/L) phoned to MOPD Nursing Station.",
                "Reviewed By: MLS (AMLSCN)          Authorised By: Consultant Chemical Pathologist"],
    )


def template_2() -> PrintedReport:
    return PrintedReport(
        title=["MAINLAND GENERAL HOSPITAL — PATHOLOGY LABORATORY", "CLINICAL BIOCHEMISTRY RESULT SHEET"],
        header=[("SURNAME & OTHER NAMES", "DUMMY PATIENT 02"), ("DATE", "03/04/2026"), ("AGE", "ADULT"),
                ("SEX", "F"), ("HOSP / LAB NO", "GH/2026/1104"), ("WARD / CLINIC", "ANC / GOPD")],
        columns=["TEST PARAMETERS", "PATIENT VALUE", "UNITS", "NORMAL RANGE"],
        rows=[
            ["FASTING LIPID PROFILE"],
            ["Total Cholesterol (TC)", "6.42 (H)", "mmol/L", "< 5.2"],
            ["Triglycerides (TG)", "2.18 (H)", "mmol/L", "< 1.70"],
            ["HDL Cholesterol", "1.05", "mmol/L", "> 1.00"],
            ["LDL Cholesterol", "4.38 (H)", "mmol/L", "< 3.4"],
            ["VLDL Cholesterol", "0.99", "mmol/L", "0.10 - 0.77"],
            ["Coronary Risk Ratio (TC/HDL)", "6.1", "Ratio", "< 5.0"],
            ["BLOOD GLUCOSE & GLYCATED HAEMOGLOBIN"],
            ["Fasting Blood Sugar (FBS)", "7.8 (H)", "mmol/L", "3.9 - 5.8"],
            ["2 Hours Post-Prandial (2HPP)", "12.4 (H)", "mmol/L", "4.0 - 7.8"],
            ["HbA1c (Glycated Haemoglobin)", "8.2 (H)", "%", "4.0 - 6.0 %"],
            ["ELECTROLYTES, UREA & CREATININE"],
            ["NA", "139", "mmol/L", "135 - 145"],
            ["K", "4.2", "mmol/L", "3.5 - 5.0"],
            ["CL", "102", "mmol/L", "95 - 108"],
            ["HCO3", "24", "mmol/L", "20 - 30"],
            ["Urea", "4.1", "mmol/L", "2.5 - 6.5"],
            ["Creatinine", "76", "µmol/L", "53 - 97"],
        ],
        footer=["Lab Scientist Sign: ______________________                 Date Issued: 03/04/2026"],
        ruled=False,
    )


def template_3() -> PrintedReport:
    return PrintedReport(
        title=["LIFECARE MEDICAL DIAGNOSTICS & BIOMEDICAL SERVICES LTD."],
        header=[("Patient Name", "DUMMY PATIENT 03"), ("Sample Date", "19-10-2026"),
                ("Age / Gender", "38 Years / Male"), ("Report Date", "19-10-2026"),
                ("Referred By", "Dr. Example (Private Hospital)"), ("Patient ID", "LC-P-20931")],
        columns=["Test Name", "Result", "Units", "Remark", "Reference Value (Kit Insert)"],
        rows=[
            ["LIVER FUNCTION TEST (LFT)"],
            ["SGPT (ALT)", "48", "IU/L", "High", "Up to 40 IU/L"],
            ["SGOT (AST)", "34", "IU/L", "Normal", "Up to 38 IU/L"],
            ["Alk. Phosphatase (ALP)", "195", "IU/L", "Normal", "60 – 240 IU/L"],
            ["T. Bilirubin", "1.8", "mg/dL", "High", "0.2 – 1.2 mg/dL"],
            ["D. Bilirubin", "0.6", "mg/dL", "High", "0.0 – 0.3 mg/dL"],
            ["Albumin", "4.1", "g/dL", "Normal", "3.5 – 5.2 g/dL"],
            ["Total Protein", "7.3", "g/dL", "Normal", "6.4 – 8.3 g/dL"],
            ["RENAL FUNCTION / E/U/Cr & GLUCOSE"],
            ["Urea", "34.0", "mg/dL", "Normal", "10.0 – 50.0 mg/dL"],
            ["BUN (Blood Urea Nitrogen)", "15.9", "mg/dL", "Normal", "7.0 – 20.0 mg/dL"],
            ["Creatinine", "1.3", "mg/dL", "Normal", "0.7 – 1.4 mg/dL"],
            ["Sodium (Na+)", "140", "mEq/L", "Normal", "135 – 145 mEq/L"],
            ["Potassium (K+)", "4.5", "mEq/L", "Normal", "3.5 – 5.1 mEq/L"],
            ["Chloride (Cl-)", "103", "mEq/L", "Normal", "98 – 107 mEq/L"],
            ["Total CO2", "25", "mEq/L", "Normal", "22 – 29 mEq/L"],
            ["Random Blood Sugar (RBS)", "162", "mg/dL", "Normal", "70 – 180 mg/dL"],
            ["LIPID PROFILE (CONVENTIONAL UNITS)"],
            ["Cholesterol", "200", "mg/dL", "Borderline", "< 200 mg/dL"],
            ["Triglycerides", "155", "mg/dL", "High", "< 150 mg/dL"],
            ["HDL-C", "42", "mg/dL", "Normal", "> 40 mg/dL"],
            ["LDL-C", "127", "mg/dL", "Normal", "< 130 mg/dL"],
        ],
    )


def template_4() -> PrintedReport:
    return PrintedReport(
        title=["APEXCARE REFERENCE LABORATORIES NIGERIA (ISO 15189 ACCREDITED)"],
        header=[("Patient ID / Name", "AP-00412 / DUMMY PATIENT 04"), ("Collected", "22/10/2026 11:10"),
                ("DOB / Age / Sex", "04/11/1985 (40 Yrs) / Female"), ("Reported", "22/10/2026 15:40")],
        columns=["Assay Code / Name", "Result", "Units", "Flag", "Reference Interval"],
        rows=[
            ["Glucose", "6.4", "mmol/L", "", "3.9 – 6.1 (Fasting) / < 11.1 (Random)"],
            ["HbA1c (NGSP)", "6.5", "%", "H", "4.0 – 5.6 % (Diabetes >= 6.5%)"],
            ["HbA1c (IFCC)", "48", "mmol/mol", "H", "20 – 38 mmol/mol (Diabetes >= 48)"],
            ["TBIL (Bilirubin Total)", "1185", "µmol/L", "H*", "< 21 (Sickle Cell Crisis Sample)"],
            ["ALP", "6420", "U/L", "H*", "35 – 104"],
            ["Calcium (Total)", "2.38", "mmol/L", "", "2.15 – 2.55"],
        ],
    )


def template_5(**header) -> PrintedReport:
    pairs = {"SAMPLE ID": "0042", "POS": "A-14", "PAT ID": "LMU-004211", "SEX": "M", "PAT NAME": "DUMMY",
             "AGE": "ADULT", "DATE": "24/10/2026", "TIME": "10:18:04", "TYPE": "SERUM"} | header
    return PrintedReport(
        title=["MINDRAY BS-240 AUTO ANALYSER", "BIOCHEMISTRY DEPT SLIP"],
        header=[(label, value) for label, value in pairs.items() if value is not None],
        columns=["ITEM", "RESULT", "UNIT", "FLAG", "REF.R"],
        rows=[["ALT", "38", "U/L", "", "0-41"], ["AST", "44", "U/L", "H", "0-40"],
              ["ALP", "96", "U/L", "", "40-129"], ["TBIL", "16.4", "umol/L", "", "3-21"],
              ["ALB", "42", "g/L", "", "35-52"], ["UREA", "5.4", "mmol/L", "", "2.5-7.8"],
              ["CREA", "92", "umol/L", "", "62-106"], ["Na+", "138", "mmol/L", "", "135-145"],
              ["K+", "2.3", "mmol/L", "L*", "3.5-5.1"], ["Cl-", "100", "mmol/L", "", "98-107"],
              ["tCO2", "23", "mmol/L", "", "22-29"], ["FBS", "126", "mg/dL", "H", "70-110"]],
        footer=["* END OF ANALYSER PRINT-OUT *"],
    )


def pdf(report: PrintedReport, ref):
    return ingest_pdf_report(documents.render_pdf(report), ref, TODAY)


def slip(report: PrintedReport, ref):
    return ingest_text_slip(documents.render_slip(report), ref, TODAY)


def accepted(result) -> dict[str, str]:
    return {r.biomarker_code: str(r.value) for r in result.accepted}


def test_template_1_teaching_hospital_pdf(ref):
    result = pdf(template_1(), ref)
    assert result.layout == "L3"
    assert accepted(result) == {"NA": "133", "K": "6.4", "CL": "101", "HCO3": "16", "UREA": "18.6", "CREA": "342",
                                "EGFR": "17", "TBIL": "28", "AST": "68", "ALT": "84", "ALP": "142", "ALB": "31"}
    first = result.accepted[0]
    assert (first.patient_ref, first.sex, str(first.date_of_birth), first.age_at_collection_years,
            str(first.collected_at)) == ("LMU-000123", "M", "1972-05-12", 54, "2026-10-14 08:35:00")
    assert sorted(r.raw.test_name for r in result.out_of_scope) == [
        "Direct Bilirubin", "Globulin", "Total Protein", "Uric Acid"]
    assert result.quarantined == []
    # The printed range and the source line come through for the reviewer.
    assert first.raw.printed_range == "135 – 145" and first.raw.source_row > 0


def test_template_2_manual_form_with_inline_flags_and_adult_age(ref):
    result = pdf(template_2(), ref)
    values = accepted(result)
    assert values["CHOL"] == "6.42" and values["LDL"] == "4.38" and values["GLU_F"] == "7.8"
    assert values["NA"] == "139"  # "NA" in the test column is sodium, not "not available"
    assert values["HBA1C"] == "66"  # 8.2% printed with an inline "(H)"
    assert {r.age_at_collection_years for r in result.accepted} == {None}  # "ADULT" (D-030)
    assert {r.patient_ref for r in result.accepted} == {"GH/2026/1104"}
    assert str(result.accepted[0].collected_at) == "2026-04-03 00:00:00"  # 3 April: day first
    assert len(result.out_of_scope) == 3  # VLDL, the risk ratio, 2-hour post-prandial glucose
    assert result.quarantined == []


def test_template_3_conventional_units(ref):
    result = pdf(template_3(), ref)
    values = accepted(result)
    assert values["CHOL"] == "5.2"  # 200 mg/dL lands on the 5.2 cut-off (D-029)
    assert values["GLU_R"] == "9.0" and values["HCO3"] == "25"
    assert {r.sex for r in result.accepted} == {"M"} and result.accepted[0].age_at_collection_years == 38
    # Urea 34 mg/dL and BUN 15.9 mg/dL are one result printed twice (D-039).
    assert values["UREA"] == "5.7" and len(result.duplicates) == 1
    assert result.quarantined == []


def test_template_4_dual_hba1c_and_extreme_values(ref):
    result = pdf(template_4(), ref)
    values = accepted(result)
    assert values["HBA1C"] == "48" and len(result.duplicates) == 1  # 6.5% and 48 mmol/mol agree
    assert values["GLU_R"] == "6.4"  # "Glucose" alone is random glucose (D-014)
    assert values["TBIL"] == "1185" and values["ALP"] == "6420"  # inside the widened limits (D-029)
    assert {r.patient_ref for r in result.accepted} == {"AP-00412"}
    assert result.accepted[0].age_at_collection_years == 40


def test_template_5_analyser_slip(ref):
    result = slip(template_5(), ref)
    assert result.layout == "L4"
    assert len(result.accepted) == 12 and result.set_aside == []
    assert accepted(result)["GLU_F"] == "7.0" and accepted(result)["K"] == "2.3"
    assert str(result.accepted[0].collected_at) == "2026-10-24 10:18:04"


def test_same_report_reads_alike_as_pdf_and_as_slip(ref):
    report = template_1()
    as_pdf, as_slip = pdf(report, ref), slip(report, ref)
    assert accepted(as_pdf) == accepted(as_slip)
    assert as_slip.accepted[0].collected_at == as_pdf.accepted[0].collected_at


@pytest.mark.parametrize("header, reason", [
    ({"Hospital No": None}, "no hospital number"),
    ({"Hospital No": "[REDACTED]"}, "not a usable reference"),
    ({"Hospital No": "LMU 000123"}, "not a usable reference"),
    ({"Sample Collected": "31/02/2026 08:35 AM"}, "not a real date"),
    ({"Sample Collected": "14/10/2026 13:35 PM"}, "not a real time"),
    ({"Sample Collected": None, "Report Authorised": None}, "no collection date"),
    ({"Age / DOB": None, "DOB / Age / Sex": "12/05/1972 (54 Yrs) / F"}, "more than one sex"),
    ({"Age / DOB": "54 Yrs (DOB: 12/05/1972)", "Age": "45"}, "more than one age"),
])
def test_header_problems_send_the_whole_report_to_review(ref, header, reason):
    result = pdf(template_1(**header), ref)
    assert result.accepted == []
    reviewed = [r for r in result.set_aside if r.kind is SetAsideKind.NEEDS_REVIEW]
    assert reviewed and all(reason in r.reason for r in reviewed)


def test_a_slip_with_only_a_sample_id_is_not_filed_under_a_patient(ref):
    # A sample ID changes with every sample; using it would split one patient's history.
    result = slip(template_5(**{"PAT ID": None}), ref)
    assert result.accepted == [] and "no hospital number" in result.quarantined[0].reason


def test_day_first_dates_are_never_read_month_first(ref):
    result = slip(template_5(DATE="03/04/2026", TIME=None), ref)
    assert str(result.accepted[0].collected_at) == "2026-04-03 00:00:00"


def test_not_done_results_are_skipped_and_odd_values_reviewed(ref):
    report = template_5()
    report.rows = [["ALT", "NA", "U/L", "", "0-41"], ["AST", "1,185", "U/L", "", "0-40"], ["ALP", "96", "U/L", "", ""]]
    result = slip(report, ref)
    assert accepted(result) == {"ALP": "96"}
    assert [r.raw.test_name for r in result.quarantined] == ["AST"]


def line(number, *cells):
    return Line(number, tuple(Chunk(text, x) for x, text in cells))


def test_text_left_of_its_heading_goes_to_the_column_before():
    lines = [line(1, (0, "Hospital No: H-1"), (40, "Sex: F")), line(2, (0, "Age: 40"), (40, "Date: 01/10/2026")),
             line(3, (0, "Test"), (20, "Result"), (30, "Unit")),
             line(4, (0, "ALT"), (20, "40"), (30, "U/L")),
             line(5, (0, "AST"), (19, "41"), (30, "U/L")),  # within the slack
             line(6, (0, "ALB"), (17, "42"), (30, "g/L"))]  # too far left: joins the test name
    rows = parse_report_lines(lines, slack=1)
    assert [(r.test_name, r.value) for r in rows] == [("ALT", "40"), ("AST", "41"), ("ALB 42", "")]


def test_a_cumulative_report_with_two_result_columns_is_refused():
    lines = [line(1, (0, "Test"), (20, "Result"), (30, "Result"), (40, "Unit"))]
    with pytest.raises(LayoutError, match="more than one result column"):
        parse_report_lines(lines)


def test_a_file_without_a_results_table_is_refused(ref):
    with pytest.raises(LayoutError, match="No results table"):
        ingest_text_slip("Hospital No: H-1\nSodium 140 mmol/L\n", ref, TODAY)


def test_a_pdf_without_text_is_refused_as_a_possible_scan(ref):
    with pytest.raises(LayoutError, match="scan"):
        ingest_pdf_report(_blank_pdf(), ref, TODAY)


def test_a_damaged_pdf_is_refused(ref):
    with pytest.raises(LayoutError, match="Not a readable PDF"):
        ingest_pdf_report(b"%PDF-1.4\nnot really a pdf", ref, TODAY)


def _blank_pdf() -> bytes:
    import io

    from reportlab.pdfgen import canvas

    buffer = io.BytesIO()
    page = canvas.Canvas(buffer)
    page.rect(100, 100, 200, 200)  # a drawing, as a scanned page is an image: no text at all
    page.save()
    return buffer.getvalue()


@pytest.mark.parametrize("heading, kind", [
    ("Result Value", "value"), ("RESULT VALUE", "value"), ("Test Parameter", "test"), ("Test Description", "test"),
    ("Unit(s)", "unit"), ("Reference Value (Kit Insert)", "range"), ("Remark", "flag"),
    ("Lab Result", None),  # the known word must come first; such a file is refused, never misread
])
def test_headings_match_when_they_start_with_a_known_word(heading, kind):
    # Gemini review 29, R29-01: "Result Value" and "Test Parameter" were said to be missed; they aren't.
    from app.ingestion.parsers.report_text import _column_kind

    assert _column_kind(heading) == kind


# --- Labels added after the held-out run (D-094) --------------------------------------------------
# An invented report, not a copy of a held-out template, using the three labels those templates
# showed the parsers did not know.

def _biomarker_table_report(**header) -> PrintedReport:
    pairs = {"Patient Name": "DUMMY PATIENT 09", "Hospital No": "TST-009912", "Date of Test": "07/09/2026",
             "Sex": "Female", "Age": "47 Years"} | header
    return PrintedReport(
        title=["INVENTED DIAGNOSTIC LABORATORY"],
        header=[(label, value) for label, value in pairs.items() if value is not None],
        columns=["Biomarker", "Value", "Units", "Reference Range"],
        rows=[["Sodium", "141", "mmol/L", "135 - 145"],
              ["Gamma-GT (GGT)", "35", "U/L", "7 - 32"],
              ["Creatinine", "71", "µmol/L", "44 - 80"]],
    )


def test_a_biomarker_value_units_table_with_a_date_of_test_is_read(ref):
    result = pdf(_biomarker_table_report(), ref)

    assert accepted(result) == {"NA": "141", "CREA": "71"}
    assert str(result.accepted[0].collected_at) == "2026-09-07 00:00:00"
    assert [r.raw.test_name for r in result.out_of_scope] == ["Gamma-GT (GGT)"]  # out of scope, not to review
    assert result.quarantined == []


def test_a_collection_date_label_wins_over_date_of_test(ref):
    # "Date of test" may be the day of analysis, so it is used only when no collection date is given.
    result = pdf(_biomarker_table_report(**{"Sample Collected": "05/09/2026"}), ref)

    assert {str(r.collected_at) for r in result.accepted} == {"2026-09-05 00:00:00"}



# --- Notes inside the table, method columns, end of report, more names (D-130) ----------------------
# Invented reports shaped like layouts seen on published sample reports from other laboratories.

def _kidney_panel_with_method_notes() -> PrintedReport:
    return PrintedReport(
        title=["INVENTED REFERENCE LABORATORY", "KIDNEY FUNCTION TEST (KFT)"],
        header=[("Hospital No", "TST-001300"), ("Sample Collected", "27/02/2026 04:15 PM"),
                ("Age / Sex", "22 YRS / M")],
        columns=["TEST", "VALUE", "UNIT", "REFERENCE"],
        rows=[["SERUM CREATININE", "0.69", "mg/dl", "0.72 - 1.18"],
              ["EGFR", "134.19", "ml/min/1.73m^2", "> 90"],
              ["Method: Calculated"],
              ["SERUM POTASSIUM", "4.2", "mmol/L", "3.5 - 5.1"],
              ["SERUM SODIUM", "139", "mmol/L", "136 - 146"]],
    )


@pytest.mark.parametrize("render", [pdf, slip])
def test_a_note_inside_the_table_does_not_end_it(ref, render):
    # Before D-130 "Method: Calculated" ended the table, and sodium and potassium were lost silently.
    result = render(_kidney_panel_with_method_notes(), ref)

    assert accepted(result) == {"CREA": "61", "EGFR": "134.19", "K": "4.2", "NA": "139"}
    assert result.set_aside == []


def test_results_printed_after_a_colon_with_a_test_method_column(ref):
    report = PrintedReport(
        title=["INVENTED HOSPITAL LABORATORY", "INVESTIGATION REPORT"],
        header=[("Hospital No", "TST-001301"), ("Sample Collected", "17/08/2026 12:10 PM"), ("Age", "44"),
                ("Sex", "Male")],
        columns=["TEST(S)", "RESULT(S)", "UNITS", "REFERENCE RANGE", "TEST METHOD"],
        rows=[["Serum Creatinine"],
              ["Sample Type", ": SERUM"],
              ["Serum Creatinine", ": 0.95", "mg/dl", "0.6-1.4", "Alkaline Picrate"],
              ["Blood Urea"],
              ["Sample Type", ": SERUM"],
              ["Blood Urea", ": 19.51", "mg/dl", "10 - 50", "Urease UV"]],
    )
    result = pdf(report, ref)

    assert accepted(result) == {"CREA": "84", "UREA": "3.2"}
    assert result.set_aside == []


@pytest.mark.parametrize("end", ["*** End Of Report ***", "--- End of Lab Report ---"])
def test_nothing_after_the_end_of_report_line_is_read(ref, end):
    report = _kidney_panel_with_method_notes()
    report.rows += [[end], ["Dr. A. Example", "Dr. B. Example"]]
    result = pdf(report, ref)

    assert set(accepted(result)) == {"CREA", "EGFR", "K", "NA"}
    assert result.set_aside == []  # the signature line is not sent to review as a result


@pytest.mark.parametrize("name, value, unit, code, stored", [
    ("SGPT (ALT), Serum", "12", "U/L", "ALT", "12"),
    ("Alanine Aminotransferase (ALT / SGPT)", "32", "U/L", "ALT", "32"),
    ("Alanine aminotransferase (ALT)", "18", "U/L", "ALT", "18"),
    ("SGOT (AST), Serum", "15", "U/L", "AST", "15"),
    ("Aspartate aminotransferase (AST)", "21", "U/L", "AST", "21"),
    ("Aspartate Aminotransferase (AST / SGOT)", "29", "U/L", "AST", "29"),
    ("Alkaline Phosphatase (ALP)", "94", "U/L", "ALP", "94"),
    ("Alkaline Phosphatase, Serum", "140", "U/L", "ALP", "140"),
    ("Albumin, Serum", "3.0", "gm/dL", "ALB", "30"),
    ("Cholesterol Serum", "187.0", "mg/dL", "CHOL", "4.8"),
    ("LDL Cholesterol, Serum", "100.0", "mg/dL", "LDL", "2.6"),
    ("HDL Cholesterol, Serum", "28.3", "mg/dL", "HDL", "0.73"),
    ("Triglycerides, Serum", "337.0", "mg/dL", "TG", "3.80"),
    ("Glucose Fasting", "96", "mg/dL", "GLU_F", "5.3"),
])
def test_test_names_added_from_sample_reports(ref, name, value, unit, code, stored):
    report = _biomarker_table_report()
    report.rows = [[name, value, unit, ""]]

    assert accepted(pdf(report, ref)) == {code: stored}


# --- Review 56 ---------------------------------------------------------------------------------------

def test_after_a_footer_label_signatures_are_not_read_but_results_are(ref):
    # R56-01: with no "End of report" line, a signature below "Comment:" was sent to review.
    report = _kidney_panel_with_method_notes()
    report.rows += [["Comment: Normal study"], ["SERUM CHLORIDE", "100", "mmol/L", "98 - 107"],
                    ["Dr. A. Example", "Dr. B. Example"], ["Reviewed By: MLS"], ["Dr. C. Example", "Pathologist"],
                    ["AU 5800 analyser", "", "Example Specialist", ""]]  # footer text in the unit column
    result = pdf(report, ref)

    assert set(accepted(result)) == {"CREA", "EGFR", "K", "NA", "CL"}  # the result after the comment is read
    assert result.set_aside == []


def test_a_result_printed_after_a_colon_without_a_unit_goes_to_review(ref):
    # Review 56, question 2: "Serum Chloride   : 101" with no unit looked like a note and was lost.
    report = _kidney_panel_with_method_notes()
    report.rows.insert(1, ["Serum Chloride", ": 101", "", ""])
    result = pdf(report, ref)

    assert [(r.raw.test_name, r.raw.value) for r in result.quarantined] == [("Serum Chloride", "101")]


# --- Review 57 ---------------------------------------------------------------------------------------

@pytest.mark.parametrize("rows", [
    [["Comment: Normal study"], ["Serum Chloride", "haemolysed", "mmol/L", "98 - 107"]],  # after a footer label
    [["Serum Chloride", ": haemolysed", "mmol/L", "98 - 107"]],  # printed after a colon
])
def test_a_result_with_a_word_for_its_value_goes_to_review(ref, rows):
    # R57-01: only a number counted as a result, so these were skipped without a reason.
    report = _kidney_panel_with_method_notes()
    report.rows += rows
    result = pdf(report, ref)

    assert [(r.raw.test_name, r.raw.value) for r in result.quarantined] == [("Serum Chloride", "haemolysed")]
