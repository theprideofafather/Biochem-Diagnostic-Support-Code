// The shapes the API sends (backend/app/schemas). Lab values arrive as strings ("6.9") and are
// shown exactly as sent, never re-rounded (D-055). Times carry the lab's offset (+01:00).

export type Role = "admin" | "lab_scientist" | "clinician";

export interface User {
  id: number;
  email: string;
  full_name: string;
  role: Role;
}

export interface TokenResponse {
  access_token: string;
  token_type: "bearer";
  expires_at: string;
  user: User;
}

export interface Page<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}

export type RangeStatus = "critical_low" | "low" | "normal" | "high" | "critical_high" | "no_range";
export type Severity = "critical" | "abnormal" | "info";
export type FlagType = "range" | "delta" | "trend";
export type FlagCategory = "critical_low" | "low" | "high" | "critical_high" | "significant_change" | "rising" | "falling";
export type Comparator = "=" | "<" | ">";
export type ReviewStatus = "open" | "acknowledged";

/** A range flag's evidence carries the limits it was compared with; delta and trend flags carry
 * their own values (backend/app/analysis). */
export interface FlagEvidence {
  low?: string | null;
  high?: string | null;
  critical_low?: string | null;
  critical_high?: string | null;
  high_is_cutoff?: boolean;
  band?: string;
  certain?: boolean;
  [key: string]: unknown;
}

export interface Flag {
  id: number;
  flag_type: FlagType;
  category: FlagCategory;
  severity: Severity;
  reason: string;
  evidence: FlagEvidence;
  source: string;
  status: ReviewStatus;
  reviewed_by: number | null;
  reviewed_by_name: string | null;
  reviewed_at: string | null;
  review_note: string | null;
  created_at: string;
  result_id: number;
  report_id: number;
  patient_id: number;
  patient_ref: string;
  biomarker_code: string;
  biomarker_name: string;
  value: string;
  comparator: Comparator;
  unit: string;
  answer?: string | null;
  collected_at: string;
}

export type Sex = "M" | "F";
export type Panel = "liver" | "renal" | "electrolytes" | "lipids" | "glycaemic" | "respiratory";

/** What a comment rule was checked against before it was switched on (D-143). */
export type ReviewBasis = "expert" | "published_guidance";

export interface Biomarker {
  id: number;
  code: string;
  name: string;
  panel: Panel;
  coded?: boolean; // reports a finding, not a number (D-145)
  canonical_unit: string;
  display_order: number;
}

/** The reference-range row a result was compared with, and its clinical source. */
export interface Limits {
  unit: string;
  low: string | null;
  high: string | null;
  critical_low: string | null;
  critical_high: string | null;
}

export interface RangeUsed {
  id: number;
  band: string;
  low: string | null;
  high: string | null;
  high_is_cutoff: boolean;
  critical_low: string | null;
  critical_high: string | null;
  source: string;
  // The limits in the printed unit, when the result was compared as printed: a lipid in mg/dL (D-075).
  as_printed: Limits | null;
}

/** How the lab's value became the stored one: stored = raw × multiplier + offset (D-011). */
export interface Conversion {
  from_unit: string;
  measured_as: string;
  multiplier: string;
  offset: string;
  source: string;
}

export interface Result {
  id: number;
  report_id: number;
  collected_at: string;
  biomarker: Biomarker;
  value: string;
  comparator: Comparator;
  unit: string;
  raw_name: string;
  raw_value: string;
  raw_unit: string;
  conversion: Conversion;
  printed_range_text: string | null;
  range_status: RangeStatus;
  range_status_certain: boolean;
  range_used: RangeUsed | null;
  /** A coded result's answer, e.g. "MTB detected" (D-145); its value is then only the answer's rank. */
  answer?: string | null;
}

export interface Insight {
  id: number;
  rule_code: string;
  rule_name: string;
  message: string;
  evidence: Record<string, unknown>;
  source: string;
  review_basis: ReviewBasis;
  disclaimer: string;
  status: ReviewStatus;
  reviewed_by: number | null;
  reviewed_by_name: string | null;
  reviewed_at: string | null;
  review_note: string | null;
  created_at: string;
  report_id: number;
  patient_id: number;
  patient_ref: string;
  collected_at: string;
}

export interface Patient {
  id: number;
  anon_ref: string;
  sex: Sex;
  date_of_birth: string | null;
  age_at_last_report: number | null;
  last_collected_at: string | null;
  report_count: number;
  open_flag_count: number;
}

export interface ReportListItem {
  id: number;
  collected_at: string;
  age_at_collection_years: number | null;
  source_report_ref: string | null;
  upload_id: number;
  filename: string;
  layout: string | null;
  result_count: number;
  flag_count: number;
  open_flag_count: number;
}

export interface PatientSummary {
  patient: Patient;
  latest_results: Result[];
  open_flags: Flag[];
  open_insights: Insight[];
}

export interface Series {
  patient_id: number;
  biomarker: Biomarker;
  points: { result: Result; flags: Flag[] }[];
}

export interface ReportDetail {
  id: number;
  patient: Patient;
  collected_at: string;
  age_at_collection_years: number | null;
  source_report_ref: string | null;
  upload_id: number;
  filename: string;
  layout: string | null;
  results: Result[];
  flags: Flag[];
  insights: Insight[];
}

export type UploadStatus = "parsed" | "partial" | "failed";
export type SetAsideKind = "needs_review" | "out_of_scope" | "duplicate";

export interface Upload {
  id: number;
  filename: string;
  format: "csv" | "pdf" | "txt";
  layout: string | null;
  status: UploadStatus;
  accepted_count: number;
  quarantined_count: number;
  out_of_scope_count: number;
  duplicate_count: number;
  error: string | null;
  uploaded_at: string;
  uploaded_by: number;
}

/** One record as the parser read it from the file, before any normalising. */
export interface RawRecord {
  source_row: number;
  source_column?: string;
  patient_ref: string;
  sex: string;
  dob: string;
  age: string;
  collected_at: string;
  test_name: string;
  value: string;
  unit: string;
  printed_range: string;
  layout_problem?: string;
}

/** A record not stored as a result, with the reason (FR-DSH-6, FR-DSH-7). */
export interface SetAsideRecord {
  id: number;
  upload_id: number;
  kind: SetAsideKind;
  raw_record: RawRecord;
  reason: string;
  critical_reason: string | null; // why some reading of it would be critical: it then heads the queue (D-078)
  status: "pending" | "rejected" | "closed";
  resolved_by: number | null;
  resolved_at: string | null;
  filename?: string; // the review queue adds the upload's file name
  // The review queue also says how many records waiting share this exact reason (this one
  // included), how many of those could be critical, and the newest of them (D-107, D-108).
  same_reason_count?: number;
  same_reason_critical?: number;
  same_reason_last_id?: number;
}

export interface UserAdmin extends User {
  is_active: boolean;
  created_at: string;
}

export interface RangeAdmin {
  id: number;
  biomarker_code: string;
  sex: "M" | "F" | "any";
  age_min_years: number;
  age_max_years: number; // the first year after the band
  low: string | null;
  high: string | null;
  high_is_cutoff: boolean;
  critical_low: string | null;
  critical_high: string | null;
  // The same limits as the guideline writes them in a conventional unit, e.g. 150 mg/dL for
  // triglycerides: a result printed in that unit is compared as printed (D-075).
  conventional_unit: string | null;
  conventional_low: string | null;
  conventional_high: string | null;
  conventional_critical_low: string | null;
  conventional_critical_high: string | null;
  source: string;
  valid_from: string;
  retired_at: string | null;
  created_by: number;
}

export interface Threshold {
  id: number;
  biomarker_code: string;
  delta_abs: string;
  delta_pct: string;
  delta_rule: "either" | "both";
  delta_max_days: number;
  trend_slope_per_30_days: string;
  trend_window_n: number;
  trend_min_points: number;
  trend_min_span_days: number;
  trend_max_age_days: number;
  delta_source: string;
  trend_source: string;
  valid_from: string;
  retired_at: string | null;
  created_by: number;
}

export interface Alias {
  id: number;
  biomarker_id: number;
  alias: string;
  measured_as: string;
}

export interface InsightRule {
  code: string;
  name: string;
  condition: Record<string, unknown>;
  message: string;
  source_reference: string;
  expert_reviewed_by: string | null;
  expert_reviewed_at: string | null;
  review_basis: ReviewBasis;
  guidance_checked_at: string | null;
  is_active: boolean;
  version: number;
  retired_at: string | null;
}

export interface AuditEntry {
  id: number;
  at: string;
  user_id: number;
  user_email: string;
  action: string;
  entity_type: string;
  entity_id: number | null;
  patient_ref: string | null;
  details: Record<string, unknown>;
}

export interface ApiErrorBody {
  error: { code: string; message: string };
}

/** The AI assistant (D-144). */
export interface AssistantStatus {
  available: boolean;
  model: string | null;
}

export interface AssistantMessage {
  id: number;
  speaker: "clinician" | "assistant";
  text: string;
  created_at: string;
}

export interface Conversation {
  id: number;
  patient_id: number;
  started_by_name: string;
  can_ask: boolean;
  model: string;
  context: string;
  label: string;
  created_at: string;
  messages: AssistantMessage[];
}
