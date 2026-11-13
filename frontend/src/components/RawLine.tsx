// A record exactly as it was in the file, field by field, so a person can find and fix it in the
// source (WIREFRAMES §6: "The raw record is shown exactly as it was in the file").

import type { RawRecord } from "../api/types";

const FIELDS: [keyof RawRecord, string][] = [
  ["patient_ref", "Patient"], ["sex", "Sex"], ["dob", "Born"], ["age", "Age"], ["collected_at", "Collected"],
  ["test_name", "Test"], ["value", "Value"], ["unit", "Unit"], ["printed_range", "Printed range"],
];

/** Where the record was: "Row 2", or "Row 2, column “ALT [U/L]”" in layout L2. */
export function whereFound(record: RawRecord): string {
  return record.source_column ? `Row ${record.source_row}, column “${record.source_column}”` : `Row ${record.source_row}`;
}

export function RawLine({ record }: { record: RawRecord }) {
  const where = whereFound(record);
  return (
    <div>
      <p className="text-sm font-semibold text-muted">{where}</p>
      <dl className="mt-0.5 flex flex-wrap gap-x-4 gap-y-0.5 text-sm">
        {FIELDS.filter(([key]) => record[key] !== undefined && record[key] !== "").map(([key, label]) => (
          <div key={key} className="flex gap-1">
            <dt className="text-muted">{label}</dt>
            {/* pre: spaces and odd characters exactly as typed */}
            <dd className="font-semibold whitespace-pre tabular">{String(record[key])}</dd>
          </div>
        ))}
      </dl>
      {record.layout_problem && <p className="mt-0.5 text-sm text-muted">Layout: {record.layout_problem}</p>}
    </div>
  );
}
