import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ArrowRight, CalendarClock, Copy, Play, RefreshCw, Vault, Wallet } from "lucide-react";
import { api } from "../api/client";
import { StatusBadge } from "../components/StatusBadge";
import type { AccountInfo, SplitRun, TransactionItem, UpcomingSplit } from "../types/api";
import { formatDateOnly, formatDateTime, formatNaira } from "../utils/money";

const SEGMENT_COLORS = ["#3b5bdb", "#059669", "#0284c7", "#d97706", "#7c3aed", "#db2777"];

export function DashboardPage() {
  const [accounts, setAccounts] = useState<AccountInfo[]>([]);
  const [upcoming, setUpcoming] = useState<UpcomingSplit | null>(null);
  const [runs, setRuns] = useState<SplitRun[]>([]);
  const [txns, setTxns] = useState<TransactionItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const [running, setRunning] = useState(false);
  const [actionFeedback, setActionFeedback] = useState<{ kind: "success" | "error"; text: string } | null>(
    null
  );

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [accRes, upRes, runsRes, txnRes] = await Promise.all([
        api.getAccounts(),
        api.getUpcomingSplit(),
        api.listSplitRuns(),
        api.listTransactions({ limit: 6 }),
      ]);
      setAccounts(accRes.accounts);
      setUpcoming(upRes);
      setRuns(runsRes.runs.slice(0, 4));
      setTxns(txnRes.transactions);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load dashboard");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  async function copyAccount(num: string) {
    try {
      await navigator.clipboard.writeText(num);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      // ignore clipboard restrictions
    }
  }

  async function handleRunSplit() {
    setRunning(true);
    setActionFeedback(null);
    try {
      const run = await api.runSplitNow();
      setActionFeedback({
        kind: "success",
        text: `Split ${run.cycle_key} executed (${run.status.replace("_", " ")}).`,
      });
      await loadAll();
    } catch (err) {
      setActionFeedback({
        kind: "error",
        text: err instanceof Error ? err.message : "Could not run split",
      });
    } finally {
      setRunning(false);
    }
  }

  const collection = accounts.find((a) => a.type === "collection");
  const savings = accounts.find((a) => a.type === "savings");

  if (loading) {
    return (
      <div className="form-grid" aria-busy="true" aria-label="Loading dashboard">
        <div className="grid-3">
          <div className="skeleton" style={{ height: "148px" }} />
          <div className="skeleton" style={{ height: "148px" }} />
          <div className="skeleton" style={{ height: "148px" }} />
        </div>
        <div className="skeleton" style={{ height: "220px" }} />
      </div>
    );
  }

  if (error) {
    return (
      <div className="alert alert-error" role="alert">
        <div>
          <strong>Could not load dashboard:</strong> {error}
        </div>
        <button type="button" className="btn btn-secondary btn-sm" onClick={() => void loadAll()}>
          <RefreshCw size={14} aria-hidden="true" />
          Retry
        </button>
      </div>
    );
  }

  const canRunManual =
    Boolean(upcoming?.kyc_verified) &&
    Boolean(upcoming?.has_active_rule) &&
    !upcoming?.already_ran_this_cycle &&
    (upcoming?.collection_balance_kobo ?? 0) > 0 &&
    !upcoming?.warning;

  return (
    <>
      {actionFeedback && (
        <div
          className={`alert ${actionFeedback.kind === "success" ? "alert-success" : "alert-error"}`}
          role="status"
        >
          <span>{actionFeedback.text}</span>
          <button
            type="button"
            className="btn btn-ghost btn-sm"
            onClick={() => setActionFeedback(null)}
          >
            Dismiss
          </button>
        </div>
      )}

      <div className="grid-3">
        <section className="card" aria-labelledby="collection-card-title">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <span id="collection-card-title" className="metric-label">
              Collection Account
            </span>
            <Wallet size={18} color="var(--brand-indigo)" aria-hidden="true" />
          </div>
          <p className="metric-value tabular-nums">
            {formatNaira(collection?.balance_kobo ?? 0)}
          </p>
          {collection?.account_number ? (
            <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: "0.5rem" }}>
              <span style={{ fontSize: "0.86rem", color: "var(--ink-700)" }}>
                {collection.bank_name || "Dedicated Account"} •{" "}
                <strong className="tabular-nums">{collection.account_number}</strong>
              </span>
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                aria-label="Copy collection account number"
                onClick={() => void copyAccount(collection.account_number!)}
              >
                <Copy size={14} aria-hidden="true" />
                {copied ? "Copied" : "Copy"}
              </button>
            </div>
          ) : (
            <Link to="/kyc" className="btn btn-secondary btn-sm" style={{ marginTop: "0.35rem" }}>
              Set up collection account
            </Link>
          )}
        </section>

        <section className="card" aria-labelledby="savings-card-title">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <span id="savings-card-title" className="metric-label">
              Savings Wallet
            </span>
            <Vault size={18} color="var(--emerald-600)" aria-hidden="true" />
          </div>
          <p className="metric-value tabular-nums" style={{ color: "var(--emerald-700)" }}>
            {formatNaira(savings?.balance_kobo ?? 0)}
          </p>
          <span style={{ fontSize: "0.86rem", color: "var(--ink-500)" }}>
            Funded automatically from your split rules
          </span>
        </section>

        <section className="card" aria-labelledby="upcoming-card-title">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <span id="upcoming-card-title" className="metric-label">
              Next Pay-Cycle Split
            </span>
            <CalendarClock size={18} color="var(--navy-800)" aria-hidden="true" />
          </div>
          {upcoming?.has_active_rule ? (
            <>
              <p className="metric-value" style={{ fontSize: "1.35rem" }}>
                {formatDateOnly(upcoming.next_run_date)}
              </p>
              <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: "0.5rem" }}>
                <span style={{ fontSize: "0.85rem", color: "var(--ink-500)" }}>
                  {upcoming.rule_name} ({upcoming.cycle_key})
                </span>
                <button
                  type="button"
                  className="btn btn-emerald btn-sm"
                  disabled={!canRunManual || running}
                  onClick={handleRunSplit}
                >
                  <Play size={14} aria-hidden="true" />
                  {running ? "Running…" : "Run Split Now"}
                </button>
              </div>
            </>
          ) : (
            <div style={{ marginTop: "0.5rem" }}>
              <p style={{ margin: "0 0 0.65rem", fontSize: "0.88rem", color: "var(--ink-500)" }}>
                No active split rule yet.
              </p>
              <Link to="/rules" className="btn btn-primary btn-sm">
                Build Split Rule
              </Link>
            </div>
          )}
        </section>
      </div>

      {upcoming?.has_active_rule && (
        <section className="card" aria-labelledby="breakdown-heading">
          <div className="card-header">
            <div>
              <h2 id="breakdown-heading" className="card-title">
                Upcoming Split Breakdown
              </h2>
              <p className="card-subtitle">
                Estimated allocations using your current collection balance of{" "}
                <strong className="tabular-nums">{formatNaira(upcoming.collection_balance_kobo)}</strong>
              </p>
            </div>
            <Link to="/rules" className="btn btn-secondary btn-sm">
              Edit Rule
            </Link>
          </div>

          {upcoming.warning ? (
            <div className="alert alert-info">{upcoming.warning}</div>
          ) : upcoming.estimated_allocations.length === 0 ? (
            <div className="empty-state">
              <p>Add a rule item or fund your collection account to preview upcoming allocations.</p>
            </div>
          ) : (
            <>
              <div className="split-bar" role="img" aria-label="Estimated split allocation bar">
                {upcoming.estimated_allocations.map((alloc, idx) => {
                  const pct =
                    upcoming.collection_balance_kobo > 0
                      ? (alloc.amount_kobo / upcoming.collection_balance_kobo) * 100
                      : 0;
                  return (
                    <div
                      key={alloc.item_id}
                      className="split-segment"
                      style={{
                        width: `${pct}%`,
                        background: SEGMENT_COLORS[idx % SEGMENT_COLORS.length],
                      }}
                      title={`${
                        alloc.destination === "savings" ? "Savings Wallet" : alloc.beneficiary_name || "Beneficiary"
                      }: ${formatNaira(alloc.amount_kobo)}`}
                    />
                  );
                })}
              </div>

              <div className="table-wrap">
                <table className="table">
                  <thead>
                    <tr>
                      <th>Destination</th>
                      <th>Type</th>
                      <th>Estimated Amount</th>
                    </tr>
                  </thead>
                  <tbody>
                    {upcoming.estimated_allocations.map((alloc, idx) => (
                      <tr key={alloc.item_id}>
                        <td>
                          <span style={{ display: "inline-flex", alignItems: "center", gap: "0.5rem" }}>
                            <span
                              style={{
                                width: "10px",
                                height: "10px",
                                borderRadius: "999px",
                                background: SEGMENT_COLORS[idx % SEGMENT_COLORS.length],
                              }}
                              aria-hidden="true"
                            />
                            <strong>
                              {alloc.destination === "savings"
                                ? "Savings Wallet"
                                : alloc.beneficiary_name || "Beneficiary"}
                            </strong>
                          </span>
                        </td>
                        <td>{alloc.destination === "savings" ? "Internal Savings" : "Bank Transfer"}</td>
                        <td className="tabular-nums">
                          <strong>{formatNaira(alloc.amount_kobo)}</strong>
                        </td>
                      </tr>
                    ))}
                    <tr>
                      <td style={{ color: "var(--ink-500)" }}>Unallocated Remainder</td>
                      <td style={{ color: "var(--ink-500)" }}>Stays in Collection</td>
                      <td className="tabular-nums" style={{ color: "var(--ink-700)" }}>
                        {formatNaira(upcoming.estimated_unallocated_kobo)}
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </>
          )}
        </section>
      )}

      <div className="grid-2">
        <section className="card" aria-labelledby="recent-runs-heading">
          <div className="card-header">
            <div>
              <h2 id="recent-runs-heading" className="card-title">
                Recent Split Runs
              </h2>
              <p className="card-subtitle">Automated and manual pay-cycle executions</p>
            </div>
            <Link to="/history" className="btn btn-ghost btn-sm">
              View all <ArrowRight size={14} aria-hidden="true" />
            </Link>
          </div>

          {runs.length === 0 ? (
            <div className="empty-state">
              <h3>No split runs yet</h3>
              <p>Once salary arrives or you trigger a split manually, each execution appears here.</p>
            </div>
          ) : (
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>Cycle</th>
                    <th>Allocated</th>
                    <th>Status</th>
                  </tr>
                </thead>
                <tbody>
                  {runs.map((run) => (
                    <tr key={run.id}>
                      <td>
                        <strong>{run.cycle_key}</strong>
                        <div style={{ fontSize: "0.78rem", color: "var(--ink-500)" }}>
                          {run.trigger} • {formatDateOnly(run.created_at)}
                        </div>
                      </td>
                      <td className="tabular-nums">{formatNaira(run.total_allocated_kobo)}</td>
                      <td>
                        <StatusBadge status={run.status} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>

        <section className="card" aria-labelledby="recent-activity-heading">
          <div className="card-header">
            <div>
              <h2 id="recent-activity-heading" className="card-title">
                Recent Activity
              </h2>
              <p className="card-subtitle">Latest pay-ins, savings moves, and transfers</p>
            </div>
            <Link to="/history" className="btn btn-ghost btn-sm">
              History <ArrowRight size={14} aria-hidden="true" />
            </Link>
          </div>

          {txns.length === 0 ? (
            <div className="empty-state">
              <h3>No activity yet</h3>
              <p>Your incoming salary pay-ins and outgoing beneficiary transfers will show up here.</p>
            </div>
          ) : (
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>Description</th>
                    <th>Amount</th>
                    <th>Status</th>
                  </tr>
                </thead>
                <tbody>
                  {txns.map((t) => (
                    <tr key={`${t.type}-${t.id}`}>
                      <td>
                        <strong>{t.title}</strong>
                        <div style={{ fontSize: "0.78rem", color: "var(--ink-500)" }}>
                          {formatDateTime(t.created_at)}
                        </div>
                      </td>
                      <td
                        className="tabular-nums"
                        style={{
                          fontWeight: 600,
                          color: t.direction === "credit" ? "var(--emerald-700)" : "var(--ink-900)",
                        }}
                      >
                        {t.direction === "credit" ? "+" : t.direction === "debit" ? "-" : ""}
                        {formatNaira(t.amount_kobo)}
                      </td>
                      <td>
                        <StatusBadge status={t.status} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      </div>
    </>
  );
}
