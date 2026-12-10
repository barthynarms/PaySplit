export type KycStatus = "none" | "pending" | "verified" | "failed";

export interface UserProfile {
  id: string;
  email: string;
  full_name: string | null;
  kyc_status: KycStatus;
}

export interface AccountInfo {
  type: "collection" | "savings" | "external";
  account_number: string | null;
  bank_name: string | null;
  balance_kobo: number;
}

export interface Bank {
  name: string;
  code: string;
}

export interface Beneficiary {
  id: string;
  name: string;
  bank_code: string;
  account_number: string;
  account_name: string | null;
  paystack_recipient_code: string | null;
}

export interface SplitRuleItem {
  id?: string;
  position: number;
  destination: "beneficiary" | "savings";
  beneficiary_id: string | null;
  beneficiary_name?: string | null;
  kind: "fixed" | "percent";
  amount_kobo: number | null;
  basis_points: number | null;
}

export interface SplitRule {
  id: string;
  name: string;
  active: boolean;
  cycle_day: number;
  items: SplitRuleItem[];
}

export interface SplitPreviewAllocation {
  item_id: string;
  amount_kobo: number;
  destination: "beneficiary" | "savings";
  beneficiary_id: string | null;
  beneficiary_name?: string | null;
}

export interface SplitPreview {
  input_kobo: number;
  allocations: SplitPreviewAllocation[];
  unallocated_kobo: number;
}

export interface UpcomingSplit {
  has_active_rule: boolean;
  rule_id?: string;
  rule_name?: string;
  cycle_day?: number;
  kyc_verified: boolean;
  collection_balance_kobo: number;
  already_ran_this_cycle: boolean;
  next_run_date: string | null;
  cycle_key: string;
  estimated_allocations: SplitPreviewAllocation[];
  estimated_unallocated_kobo: number;
  warning: string | null;
}

export interface TransferRecord {
  id: string;
  split_run_id: string;
  rule_item_id: string;
  beneficiary_id: string | null;
  beneficiary_name: string | null;
  account_number: string | null;
  bank_code: string | null;
  amount_kobo: number;
  status: "pending" | "processing" | "success" | "failed";
  provider_transfer_code: string | null;
  failure_reason: string | null;
  attempts: number;
  created_at: string | null;
  updated_at: string | null;
}

export interface SavingsMoveRecord {
  id: string;
  reference: string;
  amount_kobo: number;
  created_at: string | null;
}

export interface SplitRun {
  id: string;
  rule_id: string;
  rule_name: string | null;
  payin_id: string | null;
  cycle_key: string;
  trigger: "auto" | "manual";
  status: "pending" | "processing" | "completed" | "partial_failure" | "failed";
  input_kobo: number;
  total_allocated_kobo: number;
  unallocated_kobo: number;
  transfer_count: number;
  failed_transfer_count: number;
  created_at: string | null;
  transfers?: TransferRecord[];
  savings_moves?: SavingsMoveRecord[];
}

export type TransactionType = "payin" | "savings_move" | "transfer";

export interface TransactionItem {
  id: string;
  type: TransactionType;
  direction: "credit" | "internal" | "debit";
  amount_kobo: number;
  status: string;
  reference: string;
  title: string;
  counterparty: string;
  split_run_id: string | null;
  failure_reason: string | null;
  created_at: string;
}

export interface TransactionDetail extends TransactionItem {
  user_email: string;
  user_name: string;
  amount_formatted: string;
  ledger_entries: {
    kind: string;
    reference: string;
    account_type: string;
    amount_kobo: number;
  }[];
}

export interface StatementData {
  period: { from_date: string; to_date: string };
  balances: { collection_kobo: number; savings_kobo: number };
  summary: {
    total_payins_kobo: number;
    total_transfers_kobo: number;
    total_saved_kobo: number;
    transaction_count: number;
  };
  entries: TransactionItem[];
}

export interface AppNotification {
  id: string;
  type: string;
  title: string;
  body: string;
  read: boolean;
  read_at: string | null;
  created_at: string | null;
}
