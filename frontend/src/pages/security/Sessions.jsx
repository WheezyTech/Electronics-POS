import { useCallback, useEffect, useState } from "react";
import { Monitor, ShieldCheck } from "lucide-react";
import api from "../../api/axios";

export default function Sessions() {
  const [sessions, setSessions] = useState([]);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);

  const loadSessions = useCallback(async () => {
    setError("");
    try {
      const response = await api.get("/auth/sessions/");
      setSessions(response.data);
    } catch (requestError) {
      setError(
        requestError.response?.data?.detail ||
        "Active sessions could not be loaded."
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    Promise.resolve().then(loadSessions);
  }, [loadSessions]);

  const revokeSession = async (sessionId) => {
    setBusy(true);
    setError("");
    try {
      await api.post(`/auth/sessions/${sessionId}/revoke/`);
      await loadSessions();
    } catch (requestError) {
      setError(
        requestError.response?.data?.detail ||
        "The session could not be revoked."
      );
    } finally {
      setBusy(false);
    }
  };

  const revokeOthers = async () => {
    setBusy(true);
    setError("");
    try {
      await api.post("/auth/sessions/", { action: "revoke-others" });
      await loadSessions();
    } catch (requestError) {
      setError(
        requestError.response?.data?.detail ||
        "Other sessions could not be revoked."
      );
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-6 p-4 md:p-6">
      <header className="flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          <ShieldCheck className="text-blue-700" size={28} />
          <div>
            <h1 className="text-2xl font-bold text-slate-900">Your sessions</h1>
            <p className="text-sm text-slate-600">Review devices signed in to your account.</p>
          </div>
        </div>
        <button
          type="button"
          disabled={busy}
          onClick={revokeOthers}
          className="rounded-lg border border-red-200 px-4 py-2 text-sm font-medium text-red-700 hover:bg-red-50 disabled:opacity-60"
        >
          Revoke other sessions
        </button>
      </header>

      {error && <p role="alert" className="rounded-lg bg-red-50 p-3 text-sm text-red-700">{error}</p>}
      {loading ? (
        <p className="text-sm text-slate-500">Loading sessions...</p>
      ) : sessions.length ? (
        <section className="divide-y rounded-xl border bg-white shadow-sm">
          {sessions.map((session) => (
            <article key={session.id} className="flex flex-wrap items-center justify-between gap-4 p-5">
              <div className="flex items-start gap-3">
                <Monitor className="mt-1 text-slate-500" size={20} />
                <div>
                  <p className="font-semibold text-slate-900">
                    {session.device_name} <span className="font-normal text-slate-500">({session.device_platform})</span>
                    {session.is_current && <span className="ml-2 rounded-full bg-green-100 px-2 py-0.5 text-xs text-green-800">This device</span>}
                  </p>
                  <p className="mt-1 text-sm text-slate-500">
                    Last active {new Date(session.last_seen_at).toLocaleString()}
                    {session.ip_address ? ` · ${session.ip_address}` : ""}
                  </p>
                  <p className="text-xs text-slate-400">
                    Expires {new Date(session.expires_at).toLocaleString()}
                  </p>
                </div>
              </div>
              {session.is_active && (
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => revokeSession(session.id)}
                  className="rounded-lg border border-slate-300 px-3 py-2 text-sm hover:bg-slate-50 disabled:opacity-60"
                >
                  Revoke
                </button>
              )}
            </article>
          ))}
        </section>
      ) : (
        <p className="rounded-xl border bg-white p-5 text-sm text-slate-500">No sessions found.</p>
      )}
    </div>
  );
}
