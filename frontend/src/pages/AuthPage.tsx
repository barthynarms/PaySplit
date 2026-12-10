import { useState, type FormEvent } from "react";
import { Navigate } from "react-router-dom";
import { useAuth } from "../context/AuthContext";
import { isSupabaseConfigured, supabase } from "../lib/supabase";

export function AuthPage({ mode }: { mode: "login" | "signup" }) {
  const { session } = useAuth();
  const [isSignup, setIsSignup] = useState(mode === "signup");
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  if (session) {
    return <Navigate to="/" replace />;
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!supabase) {
      setError("Supabase environment variables are not configured in frontend/.env.local.");
      return;
    }
    setError(null);
    setMessage(null);
    setSubmitting(true);
    try {
      if (isSignup) {
        const { data, error: signUpErr } = await supabase.auth.signUp({
          email: email.trim(),
          password,
          options: {
            data: { full_name: fullName.trim() },
          },
        });
        if (signUpErr) throw signUpErr;
        if (!data.session) {
          setMessage("Account created! Check your email inbox to confirm your address, then sign in.");
        }
      } else {
        const { error: signInErr } = await supabase.auth.signInWithPassword({
          email: email.trim(),
          password,
        });
        if (signInErr) throw signInErr;
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Authentication failed");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="auth-page">
      <div className="auth-card">
        <div style={{ display: "flex", alignItems: "center", gap: "0.7rem", marginBottom: "1.25rem" }}>
          <span className="brand-badge" aria-hidden="true">
            PS
          </span>
          <div>
            <h1 style={{ margin: 0, fontSize: "1.35rem", color: "var(--navy-900)" }}>PaySplit</h1>
            <p style={{ margin: 0, fontSize: "0.86rem", color: "var(--ink-500)" }}>
              Automatic salary routing & savings
            </p>
          </div>
        </div>

        {!isSupabaseConfigured && (
          <div className="alert alert-warning" style={{ marginBottom: "1rem" }}>
            <div>
              <strong>Setup required:</strong> Copy <code>frontend/.env.example</code> to{" "}
              <code>frontend/.env.local</code> and add <code>VITE_SUPABASE_URL</code> and{" "}
              <code>VITE_SUPABASE_ANON_KEY</code>.
            </div>
          </div>
        )}

        {error && (
          <div className="alert alert-error" role="alert" style={{ marginBottom: "1rem" }}>
            <span>{error}</span>
          </div>
        )}
        {message && (
          <div className="alert alert-success" role="status" style={{ marginBottom: "1rem" }}>
            <span>{message}</span>
          </div>
        )}

        <form onSubmit={handleSubmit} className="form-grid">
          {isSignup && (
            <div className="field">
              <label htmlFor="auth-name">Full Name</label>
              <input
                id="auth-name"
                className="input"
                type="text"
                required
                placeholder="Adaeze Obi"
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
              />
            </div>
          )}

          <div className="field">
            <label htmlFor="auth-email">Email Address</label>
            <input
              id="auth-email"
              className="input"
              type="email"
              required
              autoComplete="email"
              placeholder="ada@example.com"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
            />
          </div>

          <div className="field">
            <label htmlFor="auth-password">Password</label>
            <input
              id="auth-password"
              className="input"
              type="password"
              required
              minLength={6}
              autoComplete={isSignup ? "new-password" : "current-password"}
              placeholder="••••••••"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          </div>

          <button type="submit" className="btn btn-primary" disabled={submitting}>
            {submitting ? "Please wait…" : isSignup ? "Create PaySplit Account" : "Sign In"}
          </button>
        </form>

        <div style={{ marginTop: "1.25rem", textAlign: "center", fontSize: "0.88rem", color: "var(--ink-500)" }}>
          {isSignup ? "Already have an account?" : "New to PaySplit?"}{" "}
          <button
            type="button"
            className="btn btn-ghost btn-sm"
            style={{ color: "var(--brand-indigo)", padding: "0.2rem 0.4rem" }}
            onClick={() => {
              setIsSignup(!isSignup);
              setError(null);
              setMessage(null);
            }}
          >
            {isSignup ? "Sign in" : "Create an account"}
          </button>
        </div>
      </div>
    </div>
  );
}
