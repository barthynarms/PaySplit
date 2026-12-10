import { useEffect, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { Bell, LogOut, Save, ShieldCheck } from "lucide-react";
import { api } from "../api/client";
import { StatusBadge } from "../components/StatusBadge";
import { useAuth } from "../context/AuthContext";
import type { AccountInfo } from "../types/api";
import { formatNaira } from "../utils/money";

export function SettingsPage() {
  const { profile, refreshProfile, signOut } = useAuth();
  const [fullName, setFullName] = useState(profile?.full_name || "");
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<{ kind: "success" | "error"; text: string } | null>(null);
  const [accounts, setAccounts] = useState<AccountInfo[]>([]);

  useEffect(() => {
    setFullName(profile?.full_name || "");
  }, [profile]);

  useEffect(() => {
    api
      .getAccounts()
      .then((res) => setAccounts(res.accounts))
      .catch(() => {});
  }, []);

  async function handleProfileSave(e: FormEvent) {
    e.preventDefault();
    if (!fullName.trim()) return;
    setSaving(true);
    setMessage(null);
    try {
      await api.updateMe(fullName.trim());
      await refreshProfile();
      setMessage({ kind: "success", text: "Profile updated." });
    } catch (err) {
      setMessage({
        kind: "error",
        text: err instanceof Error ? err.message : "Could not update profile",
      });
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="grid-2">
      <section className="card" aria-labelledby="profile-heading">
        <div className="card-header">
          <div>
            <h2 id="profile-heading" className="card-title">
              Profile & Security
            </h2>
            <p className="card-subtitle">Manage your display name and review your verification status.</p>
          </div>
          {profile && <StatusBadge status={profile.kyc_status} />}
        </div>

        <form onSubmit={handleProfileSave} className="form-grid">
          {message && (
            <div className={`alert ${message.kind === "error" ? "alert-error" : "alert-success"}`} role="status">
              <span>{message.text}</span>
            </div>
          )}

          <div className="field">
            <label htmlFor="settings-email">Email Address</label>
            <input id="settings-email" className="input" value={profile?.email || ""} disabled />
          </div>

          <div className="field">
            <label htmlFor="settings-name">Full Name</label>
            <input
              id="settings-name"
              className="input"
              required
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
            />
          </div>

          <div style={{ display: "flex", gap: "0.75rem", flexWrap: "wrap" }}>
            <button type="submit" className="btn btn-primary" disabled={saving}>
              <Save size={15} aria-hidden="true" />
              {saving ? "Saving…" : "Save Changes"}
            </button>
            <Link to="/kyc" className="btn btn-secondary">
              <ShieldCheck size={15} aria-hidden="true" />
              KYC & Account Setup
            </Link>
          </div>
        </form>
      </section>

      <div className="form-grid">
        <section className="card" aria-labelledby="accounts-summary-heading">
          <div className="card-header">
            <div>
              <h2 id="accounts-summary-heading" className="card-title">
                Linked PaySplit Accounts
              </h2>
            </div>
          </div>

          {accounts.length === 0 ? (
            <p style={{ color: "var(--ink-500)", fontSize: "0.9rem" }}>
              No collection or savings accounts provisioned yet. Complete KYC verification to create them.
            </p>
          ) : (
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>Account</th>
                    <th>Details</th>
                    <th>Balance</th>
                  </tr>
                </thead>
                <tbody>
                  {accounts.map((acc) => (
                    <tr key={acc.type}>
                      <td style={{ textTransform: "capitalize" }}>
                        <strong>{acc.type}</strong>
                      </td>
                      <td>
                        {acc.account_number
                          ? `${acc.bank_name || "Dedicated Bank"} • ${acc.account_number}`
                          : "Internal Savings Ledger"}
                      </td>
                      <td className="tabular-nums">
                        <strong>{formatNaira(acc.balance_kobo)}</strong>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>

        <section className="card" aria-labelledby="alerts-heading">
          <div className="card-header">
            <div>
              <h2 id="alerts-heading" className="card-title">
                Notifications & Session
              </h2>
            </div>
            <Bell size={18} color="var(--brand-indigo)" aria-hidden="true" />
          </div>
          <p style={{ margin: "0 0 1rem", fontSize: "0.9rem", color: "var(--ink-700)" }}>
            In-app notifications (top bell) and email alerts are automatically triggered on identity verification, incoming salary pay-ins, completed splits, and failed transfers.
          </p>
          <button type="button" className="btn btn-danger" onClick={() => void signOut()}>
            <LogOut size={15} aria-hidden="true" />
            Sign Out
          </button>
        </section>
      </div>
    </div>
  );
}
