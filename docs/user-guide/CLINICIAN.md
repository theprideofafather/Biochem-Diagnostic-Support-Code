# Guide for clinicians (doctors)

As a clinician you review patients' results: the flags the system raised, the comments it added,
and how each test has changed over time. You acknowledge a flag or comment once you have seen it
and acted on it. You cannot upload reports or change any settings.

Read [the overview](README.md) first for signing in, the colours and the limitations.

Your screens, in the navigation rail under **Results**:

| Screen | Use it to |
|---|---|
| **Flag queue** | See every open flag across all patients, critical first, and acknowledge them |
| **Patients** | Find a patient and open their page |

---

## 1. Work through the flag queue

The flag queue opens when you sign in. It lists every open flag, grouped as **Critical** (red count
badge), **Abnormal** and **For information**, critical first and newest first within each group.

**Step by step:**

1. Start with the **Critical** group. Each row shows:
   - the status tag (for example **▲▲ Critical high**);
   - the test, the value and its unit, in large type;
   - the strip: where the value lies against the reference range and critical limits;
   - the reason in words (for example "Potassium 6.9 mmol/L is at or above the critical high
     limit of 6.5 mmol/L (reference for adults)");
   - the patient's reference and the date the sample was collected.
2. Press **Source** under the reason to see where the limit came from (the kit insert, guideline
   or scientist who supplied it).
3. Press the **patient reference** (for example PT-9001) to open that patient's page. From there,
   each flag has an **Open report** link to the whole report the result came from.
4. When you have dealt with the flag, press **Acknowledge** (see section 5).

**Narrowing the list:** use the three filters at the top right.

| Filter | Options |
|---|---|
| **Status** | Open (default), Acknowledged, All |
| **Severity** | All severities, Critical, Abnormal, For information |
| **Type** | All types, Out of range, Change since last result, Trend |

The line under the heading says how many flags match (for example "118 open flags, critical first").

## 2. Find a patient

1. Choose **Patients** in the rail. Without a search, patients are listed with the most recent
   report first, with sex, age, last report date, number of reports and open flags.
2. To find one patient, type their reference in **Patient reference** (for example PT-0042) and
   press **Search**. Typing alone does not search: every search is recorded in the audit log,
   so it happens only when you ask.
3. Press the patient's reference to open their page.

If nothing matches, the screen says so: check the reference and search again.

## 3. Read a patient's page

The page has six parts, top to bottom.

**The heading:** the patient's reference, sex, age and the date of the last report. **All patients**
takes you back to the list.

**Latest results** (left): the most recent value of every test, grouped by panel (Liver, Renal,
Electrolytes, Lipids, Glycaemic, Respiratory and infection), each with its status tag.

- Use **Panel** to show one panel only.
- **Choose a test** to see it over time in the chart. The chosen test is highlighted.

**The chart** (right): the chosen test over time. When the page opens it shows the patient's most
serious latest result, so a critical value is in front of you straight away.

- The green band is the reference range; dashed red lines are critical limits.
- ▲ marks a high value and ▼ a low one; doubled (▲▲, ▼▼) when critical; a hollow marker means the
  lab gave only a bound, such as "<2.5".
- Use **Period** to show All results, the Last 6 months, the Last year or the Last 2 years.
- Press **Show the values as a table** to read every value with its date and status.

**Open flags:** the patient's 20 most serious open flags, newest first. If there are more, press
**Show all N open flags** to see every one.

**Open comments:** the interpretive comments not yet acknowledged, each marked "Decision support.
Not a diagnosis." with its source. Comments on the respiratory tests (CRP, procalcitonin, pleural
fluid ADA) and the tuberculosis tests (GeneXpert MTB/RIF, sputum AFB smear) also say "Checked
against published guidance": their rules follow the guidance they cite and have not been through
the expert review the other rules had.

**Tuberculosis tests:** GeneXpert MTB/RIF and the sputum AFB smear report a finding, not a number,
so they show the finding itself ("MTB detected, rifampicin resistance not detected", "2+") with
the status **Abnormal** or **Critical** instead of High. Rifampicin resistance detected is
critical. Choosing one of these tests lists its results instead of drawing a chart, and they get
no change or trend flags. A GeneXpert result without its rifampicin part, an invalid run, or a
smear without a grade is not shown here: it waits in the lab's review queue.

**AI assistant:** press **Ask the AI assistant**, then **Suggest possible conditions**. The assistant
suggests the conditions this patient's results are consistent with, the results for and against
each, and the tests that would help to tell them apart. It can take up to a minute. Then type a
**follow-up question** and press **Ask**. Every answer is marked "AI suggestion. Not a diagnosis.";
open **What was sent about the patient** to see exactly what the assistant was given: the results,
flags and comments, without the patient's reference, date of birth or any calendar date.
Conversations are kept, so you and your colleagues can read earlier ones; only the person who
started a conversation can continue it, and anyone can start a new one.

**Report history:** every report for this patient, newest first, with how many results and open
flags each has. Press a report's date to open it.

## 4. Read a single report

A report page shows every result in that report:

| Column | What it shows |
|---|---|
| **Test** | The test name |
| **Result** | The value and unit as the system stored it (and how it was converted, if the lab printed another unit) |
| **Status** | The status tag |
| **Range used** | The range the system compared the result with |
| **Lab printed** | The range printed on the report, for comparison only |

Below the table are the report's flags and comments, which you can acknowledge from here too.

## 5. Acknowledge a flag or comment

Acknowledging records that you have seen the flag or comment and taken any action needed. It moves
out of the open lists and is marked as reviewed by you, with the time. Everyone who signs in then
sees it as "Acknowledged by <your name> on <date and time>", with your note below, under the
**Acknowledged** or **All** status and on the patient and report pages.

1. Press **Acknowledge** on the flag or comment.
2. A dialog shows what you are acknowledging. Add a **Note** if useful (optional), for example who
   you told and when: "Phoned to ward 3 at 10:15, Dr A informed."
3. Press **Acknowledge** to confirm, or **Cancel** to go back.

Good to know:

- An acknowledged flag is never changed afterwards, even if a later report arrives: it stays as
  you saw it.
- If a colleague acknowledged the same flag a moment before you, the screen tells you and refreshes.
- To see what has been acknowledged, set the flag queue's **Status** filter to **Acknowledged**.

## 6. What the flags mean

| Type | Raised when | Example reason |
|---|---|---|
| **Out of range** | The result is outside its reference range or beyond a critical limit | "HbA1c 44 mmol/mol is above the upper reference limit of 41 mmol/mol" |
| **Change since last result** (Δ) | The result moved more than the test's threshold since the patient's previous result, within a set number of days | "HDL cholesterol fell from 1.22 to 0.88 mmol/L (−0.34 mmol/L, 28%) in 142 days" |
| **Trend** (↗ ↘) | At least 3 results over at least 14 days drift steadily in one direction | A creatinine rising month after month |

Change and trend flags are for information unless the new value is also out of range.

## Limitations for clinicians

- The system **supports** your review; it does not replace it. Read the reason and the source.
- Results come only from reports uploaded by the lab. A result the lab could not file with
  certainty is waiting in the lab's review queue and is **not yet on the patient's page**.
- Results for children are not interpreted, and there are no pregnancy-specific ranges.
- The comments cover 25 patterns; the absence of a comment does not mean the results are normal.
- The AI assistant can be wrong, and it knows only the results in the system: not the history, the
  examination or the imaging. Weigh its suggestions like a colleague's opinion. It never suggests
  treatment. It needs an internet connection, and Google's free service is sometimes busy; the
  message then says so, and trying again a few minutes later usually works.
- See also the general limitations in [the overview](README.md).
