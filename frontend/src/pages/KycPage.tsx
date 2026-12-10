import { useEffect, useRef, useState, type ChangeEvent, type FormEvent } from "react";
import { Camera, CheckCircle2, ShieldCheck, Upload } from "lucide-react";
import { api } from "../api/client";
import { StatusBadge } from "../components/StatusBadge";
import { useAuth } from "../context/AuthContext";
import type { AccountInfo } from "../types/api";
import { formatNaira } from "../utils/money";

export function KycPage() {
  const { profile, refreshProfile } = useAuth();
  const [idType, setIdType] = useState<"NIN" | "BVN">("NIN");
  const [idNumber, setIdNumber] = useState("");
  const [selfieDataUri, setSelfieDataUri] = useState("");
  const [cameraActive, setCameraActive] = useState(false);
  const videoRef = useRef<HTMLVideoElement>(null);
  const streamRef = useRef<MediaStream | null>(null);

  const [kycLoading, setKycLoading] = useState(false);
  const [kycResult, setKycResult] = useState<{ status: string; liveness_passed: boolean; face_match: boolean | null } | null>(null);
  const [kycError, setKycError] = useState<string | null>(null);

  const [accounts, setAccounts] = useState<AccountInfo[]>([]);
  const [accLoading, setAccLoading] = useState(true);
  const [firstName, setFirstName] = useState("");
  const [lastName, setLastName] = useState("");
  const [phone, setPhone] = useState("+234");
  const [setupLoading, setSetupLoading] = useState(false);
  const [setupError, setSetupError] = useState<string | null>(null);

  useEffect(() => {
    api
      .getAccounts()
      .then((res) => setAccounts(res.accounts))
      .catch(() => {})
      .finally(() => setAccLoading(false));

    return () => {
      streamRef.current?.getTracks().forEach((t) => t.stop());
    };
  }, []);

  async function startCamera() {
    setKycError(null);
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "user" } });
      streamRef.current = stream;
      setCameraActive(true);
      window.setTimeout(() => {
        if (videoRef.current) {
          videoRef.current.srcObject = stream;
        }
      }, 50);
    } catch {
      setKycError("Could not access webcam. You can upload a selfie image file instead.");
    }
  }

  function captureSelfie() {
    if (!videoRef.current) return;
    const canvas = document.createElement("canvas");
    canvas.width = videoRef.current.videoWidth || 480;
    canvas.height = videoRef.current.videoHeight || 360;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    ctx.drawImage(videoRef.current, 0, 0, canvas.width, canvas.height);
    setSelfieDataUri(canvas.toDataURL("image/jpeg", 0.85));
    streamRef.current?.getTracks().forEach((t) => t.stop());
    setCameraActive(false);
  }

  function handleFileUpload(e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => {
      if (typeof reader.result === "string") {
        setSelfieDataUri(reader.result);
      }
    };
    reader.readAsDataURL(file);
  }

  async function handleKycSubmit(e: FormEvent) {
    e.preventDefault();
    if (!/^\d{11}$/.test(idNumber.trim())) {
      setKycError("Enter a valid 11-digit NIN or BVN.");
      return;
    }
    if (!selfieDataUri) {
      setKycError("Capture a liveness selfie or upload a clear selfie image first.");
      return;
    }
    setKycError(null);
    setKycLoading(true);
    try {
      const res = await api.verifyKyc({
        id_type: idType,
        id_number: idNumber.trim(),
        selfie_image: selfieDataUri,
      });
      setKycResult(res);
      await refreshProfile();
    } catch (err) {
      setKycError(err instanceof Error ? err.message : "KYC verification failed");
    } finally {
      setKycLoading(false);
    }
  }

  async function handleAccountSetup(e: FormEvent) {
    e.preventDefault();
    setSetupError(null);
    setSetupLoading(true);
    try {
      const res = await api.setupAccounts({
        first_name: firstName.trim(),
        last_name: lastName.trim(),
        phone: phone.trim(),
      });
      setAccounts(res.accounts);
    } catch (err) {
      setSetupError(err instanceof Error ? err.message : "Account setup failed");
    } finally {
      setSetupLoading(false);
    }
  }

  const collection = accounts.find((a) => a.type === "collection");
  const savings = accounts.find((a) => a.type === "savings");

  return (
    <div className="grid-2">
      <section className="card" aria-labelledby="kyc-heading">
        <div className="card-header">
          <div>
            <h2 id="kyc-heading" className="card-title">
              1. Identity Verification (Dojah KYC)
            </h2>
            <p className="card-subtitle">
              Verify your Nigerian NIN or BVN with a live selfie check. Full ID numbers and selfies are never stored.
            </p>
          </div>
          {profile && <StatusBadge status={profile.kyc_status} />}
        </div>

        {profile?.kyc_status === "verified" ? (
          <div className="alert alert-success">
            <div style={{ display: "flex", alignItems: "center", gap: "0.5rem" }}>
              <CheckCircle2 size={18} aria-hidden="true" />
              <span>Your identity is verified. You can receive salary pay-ins and run automated splits.</span>
            </div>
          </div>
        ) : (
          <form onSubmit={handleKycSubmit} className="form-grid">
            {kycError && (
              <div className="alert alert-error" role="alert">
                <span>{kycError}</span>
              </div>
            )}
            {kycResult && kycResult.status !== "verified" && (
              <div className="alert alert-warning" role="status">
                <span>
                  Verification failed (Liveness: {kycResult.liveness_passed ? "Passed" : "Failed"}, Face match:{" "}
                  {kycResult.face_match === null ? "Not run" : kycResult.face_match ? "Matched" : "Did not match"}).
                </span>
              </div>
            )}

            <div className="field">
              <label htmlFor="kyc-id-type">ID Type</label>
              <select
                id="kyc-id-type"
                className="select"
                value={idType}
                onChange={(e) => setIdType(e.target.value as "NIN" | "BVN")}
              >
                <option value="NIN">NIN (National Identification Number)</option>
                <option value="BVN">BVN (Bank Verification Number)</option>
              </select>
            </div>

            <div className="field">
              <label htmlFor="kyc-id-number">11-Digit {idType}</label>
              <input
                id="kyc-id-number"
                className="input tabular-nums"
                type="text"
                inputMode="numeric"
                maxLength={11}
                required
                placeholder="12345678901"
                value={idNumber}
                onChange={(e) => setIdNumber(e.target.value.replace(/\D/g, ""))}
              />
            </div>

            <div className="field">
              <label htmlFor="kyc-selfie-file">Liveness Selfie</label>
              <div style={{ display: "flex", gap: "0.6rem", flexWrap: "wrap" }}>
                <button type="button" className="btn btn-secondary btn-sm" onClick={startCamera}>
                  <Camera size={15} aria-hidden="true" />
                  Use Webcam
                </button>
                <label className="btn btn-secondary btn-sm" style={{ cursor: "pointer" }}>
                  <Upload size={15} aria-hidden="true" />
                  Upload Image
                  <input
                    id="kyc-selfie-file"
                    type="file"
                    accept="image/*"
                    style={{ display: "none" }}
                    onChange={handleFileUpload}
                  />
                </label>
              </div>

              {cameraActive && (
                <div style={{ marginTop: "0.65rem" }}>
                  <video
                    ref={videoRef}
                    autoPlay
                    playsInline
                    muted
                    style={{ width: "100%", borderRadius: "var(--radius-sm)", background: "#0f172a" }}
                  />
                  <button
                    type="button"
                    className="btn btn-emerald btn-sm"
                    style={{ marginTop: "0.5rem" }}
                    onClick={captureSelfie}
                  >
                    Capture Selfie
                  </button>
                </div>
              )}

              {selfieDataUri && !cameraActive && (
                <div style={{ marginTop: "0.65rem", display: "flex", alignItems: "center", gap: "0.75rem" }}>
                  <img
                    src={selfieDataUri}
                    alt="Captured selfie preview"
                    style={{ width: "76px", height: "76px", objectFit: "cover", borderRadius: "var(--radius-sm)" }}
                  />
                  <span className="field-hint">Selfie ready for liveness & face match check.</span>
                </div>
              )}
            </div>

            <button type="submit" className="btn btn-primary" disabled={kycLoading}>
              <ShieldCheck size={16} aria-hidden="true" />
              {kycLoading ? "Verifying with Dojah…" : "Submit Verification"}
            </button>
          </form>
        )}
      </section>

      <section className="card" aria-labelledby="account-setup-heading">
        <div className="card-header">
          <div>
            <h2 id="account-setup-heading" className="card-title">
              2. Dedicated Collection Account & Savings Wallet
            </h2>
            <p className="card-subtitle">
              Provision your Paystack dedicated virtual account to receive salary pay-ins.
            </p>
          </div>
        </div>

        {accLoading ? (
          <div className="skeleton" style={{ height: "120px" }} />
        ) : collection?.account_number ? (
          <div className="form-grid">
            <div className="alert alert-success">
              <div>
                <strong>Collection Account Active</strong>
                <div style={{ marginTop: "0.35rem" }}>
                  Bank: <strong>{collection.bank_name || "Paystack Test Bank"}</strong> • Account:{" "}
                  <strong className="tabular-nums">{collection.account_number}</strong>
                </div>
                <div style={{ marginTop: "0.2rem" }}>
                  Collection Balance: <strong className="tabular-nums">{formatNaira(collection.balance_kobo)}</strong>
                </div>
              </div>
            </div>
            {savings && (
              <div className="alert alert-info">
                <div>
                  <strong>Savings Wallet Active</strong> — Balance:{" "}
                  <strong className="tabular-nums">{formatNaira(savings.balance_kobo)}</strong>
                </div>
              </div>
            )}
          </div>
        ) : profile?.kyc_status !== "verified" ? (
          <div className="empty-state">
            <p>Complete Step 1 (Identity Verification) first to generate your dedicated collection account.</p>
          </div>
        ) : (
          <form onSubmit={handleAccountSetup} className="form-grid">
            {setupError && (
              <div className="alert alert-error" role="alert">
                <span>{setupError}</span>
              </div>
            )}
            <div className="field">
              <label htmlFor="setup-first">First Name</label>
              <input
                id="setup-first"
                className="input"
                required
                value={firstName}
                onChange={(e) => setFirstName(e.target.value)}
                placeholder="Ada"
              />
            </div>
            <div className="field">
              <label htmlFor="setup-last">Last Name</label>
              <input
                id="setup-last"
                className="input"
                required
                value={lastName}
                onChange={(e) => setLastName(e.target.value)}
                placeholder="Obi"
              />
            </div>
            <div className="field">
              <label htmlFor="setup-phone">Phone Number</label>
              <input
                id="setup-phone"
                className="input tabular-nums"
                required
                pattern="^\+?\d{10,15}$"
                value={phone}
                onChange={(e) => setPhone(e.target.value)}
                placeholder="+2348100000000"
              />
            </div>
            <button type="submit" className="btn btn-emerald" disabled={setupLoading}>
              {setupLoading ? "Provisioning Account…" : "Create Collection Account & Wallet"}
            </button>
          </form>
        )}
      </section>
    </div>
  );
}
