# Guide for administrators

As an administrator you keep the system set up: you manage user accounts, and the reference data the
analysis uses (reference ranges, change and trend thresholds, and the other names a test is printed
under). You can read the audit log of everything that has happened.

**You see no patient data.** Admin accounts have no access to the flag queue, patients, reports,
uploads or the review queue. This keeps patient information to the people who need it.

Read [the overview](README.md) first for signing in and the limitations.

Your screens, in the navigation rail under **Administration**:

| Screen | Use it to |
|---|---|
| **Users** | Add accounts, change names, roles and passwords, deactivate accounts |
| **Reference ranges** | Add, replace or retire reference ranges and critical limits |
| **Thresholds** | Set when a change between results, or a trend, is flagged |
| **Aliases** | Teach the system another name a test is printed under |
| **Comment rules** | Read the rules behind the interpretive comments |
| **Audit log** | See who did what, and when |

**One rule runs through every screen: nothing is overwritten.** A change adds a new version and retires
the old one, and every result and flag keeps the version it was checked with. So a stored result
never changes its status because a range was edited later, and the audit log records every change.

---

## 1. Manage user accounts

**Roles:**

| Role | Can |
|---|---|
| Clinician | Review patients, flags and comments; acknowledge them |
| Lab scientist | Everything a clinician can, plus upload reports and work the review queue |
| Admin | The screens in this guide; no patient data |

**Add a user:**

1. Choose **Users**, then open **Add a user**.
2. Fill in **Full name**, **Email**, **Role** and a **Password** of at least 12 characters.
3. Press **Add user**. Give the person their email and password by a safe route (in person, not
   in a shared chat).

**Change a user:**

1. Press **Edit** beside the user.
2. Change the **Full name**, the **Role**, or set a **New password** (at least 12 characters).
   A mistyped **Email** can be corrected too, but only while the account has never been used.
3. To stop someone signing in, untick **Active: can sign in**.
4. Press **Save changes**. If the person is signed in, they are signed out and asked to sign in again.

Good to know:

- Users are never deleted: deactivate an account instead, so the audit log still names who did what.
- An email can be corrected only on an account that has never signed in or done anything. Once it
  has been used, the email stays with its history: deactivate the account and add a new user with
  the right email. The audit log records a correction with the old and the new email.
- The last active admin cannot be demoted or deactivated ("make another user an admin first"), so
  nobody is ever locked out of administration.

## 2. Reference ranges and critical limits

Every adult result is compared with the active range for its test, sex and age.

- **Limits are inclusive:** a result exactly on a limit is inside it (potassium 5.1 with an upper
  limit of 5.1 is Normal).
- **A cut-off** is the exception: the limit itself is already high (LDL "< 3.4" makes 3.4 High).
- **Critical limits:** at or above the critical high, or at or below the critical low, is critical.
- **The tuberculosis tests** (GeneXpert MTB/RIF, sputum AFB smear) report a finding, not a number.
  Their limits are positions in the list of answers, in order: for GeneXpert 1 MTB not detected,
  2 detected with rifampicin resistance not detected, 3 indeterminate, 4 detected; for the smear
  1 negative, 2 scanty, 3 1+, 4 2+, 5 3+. So GeneXpert "< 2", critical "≥ 4" means MTB detected is
  abnormal and rifampicin resistance critical. Other screens show only the finding, never these
  numbers. The lists themselves are in the project's seed files (D-145).

**See the ranges:** the table lists Test, Sex, Ages, Reference, Critical, Source and Status. Use
**Test** to show one test, and tick **Show retired too** to see old versions.

**Add or replace a range, step by step:**

1. Open **Add or replace a range**.
2. Choose the **Test**, the **Sex** (or any) and the ages (**From age**, **To age**).
3. Enter the **Low limit** and **High limit** (leave one empty if there is none). Tick **The high
   limit is a cut-off** for lipid-style cut-offs.
4. Enter **Critical low** and **Critical high** if the test has them (empty if none).
5. Optional: if a guideline writes the limits in another unit (such as mg/dL for lipids), enter the
   **Conventional unit** and the limits in that unit. Results printed in that unit are then compared
   as printed. Each must convert to within 2% of its main limit.
6. Fill in **Source**: required. Name the kit insert, guideline or SOP, and who supplied it.
7. To change an existing range, tick it under **Replaces**: it is retired in the same change.
   **Add another range to this change** lets you, for example, split one range for both sexes into
   one for men and one for women.
8. Press **Save range**.

The system refuses a change that would leave two active ranges overlapping, or leave an adult
without a range; the message says which. Fix the form and save again.

**Retire a range:** press **Retire** beside it and confirm with **Retire range**. Results already
checked keep it.

## 3. Change and trend thresholds

For each test, two kinds of setting decide when the system flags a change:

**Change since the last result** (delta check):

- **Change of at least** (in the test's unit) and **Percentage change of at least**;
- **Flag when**: either is reached, or both are reached;
- **Last result no older than (days)**: older results are not compared;
- **Source for the change settings**: required.

**Trend over several results:**

- **Change per 30 days of at least**: the slope that counts as a trend;
- **Fitted through the last (results)**, **Needing at least (results)**, **Spread over at least
  (days)**, **Leaving out results older than (days)**;
- **Source for the trend settings**: required.

**Step by step:** choose **Thresholds**, open **Set a test's thresholds**, choose the **Test** (the
current settings are shown), change the values, fill in both sources, and press **Save thresholds**.
Saving replaces the active settings for that test; flags already raised keep the settings they used.

## 4. Aliases: other names for a test

When the review queue keeps showing "Unknown test name" for a name your laboratory really uses
(for example "SGPT" for ALT), add it here so future reports are read.

1. Choose **Aliases** and pick the **Test**.
2. Type the **New name** exactly as printed. Capitals and extra spaces are ignored; other
   characters must match.
3. Leave **Measured as** on **standard** for a plain other name. Choose another option only when the
   name reports something measured differently, such as **urea nitrogen** for BUN printed under
   urea, which is then converted.
4. Press **Add name**.

Aliases apply to reports uploaded from then on. Records already in the review queue must be uploaded
again by a lab scientist.

## 5. Comment rules

**Comment rules** lists the 25 rules behind the interpretive comments, each with its condition, its
wording and its source. This screen is read-only: rules are loaded from the project's seed files,
so a change goes through review. The 16 routine-panel rules were reviewed by the consulting
scientist and show who reviewed them and when; the 9 respiratory and tuberculosis rules were checked
against the published guidance each one cites, and show the date of that check instead.

When a reviewed change is loaded, the rule's old version is kept and the new one gets the next
version number. Comments already raised keep the wording and source they were raised with; the
new wording applies to reports uploaded afterwards. Tick **Show replaced versions too** to see
the old versions, each marked with the date it was replaced.

## 6. The AI assistant

The AI assistant on a patient's page (lab scientists and clinicians only; administrators don't see
patient data) is turned on in the server's `.env` file, not on a screen, because it needs a secret
key:

1. Get a key at aistudio.google.com: sign in, then **Get API key**, **Create API key**. Leave
   billing off, so it stays on the free tier.
2. Add `GEMINI_API_KEY=` with the key to `.env`. Never put the key in a screen, a message or a commit.
3. List the models the key can use with `backend/.venv/Scripts/python scripts/check_gemini.py`,
   and add one as `GEMINI_MODEL=` (for example a Flash model).
4. Restart the server.

Without both lines the assistant says it is not set up and sends nothing. Every use of it is in
the audit log.

## 7. Audit log

Every sign-in, upload, acknowledgement, patient search and change of settings is recorded.

1. Choose **Audit log**.
2. Filter by **User**, **Action**, **From** and **To** (dates), then press **Filter**.
3. Each entry shows **When**, **Who**, **Action**, **Record** and **Details**.
   Where the record belongs to a patient (a patient, report, flag or comment), **Record** shows
   the patient's reference first, for example `PT-0042`, and the record's number below it.
   You see the reference only, never the patient's results.

The log cannot be edited or deleted from the application.

## Limitations for administrators

- Ranges are for **adults** only. The system has no children's or pregnancy ranges, and you cannot add
  them here: a child's results are set aside at upload as out of scope, with the reason.
- Comment rules cannot be edited on screen (see section 5).
- New aliases and ranges apply to results uploaded afterwards; results already stored keep what they
  were checked with. That is deliberate, so a record never changes silently.
- Admins cannot see patient data, so checking a range's effect on real results needs a clinician or
  lab scientist.
- See also the general limitations in [the overview](README.md).
