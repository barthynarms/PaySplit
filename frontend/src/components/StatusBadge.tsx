import { AlertCircle, CheckCircle2, Clock, XCircle } from "lucide-react";

const STATUS_MAP: Record<string, { label: string; cls: string; icon: "ok" | "warn" | "err" | "wait" }> = {
  verified: { label: "KYC Verified", cls: "badge-success", icon: "ok" },
  completed: { label: "Completed", cls: "badge-success", icon: "ok" },
  success: { label: "Success", cls: "badge-success", icon: "ok" },
  processing: { label: "Processing", cls: "badge-info", icon: "wait" },
  pending: { label: "Pending", cls: "badge-warning", icon: "wait" },
  partial_failure: { label: "Partial Failure", cls: "badge-warning", icon: "warn" },
  failed: { label: "Failed", cls: "badge-danger", icon: "err" },
  none: { label: "Unverified", cls: "badge-neutral", icon: "warn" },
};

export function StatusBadge({ status }: { status: string }) {
  const cfg = STATUS_MAP[status] ?? {
    label: status.replace(/_/g, " "),
    cls: "badge-neutral",
    icon: "wait" as const,
  };

  return (
    <span className={`badge ${cfg.cls}`}>
      {cfg.icon === "ok" && <CheckCircle2 size={13} aria-hidden="true" />}
      {cfg.icon === "wait" && <Clock size={13} aria-hidden="true" />}
      {cfg.icon === "warn" && <AlertCircle size={13} aria-hidden="true" />}
      {cfg.icon === "err" && <XCircle size={13} aria-hidden="true" />}
      <span>{cfg.label}</span>
    </span>
  );
}
