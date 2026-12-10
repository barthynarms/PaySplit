import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { ArrowDown, ArrowUp, Calculator, CheckCircle2, Plus, Trash2 } from "lucide-react";
import { api } from "../api/client";
import type { Beneficiary, SplitPreview, SplitRule } from "../types/api";
import {
  formatNaira,
  formatPercentFromBp,
  parseNairaToKobo,
  parsePercentToBp,
} from "../utils/money";

interface DraftItem {
  key: string;
  destination: "beneficiary" | "savings";
  beneficiary_id: string;
  kind: "fixed" | "percent";
  valueInput: string;
}

function makeDraftItem(beneficiaries: Beneficiary[]): DraftItem {
  return {
    key: Math.random().toString(36).slice(2),
    destination: beneficiaries.length > 0 ? "beneficiary" : "savings",
    beneficiary_id: beneficiaries[0]?.id ?? "",
    kind: "percent",
    valueInput: "10",
  };
}

export function RuleBuilderPage() {
  const [rules, setRules] = useState<SplitRule[]>([]);
  const [beneficiaries, setBeneficiaries] = useState<Beneficiary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [editingRuleId, setEditingRuleId] = useState<string | null>(null);
  const [ruleName, setRuleName] = useState("Monthly Salary Split");
  const [cycleDay, setCycleDay] = useState(25);
  const [active, setActive] = useState(true);
  const [items, setItems] = useState<DraftItem[]>([]);

  const [sampleSalary, setSampleSalary] = useState("600000");
  const [preview, setPreview] = useState<SplitPreview | null>(null);
  const [previewError, setPreviewError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [saveMessage, setSaveMessage] = useState<{ kind: "success" | "error"; text: string } | null>(
    null
  );

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [rulesRes, benRes] = await Promise.all([api.listSplitRules(), api.listBeneficiaries()]);
      setRules(rulesRes.split_rules);
      setBeneficiaries(benRes.beneficiaries);
      setItems((prev) => (prev.length === 0 ? [makeDraftItem(benRes.beneficiaries)] : prev));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load split rules");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  function loadRuleIntoForm(rule: SplitRule) {
    setEditingRuleId(rule.id);
    setRuleName(rule.name);
    setCycleDay(rule.cycle_day);
    setActive(rule.active);
    setItems(
      rule.items.map((item) => ({
        key: item.id || Math.random().toString(36).slice(2),
        destination: item.destination,
        beneficiary_id: item.beneficiary_id ?? "",
        kind: item.kind,
        valueInput:
          item.kind === "fixed"
            ? String((item.amount_kobo ?? 0) / 100)
            : String((item.basis_points ?? 0) / 100),
      }))
    );
    setPreview(null);
    setSaveMessage(null);
  }

  function resetForm() {
    setEditingRuleId(null);
    setRuleName("Monthly Salary Split");
    setCycleDay(25);
    setActive(true);
    setItems([makeDraftItem(beneficiaries)]);
    setPreview(null);
    setSaveMessage(null);
  }

  function buildPayloadItems() {
    return items.map((item, idx) => {
      if (item.destination === "beneficiary" && !item.beneficiary_id) {
        throw new Error(`Row ${idx + 1}: select a beneficiary or switch destination to Savings Wallet.`);
      }
      if (item.kind === "fixed") {
        const kobo = parseNairaToKobo(item.valueInput);
        if (kobo === null) {
          throw new Error(`Row ${idx + 1}: enter a valid positive Naira amount.`);
        }
        return {
          position: idx + 1,
          destination: item.destination,
          beneficiary_id: item.destination === "beneficiary" ? item.beneficiary_id : null,
          kind: "fixed" as const,
          amount_kobo: kobo,
          basis_points: null,
        };
      }
      const bp = parsePercentToBp(item.valueInput);
      if (bp === null) {
        throw new Error(`Row ${idx + 1}: enter a percentage between 0.01% and 100%.`);
      }
      return {
        position: idx + 1,
        destination: item.destination,
        beneficiary_id: item.destination === "beneficiary" ? item.beneficiary_id : null,
        kind: "percent" as const,
        amount_kobo: null,
        basis_points: bp,
      };
    });
  }

  async function handlePreview() {
    setPreviewError(null);
    const amountKobo = parseNairaToKobo(sampleSalary);
    if (amountKobo === null) {
      setPreviewError("Enter a valid sample salary amount in Naira.");
      return;
    }
    try {
      const payloadItems = buildPayloadItems();
      const res = await api.previewSplitRule({ amount_kobo: amountKobo, items: payloadItems });
      setPreview(res);
    } catch (err) {
      setPreview(null);
      setPreviewError(err instanceof Error ? err.message : "Could not preview split");
    }
  }

  async function handleSave(e: FormEvent) {
    e.preventDefault();
    setSaveMessage(null);
    setSaving(true);
    try {
      const payloadItems = buildPayloadItems();
      if (editingRuleId) {
        await api.updateSplitRule(editingRuleId, {
          name: ruleName.trim(),
          cycle_day: cycleDay,
          active,
          items: payloadItems,
        });
        setSaveMessage({ kind: "success", text: "Split rule updated." });
      } else {
        await api.createSplitRule({
          name: ruleName.trim(),
          cycle_day: cycleDay,
          active,
          items: payloadItems,
        });
        setSaveMessage({ kind: "success", text: "Split rule created." });
      }
      resetForm();
      await load();
    } catch (err) {
      setSaveMessage({
        kind: "error",
        text: err instanceof Error ? err.message : "Could not save split rule",
      });
    } finally {
      setSaving(false);
    }
  }

  function moveItem(index: number, delta: -1 | 1) {
    const target = index + delta;
    if (target < 0 || target >= items.length) return;
    setItems((prev) => {
      const copy = [...prev];
      const [moved] = copy.splice(index, 1);
      copy.splice(target, 0, moved);
      return copy;
    });
  }

  async function toggleRuleActive(rule: SplitRule) {
    try {
      await api.patchSplitRule(rule.id, { active: !rule.active });
      await load();
    } catch (err) {
      setSaveMessage({
        kind: "error",
        text: err instanceof Error ? err.message : "Failed to update rule status",
      });
    }
  }

  async function deleteRule(id: string) {
    try {
      await api.deleteSplitRule(id);
      if (editingRuleId === id) resetForm();
      await load();
    } catch (err) {
      setSaveMessage({
        kind: "error",
        text: err instanceof Error ? err.message : "Could not delete rule",
      });
    }
  }

  const benById = Object.fromEntries(beneficiaries.map((b) => [b.id, b]));

  return (
    <div className="form-grid" style={{ gap: "1.5rem" }}>
      {beneficiaries.length === 0 && (
        <div className="alert alert-info">
          <span>
            You don’t have any beneficiaries yet. You can still build a Savings-only rule or add recipients first.
          </span>
          <Link to="/beneficiaries" className="btn btn-secondary btn-sm">
            Add Beneficiaries
          </Link>
        </div>
      )}

      <div className="grid-2">
        <section className="card" aria-labelledby="builder-heading">
          <div className="card-header">
            <div>
              <h2 id="builder-heading" className="card-title">
                {editingRuleId ? "Edit Split Rule" : "Create Split Rule"}
              </h2>
              <p className="card-subtitle">
                Combine fixed Naira amounts and percentages (up to 100%). Unallocated funds remain in your collection account.
              </p>
            </div>
            {editingRuleId && (
              <button type="button" className="btn btn-ghost btn-sm" onClick={resetForm}>
                Cancel Edit
              </button>
            )}
          </div>

          <form onSubmit={handleSave} className="form-grid">
            {saveMessage && (
              <div
                className={`alert ${saveMessage.kind === "error" ? "alert-error" : "alert-success"}`}
                role="alert"
              >
                <span>{saveMessage.text}</span>
              </div>
            )}

            <div className="grid-2">
              <div className="field">
                <label htmlFor="rule-name">Rule Name</label>
                <input
                  id="rule-name"
                  className="input"
                  required
                  value={ruleName}
                  onChange={(e) => setRuleName(e.target.value)}
                />
              </div>
              <div className="field">
                <label htmlFor="rule-cycle-day">Pay Cycle Day (1–28)</label>
                <input
                  id="rule-cycle-day"
                  className="input tabular-nums"
                  type="number"
                  min={1}
                  max={28}
                  required
                  value={cycleDay}
                  onChange={(e) => setCycleDay(Number(e.target.value))}
                />
              </div>
            </div>

            <label style={{ display: "flex", alignItems: "center", gap: "0.5rem", fontSize: "0.9rem", fontWeight: 600 }}>
              <input
                type="checkbox"
                checked={active}
                onChange={(e) => setActive(e.target.checked)}
              />
              Set as active split rule
            </label>

            <div style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                <strong style={{ fontSize: "0.9rem" }}>Allocations ({items.length})</strong>
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  onClick={() => setItems((prev) => [...prev, makeDraftItem(beneficiaries)])}
                >
                  <Plus size={14} aria-hidden="true" />
                  Add Destination
                </button>
              </div>

              {items.map((item, idx) => (
                <div
                  key={item.key}
                  style={{
                    border: "1px solid var(--border)",
                    borderRadius: "var(--radius-sm)",
                    padding: "0.85rem",
                    background: "var(--bg-muted)",
                    display: "grid",
                    gap: "0.65rem",
                  }}
                >
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                    <span style={{ fontSize: "0.8rem", fontWeight: 700, color: "var(--ink-500)" }}>
                      Item #{idx + 1}
                    </span>
                    <div style={{ display: "flex", gap: "0.25rem" }}>
                      <button
                        type="button"
                        className="btn btn-ghost btn-sm"
                        aria-label={`Move item ${idx + 1} up`}
                        disabled={idx === 0}
                        onClick={() => moveItem(idx, -1)}
                      >
                        <ArrowUp size={14} />
                      </button>
                      <button
                        type="button"
                        className="btn btn-ghost btn-sm"
                        aria-label={`Move item ${idx + 1} down`}
                        disabled={idx === items.length - 1}
                        onClick={() => moveItem(idx, 1)}
                      >
                        <ArrowDown size={14} />
                      </button>
                      <button
                        type="button"
                        className="btn btn-danger btn-sm"
                        aria-label={`Remove item ${idx + 1}`}
                        disabled={items.length === 1}
                        onClick={() => setItems((prev) => prev.filter((x) => x.key !== item.key))}
                      >
                        <Trash2 size={14} />
                      </button>
                    </div>
                  </div>

                  <div className="grid-2">
                    <div className="field">
                      <label htmlFor={`dest-${item.key}`}>Destination</label>
                      <select
                        id={`dest-${item.key}`}
                        className="select"
                        value={item.destination}
                        onChange={(e) => {
                          const dest = e.target.value as "beneficiary" | "savings";
                          setItems((prev) =>
                            prev.map((x) =>
                              x.key === item.key
                                ? {
                                    ...x,
                                    destination: dest,
                                    beneficiary_id:
                                      dest === "beneficiary"
                                        ? x.beneficiary_id || beneficiaries[0]?.id || ""
                                        : "",
                                  }
                                : x
                            )
                          );
                        }}
                      >
                        <option value="savings">Savings Wallet</option>
                        <option value="beneficiary" disabled={beneficiaries.length === 0}>
                          Beneficiary Transfer
                        </option>
                      </select>
                    </div>

                    {item.destination === "beneficiary" && (
                      <div className="field">
                        <label htmlFor={`ben-${item.key}`}>Beneficiary</label>
                        <select
                          id={`ben-${item.key}`}
                          className="select"
                          value={item.beneficiary_id}
                          onChange={(e) =>
                            setItems((prev) =>
                              prev.map((x) =>
                                x.key === item.key ? { ...x, beneficiary_id: e.target.value } : x
                              )
                            )
                          }
                        >
                          {beneficiaries.map((b) => (
                            <option key={b.id} value={b.id}>
                              {b.name} ({b.account_number})
                            </option>
                          ))}
                        </select>
                      </div>
                    )}
                  </div>

                  <div className="grid-2">
                    <div className="field">
                      <label htmlFor={`kind-${item.key}`}>Rule Type</label>
                      <select
                        id={`kind-${item.key}`}
                        className="select"
                        value={item.kind}
                        onChange={(e) => {
                          const kind = e.target.value as "fixed" | "percent";
                          setItems((prev) =>
                            prev.map((x) => (x.key === item.key ? { ...x, kind } : x))
                          );
                        }}
                      >
                        <option value="percent">Percentage (%)</option>
                        <option value="fixed">Fixed Amount (₦)</option>
                      </select>
                    </div>

                    <div className="field">
                      <label htmlFor={`val-${item.key}`}>
                        {item.kind === "fixed" ? "Amount (NGN)" : "Percentage (%)"}
                      </label>
                      <input
                        id={`val-${item.key}`}
                        className="input tabular-nums"
                        required
                        placeholder={item.kind === "fixed" ? "100000" : "10"}
                        value={item.valueInput}
                        onChange={(e) =>
                          setItems((prev) =>
                            prev.map((x) =>
                              x.key === item.key ? { ...x, valueInput: e.target.value } : x
                            )
                          )
                        }
                      />
                    </div>
                  </div>
                </div>
              ))}
            </div>

            <button type="submit" className="btn btn-primary" disabled={saving}>
              <CheckCircle2 size={16} aria-hidden="true" />
              {saving ? "Saving…" : editingRuleId ? "Update Split Rule" : "Save Split Rule"}
            </button>
          </form>
        </section>

        <div className="form-grid">
          <section className="card" aria-labelledby="simulator-heading">
            <div className="card-header">
              <div>
                <h2 id="simulator-heading" className="card-title">
                  Live Split Simulator
                </h2>
                <p className="card-subtitle">
                  Test your draft allocations against any sample salary before saving.
                </p>
              </div>
            </div>

            <div style={{ display: "flex", gap: "0.65rem", alignItems: "flex-end", marginBottom: "1rem" }}>
              <div className="field" style={{ flex: 1 }}>
                <label htmlFor="sim-salary">Sample Salary (₦)</label>
                <input
                  id="sim-salary"
                  className="input tabular-nums"
                  value={sampleSalary}
                  onChange={(e) => setSampleSalary(e.target.value)}
                />
              </div>
              <button type="button" className="btn btn-secondary" onClick={() => void handlePreview()}>
                <Calculator size={15} aria-hidden="true" />
                Preview
              </button>
            </div>

            {previewError && (
              <div className="alert alert-error" role="alert">
                <span>{previewError}</span>
              </div>
            )}

            {preview && (
              <div className="table-wrap">
                <table className="table">
                  <thead>
                    <tr>
                      <th>Destination</th>
                      <th>Amount</th>
                    </tr>
                  </thead>
                  <tbody>
                    {preview.allocations.map((a) => (
                      <tr key={a.item_id}>
                        <td>
                          {a.destination === "savings"
                            ? "Savings Wallet"
                            : (a.beneficiary_id && benById[a.beneficiary_id]?.name) || "Beneficiary"}
                        </td>
                        <td className="tabular-nums">
                          <strong>{formatNaira(a.amount_kobo)}</strong>
                        </td>
                      </tr>
                    ))}
                    <tr>
                      <td style={{ color: "var(--ink-500)" }}>Unallocated Remainder</td>
                      <td className="tabular-nums">{formatNaira(preview.unallocated_kobo)}</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            )}
          </section>

          <section className="card" aria-labelledby="saved-rules-heading">
            <div className="card-header">
              <div>
                <h2 id="saved-rules-heading" className="card-title">
                  Saved Rules ({rules.length})
                </h2>
              </div>
            </div>

            {loading ? (
              <div className="skeleton" style={{ height: "140px" }} />
            ) : error ? (
              <div className="alert alert-error">{error}</div>
            ) : rules.length === 0 ? (
              <div className="empty-state">
                <h3>No saved rules yet</h3>
                <p>Create your first split rule to automate pay-day routing.</p>
              </div>
            ) : (
              <div className="form-grid">
                {rules.map((rule) => (
                  <div
                    key={rule.id}
                    style={{
                      border: "1px solid var(--border)",
                      borderRadius: "var(--radius-sm)",
                      padding: "1rem",
                    }}
                  >
                    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "0.5rem" }}>
                      <div>
                        <strong>{rule.name}</strong>
                        <span style={{ marginLeft: "0.5rem" }} className={`badge ${rule.active ? "badge-success" : "badge-neutral"}`}>
                          {rule.active ? "Active" : "Inactive"}
                        </span>
                        <div style={{ fontSize: "0.82rem", color: "var(--ink-500)" }}>
                          Runs on day {rule.cycle_day} of each month • {rule.items.length} allocations
                        </div>
                      </div>

                      <div style={{ display: "flex", gap: "0.4rem", flexWrap: "wrap" }}>
                        <button
                          type="button"
                          className="btn btn-secondary btn-sm"
                          onClick={() => void toggleRuleActive(rule)}
                        >
                          {rule.active ? "Pause" : "Activate"}
                        </button>
                        <button
                          type="button"
                          className="btn btn-secondary btn-sm"
                          onClick={() => loadRuleIntoForm(rule)}
                        >
                          Edit
                        </button>
                        <button
                          type="button"
                          className="btn btn-danger btn-sm"
                          aria-label={`Delete rule ${rule.name}`}
                          onClick={() => void deleteRule(rule.id)}
                        >
                          Delete
                        </button>
                      </div>
                    </div>

                    <ul style={{ margin: "0.65rem 0 0", paddingLeft: "1.1rem", fontSize: "0.86rem", color: "var(--ink-700)" }}>
                      {rule.items.map((it, i) => (
                        <li key={it.id || i}>
                          {it.destination === "savings" ? "Savings Wallet" : it.beneficiary_name || "Beneficiary"}:{" "}
                          <strong>
                            {it.kind === "fixed"
                              ? formatNaira(it.amount_kobo ?? 0)
                              : formatPercentFromBp(it.basis_points ?? 0)}
                          </strong>
                        </li>
                      ))}
                    </ul>
                  </div>
                ))}
              </div>
            )}
          </section>
        </div>
      </div>
    </div>
  );
}
