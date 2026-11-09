# User guide: Biochem Diagnostic Support

This guide explains how to use the application. There is one guide for each kind of account:

| Your account | What you do in the application | Your guide |
|---|---|---|
| **Clinician** (doctor) | Review patients' results, flags and comments, and acknowledge them | [the clinicians' guide](CLINICIAN.md) |
| **Lab scientist** | Upload reports, deal with records that need review, and everything a clinician does | [the lab scientists' guide](LAB_SCIENTIST.md) |
| **Admin** | Manage accounts, reference ranges, thresholds and test names, and read the audit log. Admins see no patient data | [the administrators' guide](ADMIN.md) |

Read this page first: it covers what every user needs.

## What the application does

1. It **reads** biochemistry reports: CSV spreadsheets, PDF reports and analyser slips saved as text.
2. It **checks** every result against the laboratory's reference range and critical limits, and
   raises a **flag** when a result is out of range, has changed sharply since the last one, or is
   drifting over several results.
3. It **follows** each patient over time, with a chart of any test and a history of every report.
4. It adds short **comments** when results form a known pattern (for example, ALT and AST both raised).

Every flag and comment states its reason and the source of the limit it used.

> **Decision support only.** The application never makes a diagnosis. A qualified person must review
> every flag and comment before acting on it.

## Signing in and out

1. Open the application's address in a web browser (Microsoft Edge, Google Chrome or Firefox).
2. Enter the **email** and **password** your administrator gave you, and press **Sign in**.
3. You arrive at your first screen: the **Flag queue** for clinicians and lab scientists, **Users**
   for admins.
4. To leave, press **Sign out** at the foot of the blue navigation rail (at the top on a phone).

Good to know:

- A session lasts **60 minutes**. After that you are asked to sign in again ("Your session ended").
- After **5 wrong passwords** for the same email within 15 minutes, signing in is blocked for a
  while; the message says how long to wait.
- Closing the browser tab signs you out: your sign-in is kept only in that tab, and is gone when it
  closes.
- If your administrator changes your account while you are signed in, you are signed out and
  asked to sign in again ("Your own account changed").

## Finding your way around

- The **navigation rail** on the left lists only the screens your account may use. The marked item
  is where you are. On a narrow screen the rail becomes a band across the top; swipe the row of
  links sideways to see them all.
- Every address can be bookmarked or shared with a colleague who has the same kind of account: a
  patient page with a chosen test and period opens exactly as you left it.
- **Keyboard:** press Tab to move between controls; the first Tab offers **Skip to content**.
  Every control has a visible focus outline.
- Long lists are split into pages, with **Previous** and **Next** buttons beneath them.

## What the colours and symbols mean

Colour is never the only signal: every status is also written out.

| Tag | Meaning |
|---|---|
| **Normal** (green) | Within the reference range |
| **▲ High** / **▼ Low** (amber) | Outside the reference range, but not critical |
| **▲▲ Critical high** / **▼▼ Critical low** (red) | Beyond a critical limit: needs urgent attention |
| **Possibly …** (for example "Possibly critical high") | The lab printed a bound such as "<2.5", so the exact value is unknown; the tag shows the most serious status it allows. Verify it |
| **Δ Significant change** | Changed sharply since the patient's previous result |
| **↗ Rising trend** / **↘ Falling trend** | Moving steadily in one direction over several results |
| **– No reference range** | The test has no reference range for this sample (for example random glucose, which has critical limits only) |

The small **strip** beside a flag shows the result on its reference interval: the green band is the
reference range, the hatched ends are beyond the critical limits, and the black marker is the result.

## Limitations every user should know

- **Adults only.** Reference ranges are set for adults. Results for children are not interpreted,
  and pregnancy-specific ranges are not handled.
- **One set of ranges.** Results are compared with the ranges stored in the application, not with
  the range printed on the report. The printed range is shown beside each result for comparison.
- **Dates are read day first** (DD/MM/YYYY), as Nigerian laboratories print them.
- **Only some report layouts are understood.** A report the application cannot read with certainty
  is sent to a lab scientist for review, never guessed. Scanned PDFs (pictures of pages) cannot be read.
- **Tests outside the project's scope** (for example GGT, total protein, uric acid) are recognised
  and set aside, not stored.
- **Comments cover 16 known patterns** only, and cannot take the full clinical picture into account.
- **Trends** need at least 3 results spread over at least 14 days.
- **Prototype.** The application holds invented (synthetic) data only. It is not certified as a
  medical device and is not for use on real patients without further validation.
