import { useCallback, useEffect, useRef, useState } from "react";
import { Bell, CheckCheck } from "lucide-react";
import { api } from "../api/client";
import type { AppNotification } from "../types/api";
import { formatDateTime } from "../utils/money";

export function NotificationBell() {
  const [open, setOpen] = useState(false);
  const [items, setItems] = useState<AppNotification[]>([]);
  const [unread, setUnread] = useState(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const containerRef = useRef<HTMLDivElement>(null);

  const load = useCallback(async () => {
    try {
      setLoading(true);
      setError(null);
      const res = await api.listNotifications();
      setItems(res.notifications);
      setUnread(res.unread_count);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load notifications");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
    const timer = window.setInterval(() => void load(), 30_000);
    return () => window.clearInterval(timer);
  }, [load]);

  useEffect(() => {
    function handleOutside(e: MouseEvent) {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    }
    if (open) document.addEventListener("mousedown", handleOutside);
    return () => document.removeEventListener("mousedown", handleOutside);
  }, [open]);

  async function markOne(id: string) {
    try {
      const updated = await api.markNotificationRead(id);
      setItems((prev) => prev.map((n) => (n.id === id ? updated : n)));
      setUnread((c) => Math.max(0, c - 1));
    } catch {
      // ignore transient error
    }
  }

  async function markAll() {
    try {
      await api.markAllNotificationsRead();
      setItems((prev) => prev.map((n) => ({ ...n, read: true })));
      setUnread(0);
    } catch {
      // ignore
    }
  }

  return (
    <div className="notif-wrapper" ref={containerRef}>
      <button
        type="button"
        className="notif-bell"
        aria-label={`Notifications${unread > 0 ? `, ${unread} unread` : ""}`}
        aria-expanded={open}
        onClick={() => {
          const next = !open;
          setOpen(next);
          if (next) void load();
        }}
      >
        <Bell size={18} aria-hidden="true" />
        {unread > 0 && <span className="notif-count">{unread > 9 ? "9+" : unread}</span>}
      </button>

      {open && (
        <div className="notif-popover" role="region" aria-label="Notifications">
          <div
            style={{
              padding: "0.75rem 1rem",
              borderBottom: "1px solid var(--border)",
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
            }}
          >
            <strong style={{ fontSize: "0.92rem" }}>Notifications</strong>
            {unread > 0 && (
              <button type="button" className="btn btn-ghost btn-sm" onClick={markAll}>
                <CheckCheck size={14} aria-hidden="true" />
                Mark all read
              </button>
            )}
          </div>

          <div className="notif-list">
            {loading && items.length === 0 && (
              <div style={{ padding: "1rem", color: "var(--ink-500)", fontSize: "0.88rem" }}>
                Loading notifications…
              </div>
            )}
            {error && (
              <div style={{ padding: "1rem", color: "var(--red-700)", fontSize: "0.88rem" }}>
                {error}
              </div>
            )}
            {!loading && !error && items.length === 0 && (
              <div style={{ padding: "1.5rem 1rem", textAlign: "center", color: "var(--ink-500)", fontSize: "0.88rem" }}>
                No notifications yet. You’ll see alerts here and by email when pay-ins arrive, splits complete, or transfers fail.
              </div>
            )}
            {items.map((n) => (
              <div key={n.id} className={`notif-item ${n.read ? "" : "unread"}`}>
                <div style={{ display: "flex", justifyContent: "space-between", gap: "0.5rem" }}>
                  <strong style={{ fontSize: "0.88rem", color: "var(--navy-900)" }}>{n.title}</strong>
                  {!n.read && (
                    <button
                      type="button"
                      className="btn btn-ghost btn-sm"
                      style={{ padding: "0.1rem 0.45rem", fontSize: "0.75rem" }}
                      onClick={() => markOne(n.id)}
                    >
                      Mark read
                    </button>
                  )}
                </div>
                <span style={{ fontSize: "0.84rem", color: "var(--ink-700)" }}>{n.body}</span>
                <span style={{ fontSize: "0.75rem", color: "var(--ink-500)" }}>
                  {formatDateTime(n.created_at)}
                </span>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
