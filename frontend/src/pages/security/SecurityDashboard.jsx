import { useCallback, useEffect, useState } from "react";
import { RefreshCw, ShieldAlert } from "lucide-react";
import api from "../../api/axios";

const initialSummary = {
  events_24h: 0,
  failed_logins_24h: 0,
  access_denied_24h: 0,
  suspicious_ips: [],
};

export default function SecurityDashboard() {
  const [data, setData] = useState({ summary: initialSummary, events: [] });
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);

  const loadEvents = useCallback(async () => {
    setError("");
    try {
      const response = await api.get("/auth/security/events/");
      setData(response.data);
    } catch (requestError) {
      setError(
        requestError.response?.data?.detail ||
        "Security events could not be loaded."
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    Promise.resolve().then(loadEvents);
    const timer = window.setInterval(loadEvents, 30000);
    return () => window.clearInterval(timer);
  }, [loadEvents]);

  const metrics = [
    ["Events (24 hours)", data.summary.events_24h],
    ["Failed sign-ins", data.summary.failed_logins_24h],
    ["Denied requests", data.summary.access_denied_24h],
  ];

  return (
    <div className="space-y-6 p-4 md:p-6">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <ShieldAlert className="text-blue-700" size={28} />
          <div>
            <h1 className="text-2xl font-bold text-slate-900">Security</h1>
            <p className="text-sm text-slate-600">Recent authentication and access activity.</p>
          </div>
        </div>
        <button
          type="button"
          onClick={loadEvents}
          disabled={loading}
          className="flex items-center gap-2 rounded-lg border px-3 py-2 text-sm hover:bg-slate-50 disabled:opacity-60"
        >
          <RefreshCw size={16} />
          Refresh
        </button>
      </header>

      {error && <p role="alert" className="rounded-lg bg-red-50 p-3 text-sm text-red-700">{error}</p>}

      <section className="grid gap-4 sm:grid-cols-3">
        {metrics.map(([label, value]) => (
          <article key={label} className="rounded-xl border bg-white p-5 shadow-sm">
            <p className="text-sm text-slate-500">{label}</p>
            <p className="mt-2 text-3xl font-semibold text-slate-900">{value}</p>
          </article>
        ))}
      </section>

      <section className="rounded-xl border bg-white p-5 shadow-sm">
        <h2 className="text-lg font-semibold">Repeated activity by IP</h2>
        {data.summary.suspicious_ips.length ? (
          <ul className="mt-3 divide-y">
            {data.summary.suspicious_ips.map((item) => (
              <li key={item.ip_address} className="flex justify-between py-2 text-sm">
                <span>{item.ip_address}</span>
                <span>{item.event_count} failed or denied events</span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="mt-3 text-sm text-slate-500">No repeated IP activity detected in the last 24 hours.</p>
        )}
      </section>

      <section className="overflow-hidden rounded-xl border bg-white shadow-sm">
        <div className="border-b p-5">
          <h2 className="text-lg font-semibold">Recent events</h2>
        </div>
        {loading ? (
          <p className="p-5 text-sm text-slate-500">Loading security events...</p>
        ) : data.events.length ? (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="bg-slate-50 text-xs uppercase text-slate-500">
                <tr>
                  <th className="p-3">Time</th>
                  <th className="p-3">Event</th>
                  <th className="p-3">Account</th>
                  <th className="p-3">IP</th>
                  <th className="p-3">Severity</th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {data.events.map((event) => (
                  <tr key={event.id}>
                    <td className="whitespace-nowrap p-3">{new Date(event.created_at).toLocaleString()}</td>
                    <td className="p-3">{event.event_type}</td>
                    <td className="p-3">{event.username || "Unknown"}</td>
                    <td className="p-3">{event.ip_address || "—"}</td>
                    <td className="p-3">{event.severity}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <p className="p-5 text-sm text-slate-500">No events recorded in the last seven days.</p>
        )}
      </section>
    </div>
  );
}
