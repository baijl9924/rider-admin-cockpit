export type StaffRole = "recruiter" | "station_manager" | "ops" | "admin" | "auditor";

export interface StaffAccount {
  user_id: string;
  display_name: string;
  role: StaffRole;
  cities: string[];
  stations: string[];
  active: boolean;
}

export interface StaffTokenResponse {
  access_token: string;
  token_type: "bearer";
  expires_in_seconds: number;
  user_id: string;
  display_name: string;
  role: StaffRole;
  cities: string[];
  stations: string[];
}

export interface AppliedFilters {
  channel?: string | null;
  city?: string | null;
  station_id?: string | null;
  date_from?: string | null;
  date_to?: string | null;
}

export interface CoreKPIs {
  inbound_leads: number;
  ai_received_leads: number;
  ai_reception_rate: number;
  completed_leads: number;
  signup_completion_rate: number;
  ai_first_response_ms_mean: number;
  ai_first_response_ms_p95: number;
  booked_leads: number;
  interviewed_leads: number;
  booking_to_interview_rate: number;
  handoff_leads: number;
  handoff_rate: number;
  hired_count: number;
  hire_conversion_rate: number;
  total_events_scanned: number;
  filters: AppliedFilters;
}

export interface FunnelStage {
  stage_key: "inbound" | "completed" | "booked" | "interviewed" | "hired";
  stage_label: string;
  count: number;
  conversion_from_prev: number;
  conversion_from_inbound: number;
}

export interface ChannelPerformanceRow {
  channel: string;
  channel_label: string;
  inbound_leads: number;
  ai_received_leads: number;
  ai_reception_rate: number;
  completed_leads: number;
  signup_completion_rate: number;
  ai_first_response_ms_mean: number;
  ai_first_response_ms_p95: number;
  booked_leads: number;
  interviewed_leads: number;
  booking_to_interview_rate: number;
  handoff_leads: number;
  handoff_rate: number;
  hired_count: number;
  hire_conversion_rate: number;
}

export interface StationQuotaRow {
  station_id: string;
  station_name: string;
  city: string;
  city_label: string;
  lat: number;
  lng: number;
  open_quota: number;
  design_capacity: number;
  inbound_leads: number;
  booked_count: number;
  interviewed_count: number;
  hired_count: number;
  quota_gap: number;
  fill_rate: number;
}

export interface ConcurrencyPoint {
  bucket: string;
  concurrent_sessions: number;
  peak_sessions: number;
  design_capacity: number;
  utilization_pct: number;
  over_capacity: boolean;
}

export interface ConcurrencyCurve {
  granularity: "hour" | "day";
  design_capacity: number;
  peak_concurrent_sessions: number;
  peak_utilization_pct: number;
  over_capacity_buckets: number;
  points: ConcurrencyPoint[];
  filters: AppliedFilters;
}

export interface QAViolationItem {
  violation_type: string;
  violation_label: string;
  count: number;
  share: number;
}

export interface KnowledgeGapItem {
  rank: number;
  topic: string;
  miss_count: number;
  affected_cities: string[];
  suggested_action: string;
}

export interface QASummary {
  sampled_count: number;
  violation_count: number;
  violation_rate: number;
  violations_by_type: QAViolationItem[];
  top_knowledge_gaps: KnowledgeGapItem[];
  filters: AppliedFilters;
}

export interface OptionItem {
  value: string;
  label: string;
  city?: string | null;
}

export interface FilterOptions {
  channels: OptionItem[];
  cities: OptionItem[];
  stations: OptionItem[];
  date_min?: string | null;
  date_max?: string | null;
}

export interface CockpitOverview {
  kpis: CoreKPIs;
  funnel: { stages: FunnelStage[]; filters: AppliedFilters };
  channels: { rows: ChannelPerformanceRow[]; filters: AppliedFilters };
  stations: {
    rows: StationQuotaRow[];
    total_open_quota: number;
    total_hired: number;
    total_quota_gap: number;
    filters: AppliedFilters;
  };
  concurrency: ConcurrencyCurve;
  qa_summary: QASummary;
  filter_options: FilterOptions;
}

export type ConfigDomain =
  | "collection_fields"
  | "dialog_flow"
  | "policy_kb"
  | "stations_quotas"
  | "accounts_roles";

export interface CollectionFieldItem {
  field_key: string;
  label: string;
  required: boolean;
  sensitivity_level: "L1" | "L2" | "L3";
  llm_visible: boolean;
  retention_days: number;
  mask_rule: "none" | "name_mask" | "phone_mask" | "id_mask" | "date_ym_only";
  sort_order: number;
  enabled: boolean;
}

export interface DialogFlowNodeItem {
  node_key: string;
  label: string;
  enabled: boolean;
  sort_order: number;
  branch_type: "normal" | "end_minor" | "handoff" | "booking";
  trigger_action: "none" | "show_stations" | "booking_confirmed" | "handoff" | "end_minor";
  minor_age_threshold?: number | null;
  prompt_hint: string;
}

export interface PolicyKBEntryItem {
  doc_id: string;
  city: string;
  kb_version: string;
  title: string;
  category: string;
  effective_date: string;
  source_citation: string;
  content_markdown: string;
  active: boolean;
}

export interface StationQuotaConfigItem {
  id: string;
  name: string;
  city: string;
  lat: number;
  lng: number;
  open_quota: number;
  design_capacity: number;
  active: boolean;
}

export interface ConfigRevision {
  id: string;
  domain: ConfigDomain;
  scope_key: string;
  version_number: number;
  status: "draft" | "pending_review" | "published" | "rejected" | "superseded";
  payload: Record<string, unknown>;
  change_summary: string;
  author_id: string;
  author_role: string;
  reviewer_id?: string | null;
  reviewer_role?: string | null;
  review_comment?: string | null;
  rollback_from_version?: number | null;
  created_at: string;
  submitted_at?: string | null;
  reviewed_at?: string | null;
  published_at?: string | null;
}

export interface DiffChangeItem {
  path: string;
  change_type: "added" | "removed" | "modified";
  before?: unknown;
  after?: unknown;
}

export interface ConfigDiffResponse {
  domain: ConfigDomain;
  scope_key: string;
  base_version: number;
  target_version: number;
  added_count: number;
  removed_count: number;
  modified_count: number;
  changes: DiffChangeItem[];
}

export interface Task1CollectionFieldContract {
  field_key: string;
  label: string;
  required: boolean;
  sensitivity_level: "L1" | "L2" | "L3";
  llm_visible: boolean;
  send_to_llm: boolean;
  forbid_llm: boolean;
  llm_policy: "ALLOW_LLM" | "FORBID_LLM";
  redaction_required: boolean;
  vault_tokenize: boolean;
  retention_days: number;
  mask_rule: string;
  sort_order: number;
  enabled: boolean;
}

export interface Task1ConfigSyncPayload {
  contract_version: "v1";
  exported_at: string;
  bundle_versions: Record<string, unknown>;
  collection_fields: Task1CollectionFieldContract[];
  llm_guardrails: {
    mask_before_llm: boolean;
    forbidden_llm_fields: string[];
    allowed_llm_fields: string[];
    vault_tokenized_fields: string[];
  };
  dialog_flow: Record<string, unknown>;
  policy_kb_by_city: Record<string, PolicyKBEntryItem[]>;
  stations: StationQuotaConfigItem[];
}

export interface MockTask1Delivery {
  id: string;
  outbox_event_id: string;
  event_type: string;
  signature_valid: boolean;
  config_domain: string;
  version_number: number;
  forbidden_llm_fields: string[];
  received_at: string;
}

export interface ExportAuditRecord {
  id: string;
  export_format: string;
  report_type: string;
  filters: Record<string, unknown>;
  watermark_text: string;
  actor_id: string;
  actor_role: string;
  row_count: number;
  file_size_bytes: number;
  sha256_hex: string;
  filename: string;
  created_at: string;
}
