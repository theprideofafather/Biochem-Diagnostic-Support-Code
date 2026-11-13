# Guide for lab scientists

As a lab scientist you bring results into the system: you upload report files, check what became of
every record, and deal with the records the system could not file with certainty. You also have
everything a clinician has: the flag queue, patient pages and acknowledging.

Read [the overview](README.md) first for signing in, the colours and the limitations. For the flag queue,
patient pages, reports and acknowledging, follow [the clinicians' guide](CLINICIAN.md): they work the same for you.

Your screens, in the navigation rail:

| Group | Screen | Use it to |
|---|---|---|
| Results | **Flag queue**, **Patients** | Review results and flags, as a clinician does |
| Incoming reports | **Upload** | Send a report file and see what became of each record |
| Incoming reports | **Review queue** | Deal with records that need a person |

---

## 1. Upload a report

**Files the system reads:**

| Layout | File | What it looks like |
|---|---|---|
| L1 | CSV (`.csv`) | One row per result: patient, date, test, value, unit |
| L2 | CSV (`.csv`) | One row per report, one column per test, headed like `Sodium [mmol/L]` |
| L3 | PDF (`.pdf`) | A typed lab report: a header block of "Label: value" lines, then a results table |
| L4 | Text (`.txt`) | An analyser slip saved as plain text |

Files can be up to **5 MB**, one at a time. **Scanned PDFs cannot be read**: a PDF must contain
text, not a picture of a page.

**Step by step:**

1. Choose **Upload** in the rail.
2. Press the file button (**Choose File** in Edge and Chrome, **Browse…** in Firefox) and pick the
   file, or drag one file onto the dashed area.
3. Press **Upload file**. The button reads "Parsing…" while the file is read. The layout is
   detected from the file itself; you don't choose it.
4. The result appears below the form (see section 2).

If the whole file is refused (for example a PDF with no results table, or an unreadable file), a
red message gives the reason and says **Nothing was saved**. Correct the file and try again.

**What a report needs, so that its results can be filed:**

- a **hospital or patient number** (for example "Hospital No:", "Patient ID:", "MRN:");
- a **collection date**, day first (DD/MM/YYYY), labelled for example "Sample Collected:",
  "Collection Date:" or "Date:";
- the patient's **sex**, and an **age** or date of birth ("Adult" is accepted);
- a results table whose headings include a **test**, a **result** and a **unit** column.

A report missing any of these is not guessed at: its records go to the review queue with the reason.

## 2. Read what became of an upload

After uploading, the page shows the file's name, when it was uploaded, the layout it was read as,
and its status:

| Upload status | Meaning |
|---|---|
| **✔ Parsed** | Every record was read and dealt with |
| **⚠ Partly parsed** | Some records were filed; others need review |
| **✖ Failed** | The file could not be read; nothing was saved |

The records are counted in four groups:

| Group | What happened |
|---|---|
| **Accepted** | Stored on the patient's record and checked against the ranges; flags and comments raised |
| **Need review** | Not stored. Waiting in the review queue for a person, with the reason |
| **Out of scope** | A test the project does not cover (for example GGT, uric acid, total protein), or a result for a child (children's ranges are not configured); recognised and set aside with the reason, not stored |
| **Duplicate copies** | The same test twice in one report, with values that agree once converted (for example HbA1c in % and in mmol/mol); kept once. If the copies disagree, all of them go to review |

Under the counts:

- **Go to the review queue** appears when records need review;
- **Show out-of-scope records** and **Show duplicate copies** list those records exactly as they
  were read from the file, with the row or line and the reason.

**Recent uploads**, further down, lists earlier uploads with their status. Choose one to show its
result again.

## 3. Work through the review queue

The review queue holds records the system would not file without a person: an unknown test name, a
missing or unaccepted unit, a date or age it could not read, a hospital number missing, and so on.
They are **not stored** as results until they come back in a corrected file.

**Order:** records marked **!! Possible critical** come first. The system checked each one every way
it could be read (every accepted unit, urea as BUN, both sexes if the sex was unclear) and found a
reading beyond a critical limit. The line **Could be critical:** says which reading. Deal with these
first: telephone the result as your laboratory's procedure requires. After those, records are in
arrival order, oldest first.

**Step by step, for each record:**

1. Read the file name, the record **exactly as read** (with its row or line), and the **Reason**.
2. Correct the problem **in the source file** (or ask whoever produced it to). The system never
   edits a record for you, so that every stored value can be traced to a file.
3. Upload the corrected file (section 1), or a file holding only the corrected rows. A corrected
   result joins its report; results already stored from the first upload are recognised and closed
   as **already stored**, so they are not stored twice.
4. Back in the review queue, press **Reject** on the old record, then **Reject record** in the
   dialog. It leaves the queue, marked as rejected by you.

**Many records with the same reason.** When other records in the queue have exactly the same
reason (for example, every row of a report that was already stored), the dialog offers **Also
reject the other records waiting with the same reason**. Tick it and the button becomes **Reject N
records**: all of them leave the queue in one step, each recorded as rejected by you. The dialog
shows the reason they share and, in red, how many of them could be critical. Read those first: a
possible critical is not made safe by rejecting it. If new records with the same reason arrived
after you opened the queue, nothing is rejected and the count is updated, so you can check and try
again. The box is unticked each time, so a single **Reject** still rejects one record only.

**Common reasons and what to do:**

| Reason (shortened) | What to do |
|---|---|
| Unknown test name "…" | Correct the name, or, if it is a real name your lab uses, ask an admin to add it as an **alias**; then upload again |
| Missing unit / unit not accepted for this test | Add or correct the unit in the file |
| Possibly BUN mislabelled as urea | Check whether the lab measured urea or urea nitrogen (BUN) and label it correctly |
| The report gives no collection date | Add a labelled collection date, day first |
| A value outside what is physically possible | Check for a typing error (for example 140 typed as 1400) |

## 4. Review results as a clinician does

Your **Flag queue** and **Patients** screens work exactly as described in [the clinicians' guide](CLINICIAN.md),
including acknowledging flags and comments.

## Limitations for lab scientists

- **Report layouts:** the system recognises the labels and table headings it has been taught. A
  form with unfamiliar labels sends its records to review, or is refused with a reason; it never
  guesses. A recurring unknown test name can be taught as an alias by an admin.
- A report with several result columns (for example a cumulative report) is not supported.
- Records in the review queue cannot be edited in the application: correct the file and upload it again.
- The lab's own printed flags (H, L, *) are ignored, and the printed reference range is shown but
  not used: results are compared with the ranges stored in the system.
- Dates are read day first only. A date such as 03/04/2026 is 3 April.
- See also the general limitations in [the overview](README.md).
