import { useCallback, useEffect, useState, type FormEvent } from "react";
import { CheckCircle2, Plus, Trash2, UserCheck } from "lucide-react";
import { api } from "../api/client";
import type { Bank, Beneficiary } from "../types/api";

export function BeneficiariesPage() {
  const [beneficiaries, setBeneficiaries] = useState<Beneficiary[]>([]);
  const [banks, setBanks] = useState<Bank[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [name, setName] = useState("");
  const [bankCode, setBankCode] = useState("");
  const [accountNumber, setAccountNumber] = useState("");
  const [resolvedName, setResolvedName] = useState("");
  const [resolving, setResolving] = useState(false);
  const [saving, setSaving] = useState(false);
  const [formMsg, setFormMsg] = useState<{ kind: "error" | "success"; text: string } | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [benRes, bankRes] = await Promise.all([
        api.listBeneficiaries(),
        api.listBanks().catch(() => ({ banks: [] as Bank[] })),
      ]);
      setBeneficiaries(benRes.beneficiaries);
      setBanks(bankRes.banks);
      if (bankRes.banks.length > 0 && !bankCode) {
        setBankCode(bankRes.banks[0].code);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load beneficiaries");
    } finally {
      setLoading(false);
    }
  }, [bankCode]);

  useEffect(() => {
    void load();
  }, [load]);

  async function handleResolve() {
    if (!bankCode || !/^\d{10}$/.test(accountNumber)) {
      setFormMsg({ kind: "error", text: "Select a bank and enter a 10-digit account number." });
      return;
    }
    setResolving(true);
    setFormMsg(null);
    try {
      const res = await api.resolveBankAccount({ bank_code: bankCode, account_number: accountNumber });
      setResolvedName(res.account_name || "");
      if (!name && res.account_name) {
        setName(res.account_name);
      }
    } catch (err) {
      setFormMsg({
        kind: "error",
        text: err instanceof Error ? err.message : "Could not resolve account name",
      });
    } finally {
      setResolving(false);
    }
  }

  async function handleCreate(e: FormEvent) {
    e.preventDefault();
    if (!/^\d{10}$/.test(accountNumber)) {
      setFormMsg({ kind: "error", text: "Account number must be 10 digits." });
      return;
    }
    setSaving(true);
    setFormMsg(null);
    try {
      await api.createBeneficiary({
        name: name.trim(),
        bank_code: bankCode.trim(),
        account_number: accountNumber.trim(),
        account_name: resolvedName.trim() || undefined,
      });
      setName("");
      setAccountNumber("");
      setResolvedName("");
      setFormMsg({ kind: "success", text: "Beneficiary added and verified with Paystack." });
      await load();
    } catch (err) {
      setFormMsg({
        kind: "error",
        text: err instanceof Error ? err.message : "Could not add beneficiary",
      });
    } finally {
      setSaving(false);
    }
  }

  async function handleDelete(id: string) {
    setFormMsg(null);
    try {
      await api.deleteBeneficiary(id);
      setBeneficiaries((prev) => prev.filter((b) => b.id !== id));
    } catch (err) {
      setFormMsg({
        kind: "error",
        text: err instanceof Error ? err.message : "Could not delete beneficiary",
      });
    }
  }

  return (
    <div className="grid-2">
      <section className="card" aria-labelledby="add-ben-heading">
        <div className="card-header">
          <div>
            <h2 id="add-ben-heading" className="card-title">
              Add Beneficiary
            </h2>
            <p className="card-subtitle">
              Add family, landlords, or accounts you route salary portions to.
            </p>
          </div>
        </div>

        <form onSubmit={handleCreate} className="form-grid">
          {formMsg && (
            <div className={`alert ${formMsg.kind === "error" ? "alert-error" : "alert-success"}`} role="alert">
              <span>{formMsg.text}</span>
            </div>
          )}

          <div className="field">
            <label htmlFor="ben-bank">Bank</label>
            {banks.length > 0 ? (
              <select
                id="ben-bank"
                className="select"
                required
                value={bankCode}
                onChange={(e) => {
                  setBankCode(e.target.value);
                  setResolvedName("");
                }}
              >
                {banks.map((b) => (
                  <option key={b.code} value={b.code}>
                    {b.name} ({b.code})
                  </option>
                ))}
              </select>
            ) : (
              <input
                id="ben-bank"
                className="input"
                required
                placeholder="Bank code e.g. 058"
                value={bankCode}
                onChange={(e) => setBankCode(e.target.value)}
              />
            )}
          </div>

          <div className="field">
            <label htmlFor="ben-acct">Account Number (10 digits)</label>
            <div style={{ display: "flex", gap: "0.5rem" }}>
              <input
                id="ben-acct"
                className="input tabular-nums"
                required
                maxLength={10}
                inputMode="numeric"
                placeholder="0123456789"
                value={accountNumber}
                onChange={(e) => {
                  setAccountNumber(e.target.value.replace(/\D/g, ""));
                  setResolvedName("");
                }}
              />
              <button
                type="button"
                className="btn btn-secondary"
                disabled={resolving || accountNumber.length !== 10}
                onClick={handleResolve}
              >
                <UserCheck size={15} aria-hidden="true" />
                {resolving ? "Checking…" : "Resolve"}
              </button>
            </div>
            {resolvedName && (
              <span className="field-hint" style={{ color: "var(--emerald-700)", fontWeight: 600 }}>
                <CheckCircle2 size={13} style={{ verticalAlign: "middle" }} aria-hidden="true" /> Verified:{" "}
                {resolvedName}
              </span>
            )}
          </div>

          <div className="field">
            <label htmlFor="ben-name">Display Label / Name</label>
            <input
              id="ben-name"
              className="input"
              required
              placeholder="e.g. Mother, Brother, Rent"
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
          </div>

          <button type="submit" className="btn btn-primary" disabled={saving}>
            <Plus size={16} aria-hidden="true" />
            {saving ? "Adding Beneficiary…" : "Add Beneficiary"}
          </button>
        </form>
      </section>

      <section className="card" aria-labelledby="ben-list-heading">
        <div className="card-header">
          <div>
            <h2 id="ben-list-heading" className="card-title">
              Saved Beneficiaries ({beneficiaries.length})
            </h2>
            <p className="card-subtitle">Verified Paystack transfer recipients</p>
          </div>
        </div>

        {loading ? (
          <div className="skeleton" style={{ height: "160px" }} />
        ) : error ? (
          <div className="alert alert-error">{error}</div>
        ) : beneficiaries.length === 0 ? (
          <div className="empty-state">
            <h3>No beneficiaries yet</h3>
            <p>Add your first recipient on the left to include them in a split rule.</p>
          </div>
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>Recipient</th>
                  <th>Account</th>
                  <th style={{ textAlign: "right" }}>Action</th>
                </tr>
              </thead>
              <tbody>
                {beneficiaries.map((b) => (
                  <tr key={b.id}>
                    <td>
                      <strong>{b.name}</strong>
                      {b.account_name && (
                        <div style={{ fontSize: "0.78rem", color: "var(--ink-500)" }}>{b.account_name}</div>
                      )}
                    </td>
                    <td className="tabular-nums">
                      {b.account_number}
                      <div style={{ fontSize: "0.78rem", color: "var(--ink-500)" }}>Bank {b.bank_code}</div>
                    </td>
                    <td style={{ textAlign: "right" }}>
                      <button
                        type="button"
                        className="btn btn-danger btn-sm"
                        aria-label={`Delete beneficiary ${b.name}`}
                        onClick={() => void handleDelete(b.id)}
                      >
                        <Trash2 size={14} aria-hidden="true" />
                        Remove
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
