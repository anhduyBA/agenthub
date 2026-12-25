/** Kiểu dữ liệu theo openapi/agenthub.v1.yaml. Đổi hợp đồng thì sửa ở đây. */

export type Role = "end_user" | "developer" | "admin";
export type Account = { user_id: string; role: Role; display_name: string };
export type Session = { access_token: string; account: Account };

export type Price = { id: string; mode: "per_successful_run"; currency: string; amountMinor: number };
export type Disclosures = { developerCanReadTaskData: true; dataRetentionDaysOnHost: number };

export type Listing = {
  agent_id: string;
  slug: string;
  author: string;
  display_name: string;
  version_id: string;
  version: string;
  digest: string;
  price: Price;
  disclosures: Disclosures;
  scopes: string[];
  online: boolean;
  refund_policy: string;
};

export type JsonSchema = {
  type?: string | string[];
  required?: string[];
  properties?: Record<string, JsonSchema>;
  items?: JsonSchema;
  minLength?: number;
  maxLength?: number;
  maxItems?: number;
};

export type Manifest = {
  metadata: { slug: string; version: string; displayName: string };
  spec: {
    execution: { adapter: string; timeoutSeconds: number; maxConcurrentRuns: number };
    inputSchema: JsonSchema;
    outputSchema: JsonSchema;
    connectors: { id: string; scopes: string[] }[];
    pricingPlans: Price[];
    disclosures: Disclosures;
  };
};

export type Agent = { agent_id: string; slug: string; author: string };
export type Version = {
  agent_id: string;
  version_id: string;
  version: string;
  digest: string;
  status: "pending" | "approved" | "rejected";
  manifest: Manifest;
};
export type Review = {
  version_id: string;
  decision: "approved" | "rejected";
  reason: string;
  reviewer_id: string;
  reviewed_at: string;
};

export type Host = { host_id: string; name: string; online: boolean };
export type PairingCode = { pairing_code: string; expires_at: string };

export type Rental = {
  rental_id: string;
  status: "active" | "expired" | "revoked";
  version_id: string;
  digest: string;
  price: Price;
  fee_bps: number;
  cancel_charge_percent: number;
  disclosures: Disclosures;
  scopes: string[];
  payment_status: "simulated" | "authorized" | "declined";
};

export type RunState =
  | "created" | "offered" | "accepted" | "running" | "succeeded"
  | "failed" | "unavailable" | "cancelled" | "timed_out" | "interrupted";

export type Run = {
  run_id: string;
  rental_id: string;
  state: RunState;
  payment_status: "pending" | "held" | "captured" | "released" | "declined";
  started_at: string | null;
  progress?: { percent: number; message?: string };
  output?: Record<string, unknown>;
  error?: string;
};

export type LedgerEntry = {
  run_id: string;
  rental_id: string;
  kind: "hold" | "release" | "capture" | "reversal";
  currency: string;
  postings: { account: string; side: "debit" | "credit"; amount_minor: number }[];
};

export type Earnings = {
  currency: string;
  gross_minor: number;
  platform_fee_minor: number;
  provider_fee_minor: number;
  developer_share_minor: number;
};
