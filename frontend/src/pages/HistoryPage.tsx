import { useCallback, useEffect, useState } from "react";
import { ChevronDown, ChevronUp, Download, FileText, RefreshCw, RotateCw, X } from "lucide-react";
import { api } from "../api/client";
import { StatusBadge } from "../components/StatusBadge";
import { useAuth } from "../context/AuthContext";
import type {
  SplitRun,
  StatementData,
  TransactionDetail,
  TransactionItem,
  TransactionType,
} from "../types/api";
import { formatDateOnly, formatDateTime, formatNaira } from "../utils/money";
import { downloadReceiptPdf, downloadStatementPdf } from "../utils/pdf";

type Tab = "transactions" | "runs" | "statements";

export function HistoryPage() {
  const { profile } = useAuth();
  const [tab, setTab] = useState<Tab>("transactions");

  // Transactions state
  const [txns, setTxns] = useState<TransactionItem[]>([]);
  const [txnLoading, setTxnLoading] = useState(true);
  const [txnError, setTxnError] = useState<string | null>(null);
  const [filterType, setFilterType] = useState<TransactionType | "">("");
  const [filterStatus, setFilterStatus] = useState("");
  const [selectedDetail, setSelectedDetail] = useState<TransactionDetail | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);

  // Split runs state
  const [runs, setRuns] = useState<SplitRun[]>([]);
  const [runsLoading, setRunsLoading] = useState(false);
  const [expandedRun, setExpandedRun] = useState<Record<string, SplitRun>>({});
  const [retryingId, setRetryingId] = useState<string | null>(null);
  const [runActionMsg, setRunActionMsg] = useState<string | null>(null);

  // Statements state
  const todayStr = new Date().toISOString().slice(0, 10);
  const thirtyDaysAgo = new Date(Date.now() - 30 * 86400_000).toISOString().slice(0, 10);
  const [fromDate, setFromDate] = useState(thirtyDaysAgo);
  const [toDate, setToDate] = useState(todayStr);
  const [statement, setStatement] = useState<StatementData | null>(null);
  const [stmtLoading, setStmtLoading] = useState(false);
  const [stmtError, setStmtError] = useState<string | null>(null);

  const loadTransactions = useCallback(async () => {
    setTxnLoading(true);
    setTxnError(null);
    try {
      const res = await api.listTransactions({
        type: filterType,
        status: filterStatus || undefined,
        limit: 100,
      });
      setTxns(res.transactions);
    } catch (err) {
      setTxnError(err instanceof Error ? err.message : "Failed to load transactions");
    } finally {
      setTxnLoading(false);
    }
  }, [filterType, filterStatus]);

  const loadRuns = useCallback(async () => {
    setRunsLoading(true);
    try {
      const res = await api.listSplitRuns();
      setRuns(res.runs);
    } finally {
      setRunsLoading(false);
    }
  }, []);

  const loadStatement = useCallback(async () => {
    setStmtLoading(true);
    setStmtError(null);
    try {
      const res = await api.getStatement(fromDate, toDate);
      setStatement(res);
    } catch (err) {
      setStmtError(err instanceof Error ? err.message : "Failed to load statement");
    } finally {
      setStmtLoading(false);
    }
  }, [fromDate, toDate]);

  useEffect(() => {
    void loadTransactions();
  }, [loadTransactions]);

  useEffect(() => {
    if (tab === "runs") void loadRuns();
    if (tab === "statements") void loadStatement();
  }, [tab, loadRuns, loadStatement]);

  async function openDetail(item: TransactionItem) {
    setDetailLoading(true);
    try {
      const detail = await api.getTransactionDetail(item.type, item.id);
      setSelectedDetail(detail);
    } catch (err) {
      setTxnError(err instanceof Error ? err.message : "Could not load transaction detail");
    } finally {
      setDetailLoading(false);
    }
  }

  async function toggleRunExpand(runId: string) {
    if (expandedRun[runId]) {
      setExpandedRun((prev) => {
        const next = { ...prev };
        delete next[runId];
        return next;
      });
      return;
    }
    const detail = await api.getSplitRun(runId);
    setExpandedRun((prev) => ({ ...prev, [runId]: detail }));
  }

  async function handleRetry(transferId: string, runId: string) {
    setRetryingId(transferId);
    setRunActionMsg(null);
    try {
      const updated = await api.retryTransfer(transferId);
      setRunActionMsg(`Transfer retry status: ${updated.status}`);
      const refreshedRun = await api.getSplitRun(runId);
      setExpandedRun((prev) => ({ ...prev, [runId]: refreshedRun }));
      await loadRuns();
    } catch (err) {
      setRunActionMsg(err instanceof Error ? err.message : "Retry failed");
    } finally {
      setRetryingId(null);
    }
  }

  return (
    <div className="form-grid">
      <div style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap" }} role="tablist" aria-label="History sections">
        <button
          type="button"
          role="tab"
          aria-selected={tab === "transactions"}
          className={`btn ${tab === "transactions" ? "btn-primary" : "btn-secondary"}`}
          onClick={() => setTab("transactions")}
        >
          Transactions & Receipts
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={tab === "runs"}
          className={`btn ${tab === "runs" ? "btn-primary" : "btn-secondary"}`}
          onClick={() => setTab("runs")}
        >
          Split Runs & Transfers
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={tab === "statements"}
          className={`btn ${tab === "statements" ? "btn-primary" : "btn-secondary"}`}
          onClick={() => setTab("statements")}
        >
          Statements (PDF / CSV)
        </button>
      </div>

      {tab === "transactions" && (
        <section className="card" aria-labelledby="txn-heading">
          <div className="card-header" style={{ flexWrap: "wrap" }}>
            <div>
              <h2 id="txn-heading" className="card-title">
                Transaction History
              </h2>
              <p className="card-subtitle">Click any transaction to inspect ledger entries and download a receipt.</p>
            </div>
            <div style={{ display: "flex", gap: "0.6rem", flexWrap: "wrap" }}>
              <select
                aria-label="Filter by transaction type"
                className="select"
                style={{ width: "auto" }}
                value={filterType}
                onChange={(e) => setFilterType(e.target.value as TransactionType | "")}
              >
                <option value="">All Types</option>
                <option value="payin">Salary Pay-ins</option>
                <option value="transfer">Beneficiary Transfers</option>
                <option value="savings_move">Savings Moves</option>
              </select>
              <select
                aria-label="Filter by status"
                className="select"
                style={{ width: "auto" }}
                value={filterStatus}
                onChange={(e) => setFilterStatus(e.target.value)}
              >
                <option value="">All Statuses</option>
                <option value="completed">Completed</option>
                <option value="success">Success</option>
                <option value="processing">Processing</option>
                <option value="pending">Pending</option>
                <option value="failed">Failed</option>
              </select>
            </div>
          </div>

          {txnLoading ? (
            <div className="skeleton" style={{ height: "180px" }} />
          ) : txnError ? (
            <div className="alert alert-error" role="alert">
              <span>{txnError}</span>
              <button type="button" className="btn btn-secondary btn-sm" onClick={() => void loadTransactions()}>
                <RefreshCw size={14} /> Retry
              </button>
            </div>
          ) : txns.length === 0 ? (
            <div className="empty-state">
              <h3>No transactions match your filters</h3>
              <p>Try clearing filters or receive a pay-in into your collection account.</p>
            </div>
          ) : (
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>Date</th>
                    <th>Description</th>
                    <th>Counterparty</th>
                    <th>Amount</th>
                    <th>Status</th>
                    <th style={{ textAlign: "right" }}>Receipt</th>
                  </tr>
                </thead>
                <tbody>
                  {txns.map((t) => (
                    <tr key={`${t.type}-${t.id}`}>
                      <td style={{ whiteSpace: "nowrap" }}>{formatDateTime(t.created_at)}</td>
                      <td>
                        <strong>{t.title}</strong>
                        <div style={{ fontSize: "0.78rem", color: "var(--ink-500)" }}>{t.reference}</div>
                      </td>
                      <td>{t.counterparty}</td>
                      <td className="tabular-nums">
                        <strong>{formatNaira(t.amount_kobo)}</strong>
                      </td>
                      <td>
                        <StatusBadge status={t.status} />
                      </td>
                      <td style={{ textAlign: "right" }}>
                        <button
                          type="button"
                          className="btn btn-secondary btn-sm"
                          disabled={detailLoading}
                          onClick={() => void openDetail(t)}
                        >
                          <FileText size={14} aria-hidden="true" />
                          Details
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}

      {tab === "runs" && (
        <section className="card" aria-labelledby="runs-heading">
          <div className="card-header">
            <div>
              <h2 id="runs-heading" className="card-title">
                Split Executions
              </h2>
              <p className="card-subtitle">Inspect each pay-cycle run and retry failed transfers safely.</p>
            </div>
          </div>

          {runActionMsg && (
            <div className="alert alert-info" style={{ marginBottom: "1rem" }}>
              <span>{runActionMsg}</span>
            </div>
          )}

          {runsLoading ? (
            <div className="skeleton" style={{ height: "160px" }} />
          ) : runs.length === 0 ? (
            <div className="empty-state">
              <h3>No split runs yet</h3>
              <p>Split executions appear here when triggered automatically on pay-day or manually from the dashboard.</p>
            </div>
          ) : (
            <div className="form-grid">
              {runs.map((run) => {
                const details = expandedRun[run.id];
                return (
                  <div
                    key={run.id}
                    style={{ border: "1px solid var(--border)", borderRadius: "var(--radius-sm)", padding: "1rem" }}
                  >
                    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: "0.75rem" }}>
                      <div>
                        <strong>
                          Cycle {run.cycle_key} — {run.rule_name || "Split Rule"}
                        </strong>
                        <div style={{ fontSize: "0.84rem", color: "var(--ink-500)" }}>
                          Trigger: {run.trigger} • Input: {formatNaira(run.input_kobo)} • Allocated:{" "}
                          {formatNaira(run.total_allocated_kobo)} • {formatDateTime(run.created_at)}
                        </div>
                      </div>
                      <div style={{ display: "flex", alignItems: "center", gap: "0.5rem" }}>
                        <StatusBadge status={run.status} />
                        <button
                          type="button"
                          className="btn btn-secondary btn-sm"
                          onClick={() => void toggleRunExpand(run.id)}
                        >
                          {details ? <ChevronUp size={14} /> : <ChevronDown size={14} />}
                          {details ? "Hide" : "Inspect"}
                        </button>
                      </div>
                    </div>

                    {details && (
                      <div style={{ marginTop: "0.9rem", paddingTop: "0.9rem", borderTop: "1px solid var(--border)" }}>
                        {details.savings_moves && details.savings_moves.length > 0 && (
                          <div style={{ marginBottom: "0.75rem" }}>
                            <strong style={{ fontSize: "0.85rem" }}>Savings Moves</strong>
                            <ul style={{ margin: "0.35rem 0", paddingLeft: "1.1rem", fontSize: "0.86rem" }}>
                              {details.savings_moves.map((m) => (
                                <li key={m.id}>
                                  Moved <strong className="tabular-nums">{formatNaira(m.amount_kobo)}</strong> to Savings Wallet
                                </li>
                              ))}
                            </ul>
                          </div>
                        )}

                        {details.transfers && details.transfers.length > 0 && (
                          <div className="table-wrap">
                            <table className="table">
                              <thead>
                                <tr>
                                  <th>Recipient</th>
                                  <th>Amount</th>
                                  <th>Attempts</th>
                                  <th>Status</th>
                                  <th style={{ textAlign: "right" }}>Action</th>
                                </tr>
                              </thead>
                              <tbody>
                                {details.transfers.map((tr) => (
                                  <tr key={tr.id}>
                                    <td>
                                      <strong>{tr.beneficiary_name || "Beneficiary"}</strong>
                                      <div style={{ fontSize: "0.78rem", color: "var(--ink-500)" }}>
                                        {tr.account_number} • {tr.failure_reason || tr.provider_transfer_code || tr.id}
                                      </div>
                                    </td>
                                    <td className="tabular-nums">{formatNaira(tr.amount_kobo)}</td>
                                    <td>{tr.attempts}</td>
                                    <td>
                                      <StatusBadge status={tr.status} />
                                    </td>
                                    <td style={{ textAlign: "right" }}>
                                      {(tr.status === "failed" || tr.status === "pending") && (
                                        <button
                                          type="button"
                                          className="btn btn-primary btn-sm"
                                          disabled={retryingId === tr.id}
                                          onClick={() => void handleRetry(tr.id, run.id)}
                                        >
                                          <RotateCw size={13} aria-hidden="true" />
                                          {retryingId === tr.id ? "Retrying…" : "Retry"}
                                        </button>
                                      )}
                                    </td>
                                  </tr>
                                ))}
                              </tbody>
                            </table>
                          </div>
                        )}
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </section>
      )}

      {tab === "statements" && (
        <section className="card" aria-labelledby="stmt-heading">
          <div className="card-header" style={{ flexWrap: "wrap" }}>
            <div>
              <h2 id="stmt-heading" className="card-title">
                Account Statements
              </h2>
              <p className="card-subtitle">Download an auditable CSV or PDF statement for any date range.</p>
            </div>
            <div style={{ display: "flex", gap: "0.6rem", flexWrap: "wrap", alignItems: "flex-end" }}>
              <div className="field">
                <label htmlFor="stmt-from">From</label>
                <input
                  id="stmt-from"
                  type="date"
                  className="input"
                  value={fromDate}
                  onChange={(e) => setFromDate(e.target.value)}
                />
              </div>
              <div className="field">
                <label htmlFor="stmt-to">To</label>
                <input
                  id="stmt-to"
                  type="date"
                  className="input"
                  value={toDate}
                  onChange={(e) => setToDate(e.target.value)}
                />
              </div>
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() => void api.downloadStatementCsv(fromDate, toDate)}
              >
                <Download size={15} aria-hidden="true" />
                Export CSV
              </button>
              <button
                type="button"
                className="btn btn-primary"
                disabled={!statement}
                onClick={() => statement && downloadStatementPdf(statement, profile?.email || "")}
              >
                <Download size={15} aria-hidden="true" />
                Download PDF
              </button>
            </div>
          </div>

          {stmtLoading ? (
            <div className="skeleton" style={{ height: "160px" }} />
          ) : stmtError ? (
            <div className="alert alert-error">{stmtError}</div>
          ) : statement ? (
            <>
              <div className="grid-3" style={{ marginBottom: "1rem" }}>
                <div className="card" style={{ background: "var(--bg-muted)" }}>
                  <span className="metric-label">Total Pay-ins</span>
                  <p className="metric-value tabular-nums" style={{ fontSize: "1.25rem" }}>
                    {formatNaira(statement.summary.total_payins_kobo)}
                  </p>
                </div>
                <div className="card" style={{ background: "var(--bg-muted)" }}>
                  <span className="metric-label">Total Transferred</span>
                  <p className="metric-value tabular-nums" style={{ fontSize: "1.25rem" }}>
                    {formatNaira(statement.summary.total_transfers_kobo)}
                  </p>
                </div>
                <div className="card" style={{ background: "var(--bg-muted)" }}>
                  <span className="metric-label">Total Saved</span>
                  <p className="metric-value tabular-nums" style={{ fontSize: "1.25rem", color: "var(--emerald-700)" }}>
                    {formatNaira(statement.summary.total_saved_kobo)}
                  </p>
                </div>
              </div>

              {statement.entries.length === 0 ? (
                <div className="empty-state">
                  <p>No statement entries between {formatDateOnly(fromDate)} and {formatDateOnly(toDate)}.</p>
                </div>
              ) : (
                <div className="table-wrap">
                  <table className="table">
                    <thead>
                      <tr>
                        <th>Date</th>
                        <th>Title</th>
                        <th>Reference</th>
                        <th>Amount</th>
                        <th>Status</th>
                      </tr>
                    </thead>
                    <tbody>
                      {statement.entries.map((entry) => (
                        <tr key={`${entry.type}-${entry.id}`}>
                          <td>{formatDateOnly(entry.created_at)}</td>
                          <td>{entry.title}</td>
                          <td style={{ fontSize: "0.82rem", color: "var(--ink-500)" }}>{entry.reference}</td>
                          <td className="tabular-nums">{formatNaira(entry.amount_kobo)}</td>
                          <td>
                            <StatusBadge status={entry.status} />
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </>
          ) : null}
        </section>
      )}

      {selectedDetail && (
        <div
          className="modal-backdrop"
          role="dialog"
          aria-modal="true"
          aria-labelledby="detail-modal-title"
        >
          <div className="modal-panel">
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "1rem" }}>
              <h2 id="detail-modal-title" className="card-title">
                Transaction Detail
              </h2>
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                aria-label="Close detail dialog"
                onClick={() => setSelectedDetail(null)}
              >
                <X size={18} />
              </button>
            </div>

            <div style={{ marginBottom: "1rem" }}>
              <div style={{ fontSize: "0.86rem", color: "var(--ink-500)" }}>{selectedDetail.title}</div>
              <div className="metric-value tabular-nums">{formatNaira(selectedDetail.amount_kobo)}</div>
              <StatusBadge status={selectedDetail.status} />
            </div>

            <div className="table-wrap" style={{ marginBottom: "1rem" }}>
              <table className="table">
                <tbody>
                  <tr>
                    <th>Reference</th>
                    <td>{selectedDetail.reference}</td>
                  </tr>
                  <tr>
                    <th>Counterparty</th>
                    <td>{selectedDetail.counterparty}</td>
                  </tr>
                  <tr>
                    <th>Date</th>
                    <td>{formatDateTime(selectedDetail.created_at)}</td>
                  </tr>
                  {selectedDetail.failure_reason && (
                    <tr>
                      <th>Reason</th>
                      <td style={{ color: "var(--red-700)" }}>{selectedDetail.failure_reason}</td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>

            {selectedDetail.ledger_entries.length > 0 && (
              <div style={{ marginBottom: "1.25rem" }}>
                <strong style={{ fontSize: "0.86rem", color: "var(--navy-900)" }}>
                  Double-Entry Ledger Audit
                </strong>
                <div className="table-wrap">
                  <table className="table">
                    <thead>
                      <tr>
                        <th>Kind</th>
                        <th>Account</th>
                        <th>Amount</th>
                      </tr>
                    </thead>
                    <tbody>
                      {selectedDetail.ledger_entries.map((le, idx) => (
                        <tr key={idx}>
                          <td>{le.kind}</td>
                          <td>{le.account_type}</td>
                          <td className="tabular-nums">{formatNaira(le.amount_kobo)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}

            <div style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap" }}>
              <button
                type="button"
                className="btn btn-primary btn-sm"
                onClick={() => downloadReceiptPdf(selectedDetail)}
              >
                <Download size={14} aria-hidden="true" />
                Download PDF Receipt
              </button>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => void api.downloadReceipt(selectedDetail.type, selectedDetail.id, "html")}
              >
                HTML Receipt
              </button>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => void api.downloadReceipt(selectedDetail.type, selectedDetail.id, "txt")}
              >
                TXT Receipt
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
