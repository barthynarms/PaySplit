import { useState } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import {
  ArrowLeftRight,
  LayoutDashboard,
  LogOut,
  Menu,
  Settings,
  ShieldCheck,
  SlidersHorizontal,
  Users,
  X,
} from "lucide-react";
import { useAuth } from "../context/AuthContext";
import { NotificationBell } from "./NotificationBell";
import { StatusBadge } from "./StatusBadge";

const NAV_ITEMS = [
  { to: "/", label: "Dashboard", icon: LayoutDashboard, end: true },
  { to: "/rules", label: "Split Rules", icon: SlidersHorizontal },
  { to: "/beneficiaries", label: "Beneficiaries", icon: Users },
  { to: "/history", label: "History & Statements", icon: ArrowLeftRight },
  { to: "/kyc", label: "Verification & Account", icon: ShieldCheck },
  { to: "/settings", label: "Settings", icon: Settings },
];

const TITLES: Record<string, string> = {
  "/": "Dashboard",
  "/rules": "Split Rule Builder",
  "/beneficiaries": "Beneficiaries",
  "/history": "History, Receipts & Statements",
  "/kyc": "KYC Verification & Account Setup",
  "/settings": "Settings",
};

export function Layout() {
  const { profile, signOut } = useAuth();
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const location = useLocation();
  const pageTitle = TITLES[location.pathname] ?? "PaySplit";

  return (
    <div className="app-shell">
      <a className="skip-link" href="#main-content">
        Skip to main content
      </a>

      <aside className={`sidebar ${sidebarOpen ? "open" : ""}`} aria-label="Main navigation">
        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
          <NavLink to="/" className="brand-mark" onClick={() => setSidebarOpen(false)}>
            <span className="brand-badge" aria-hidden="true">
              PS
            </span>
            <span>PaySplit</span>
          </NavLink>
          {sidebarOpen && (
            <button
              type="button"
              className="btn btn-ghost btn-sm mobile-menu-btn"
              style={{ color: "#ffffff", marginBottom: "1.2rem" }}
              aria-label="Close navigation menu"
              onClick={() => setSidebarOpen(false)}
            >
              <X size={20} />
            </button>
          )}
        </div>

        <nav className="nav-list">
          {NAV_ITEMS.map(({ to, label, icon: Icon, end }) => (
            <NavLink
              key={to}
              to={to}
              end={end}
              className={({ isActive }) => `nav-link ${isActive ? "active" : ""}`}
              onClick={() => setSidebarOpen(false)}
            >
              <Icon size={18} aria-hidden="true" />
              <span>{label}</span>
            </NavLink>
          ))}
        </nav>

        <div className="sidebar-footer">
          <div style={{ padding: "0 0.75rem 0.75rem", fontSize: "0.82rem", color: "#94a3b8" }}>
            <div style={{ color: "#ffffff", fontWeight: 600, overflow: "hidden", textOverflow: "ellipsis" }}>
              {profile?.full_name || "PaySplit Member"}
            </div>
            <div style={{ overflow: "hidden", textOverflow: "ellipsis" }}>{profile?.email}</div>
          </div>
          <button
            type="button"
            className="nav-link"
            style={{ width: "100%", border: "none", background: "transparent", cursor: "pointer" }}
            onClick={() => void signOut()}
          >
            <LogOut size={18} aria-hidden="true" />
            <span>Sign out</span>
          </button>
        </div>
      </aside>

      <div className="main-column">
        <header className="topbar">
          <div style={{ display: "flex", alignItems: "center", gap: "0.75rem" }}>
            <button
              type="button"
              className="btn btn-secondary btn-sm mobile-menu-btn"
              aria-label="Open navigation menu"
              onClick={() => setSidebarOpen(true)}
            >
              <Menu size={18} />
            </button>
            <h1 className="topbar-title">{pageTitle}</h1>
          </div>

          <div className="topbar-actions">
            {profile && <StatusBadge status={profile.kyc_status} />}
            <NotificationBell />
          </div>
        </header>

        <main id="main-content" className="content-area">
          {profile && profile.kyc_status !== "verified" && location.pathname !== "/kyc" && (
            <div className="alert alert-warning" role="status">
              <div>
                <strong>Identity verification required to disburse money.</strong>{" "}
                You can add beneficiaries and build split rules now, then complete NIN/BVN + liveness verification before running payouts.
              </div>
              <NavLink to="/kyc" className="btn btn-primary btn-sm" style={{ flexShrink: 0 }}>
                Verify Identity
              </NavLink>
            </div>
          )}
          <Outlet />
        </main>
      </div>
    </div>
  );
}
