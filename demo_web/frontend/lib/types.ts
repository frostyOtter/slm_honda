// Mirror của pydantic schemas ở backend (demo_web/backend/schemas.py).

export type Mode = "DEMO" | "SLM";

export interface AppConfig {
  mode: Mode;
  base: string;
  adapter: string;
  greeting: string;
}

export interface CardStep {
  tier: number | null;
  action: string;
  expected_time: string;
}

export interface CustomerCard {
  rc_label: string;
  why_plain: string;
  eta_ttr: string | null;
  steps: CardStep[];
}

export interface DiagnoseResponse {
  outcome: "card" | "handoff";
  diagnosis_id: string | null;
  card: CustomerCard | null;
  ticket_id: string | null;
  message: string | null;
}

export interface Customer {
  name?: string;
  company?: string;
  vehicle?: string;
  vin?: string;
  region?: string;
}

export interface TicketSummary {
  ticket_id: string;
  ts: string;
  status: string;
  difficulty: string | null;
  root_cause: string | null;
  override_rc: string | null;
  runbook_id: string | null;
  complaint: string;
  customer: Customer;
}

export interface DifferentialItem {
  rc: string;
  likelihood: string | number;
  why: string;
}

// Phiếu chi tiết (như log_case ghi ra) — chỉ khai báo các trường frontend dùng.
export interface TicketDetail {
  ticket_id: string;
  ts: string;
  status: string;
  mode: string;
  customer: Customer;
  complaint: string;
  think: string | null;
  root_cause: string | null;
  override_rc: string | null;
  confidence: number | null;
  sub_cause: string | null;
  difficulty: string | null;
  origin: string;
  runbook_id: string | null;
  owner_team: string | null;
  support_contact: string | null;
  differential: DifferentialItem[];
  evidence_in_ticket: string[];
  to_confirm: string[];
  customer_email: string | null;
  latency_s: number | null;
}
