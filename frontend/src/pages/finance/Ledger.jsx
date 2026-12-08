import { useCallback, useEffect, useState } from "react";
import { BookOpen, CircleDollarSign, Plus, RefreshCw } from "lucide-react";

import api from "../../api/axios";
import { useAuth } from "../../context/AuthContext";

const sectors = [
  { value: "ELECTRONICS", label: "Electronics" },
  { value: "GAS_LPG", label: "Gas & LPG" },
];
const recordTypes = [
  { value: "DEBTOR", label: "Debtor" },
  { value: "CREDITOR", label: "Creditor" },
];
const paymentMethods = [
  { value: "CASH", label: "Cash" },
  { value: "MPESA", label: "M-Pesa" },
  { value: "BANK", label: "Bank transfer" },
  { value: "OTHER", label: "Other" },
];
const money = (value) =>
  new Intl.NumberFormat("en-KE", {
    style: "currency",
    currency: "KES",
    minimumFractionDigits: 2,
  }).format(Number(value || 0));
const getList = (data) => Array.isArray(data) ? data : data?.results || [];
const inputClass =
  "w-full rounded-lg border border-slate-300 px-3 py-2.5 text-sm outline-none focus:border-blue-500";

const createEmptyEntry = (sector) => ({
  sector,
  record_type: "DEBTOR",
  name: "",
  phone: "",
  reference: "",
  description: "",
  amount: "",
  due_date: "",
});

export default function Ledger() {
  const { user } = useAuth();
  const cashierSector = user?.role === "ELECTRONICS_CASHIER"
    ? "ELECTRONICS"
    : user?.role === "GAS_LPG_CASHIER"
      ? "GAS_LPG"
      : "";
  const [selectedSector, setSelectedSector] = useState(cashierSector);
  const [recordType, setRecordType] = useState("");
  const [records, setRecords] = useState([]);
  const [entry, setEntry] = useState(() => createEmptyEntry(cashierSector || "ELECTRONICS"));
  const [activePayment, setActivePayment] = useState(null);
  const [payment, setPayment] = useState({
    amount: "",
    payment_method: "CASH",
    reference: "",
    note: "",
  });
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");

  const fetchRecords = useCallback(() => {
    const params = {};
    if (selectedSector) params.sector = selectedSector;
    if (recordType) params.record_type = recordType;
    return api.get("/ledger/records/", { params });
  }, [recordType, selectedSector]);

  const loadRecords = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const response = await fetchRecords();
      setRecords(getList(response.data));
      setError("");
    } catch (requestError) {
      setError(
        requestError.response?.data?.detail ||
        "Debtor and creditor records could not be loaded."
      );
    } finally {
      setLoading(false);
    }
  }, [fetchRecords]);

  useEffect(() => {
    let active = true;
    fetchRecords()
      .then((response) => {
        if (active) {
          setRecords(getList(response.data));
          setError("");
        }
      })
      .catch((requestError) => {
        if (active) {
          setError(
            requestError.response?.data?.detail ||
            "Debtor and creditor records could not be loaded."
          );
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, [fetchRecords]);

  const submitEntry = async (event) => {
    event.preventDefault();
    setSaving(true);
    setError("");
    setMessage("");
    try {
      await api.post("/ledger/records/", {
        ...entry,
        amount: Number(entry.amount),
        due_date: entry.due_date || null,
      });
      setEntry(createEmptyEntry(selectedSector || cashierSector || "ELECTRONICS"));
      setMessage(`${entry.record_type === "DEBTOR" ? "Debtor" : "Creditor"} recorded.`);
      await loadRecords();
    } catch (requestError) {
      const detail = requestError.response?.data;
      setError(
        typeof detail === "string"
          ? detail
          : detail?.detail || Object.values(detail || {}).flat().join(" ") ||
            "The record could not be saved."
      );
    } finally {
      setSaving(false);
    }
  };

  const submitPayment = async (event, recordId) => {
    event.preventDefault();
    setSaving(true);
    setError("");
    setMessage("");
    try {
      await api.post(`/ledger/records/${recordId}/payments/`, {
        ...payment,
        amount: Number(payment.amount),
      });
      setActivePayment(null);
      setPayment({ amount: "", payment_method: "CASH", reference: "", note: "" });
      setMessage("Payment recorded.");
      await loadRecords();
    } catch (requestError) {
      const detail = requestError.response?.data;
      setError(
        typeof detail === "string"
          ? detail
          : detail?.detail || Object.values(detail || {}).flat().join(" ") ||
            "The payment could not be recorded."
      );
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="mx-auto max-w-6xl space-y-6">
      <header className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <p className="text-sm font-semibold text-blue-700">Business accounts</p>
          <h1 className="mt-1 text-2xl font-bold text-slate-900">
            Debtors &amp; Creditors
          </h1>
          <p className="mt-1 text-sm text-slate-500">
            Record amounts owed to the business and amounts the business owes.
          </p>
        </div>
        <button
          type="button"
          onClick={loadRecords}
          disabled={loading}
          className="inline-flex items-center gap-2 rounded-lg border border-slate-300 bg-white px-4 py-2.5 text-sm font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-60"
        >
          <RefreshCw size={16} className={loading ? "animate-spin" : ""} />
          Refresh
        </button>
      </header>

      {error && <p role="alert" className="rounded-lg bg-red-50 p-3 text-sm text-red-700">{error}</p>}
      {message && <p role="status" className="rounded-lg bg-green-50 p-3 text-sm text-green-700">{message}</p>}

      <section className="grid gap-6 lg:grid-cols-[minmax(280px,0.8fr)_minmax(0,1.2fr)]">
        <form onSubmit={submitEntry} className="space-y-4 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="flex items-center gap-3">
            <div className="grid h-10 w-10 place-items-center rounded-xl bg-blue-50 text-blue-700">
              <Plus size={20} />
            </div>
            <div>
              <h2 className="font-bold text-slate-900">Record a balance</h2>
              <p className="text-xs text-slate-500">Add a debtor or creditor account</p>
            </div>
          </div>

          <label className="block space-y-1.5 text-sm font-medium text-slate-700">
            Business
            {cashierSector ? (
              <input
                value={sectors.find((sector) => sector.value === cashierSector)?.label}
                readOnly
                className={`${inputClass} bg-slate-50`}
              />
            ) : (
              <select
                required
                value={entry.sector}
                onChange={(event) => setEntry({ ...entry, sector: event.target.value })}
                className={inputClass}
              >
                {sectors.map((sector) => (
                  <option key={sector.value} value={sector.value}>{sector.label}</option>
                ))}
              </select>
            )}
          </label>

          <div className="grid grid-cols-2 gap-3">
            {[
              ["record_type", "Account type", recordTypes],
            ].map(([name, label, options]) => (
              <label key={name} className="col-span-2 block space-y-1.5 text-sm font-medium text-slate-700">
                {label}
                <select
                  required
                  value={entry[name]}
                  onChange={(event) => setEntry({ ...entry, [name]: event.target.value })}
                  className={inputClass}
                >
                  {options.map((option) => (
                    <option key={option.value} value={option.value}>{option.label}</option>
                  ))}
                </select>
              </label>
            ))}
            <label className="col-span-2 block space-y-1.5 text-sm font-medium text-slate-700">
              {entry.record_type === "DEBTOR" ? "Customer name" : "Supplier / creditor name"}
              <input required maxLength={150} value={entry.name} onChange={(event) => setEntry({ ...entry, name: event.target.value })} className={inputClass} />
            </label>
            <label className="block space-y-1.5 text-sm font-medium text-slate-700">
              Phone
              <input maxLength={30} value={entry.phone} onChange={(event) => setEntry({ ...entry, phone: event.target.value })} className={inputClass} />
            </label>
            <label className="block space-y-1.5 text-sm font-medium text-slate-700">
              Amount (KES)
              <input required type="number" min="0.01" step="0.01" value={entry.amount} onChange={(event) => setEntry({ ...entry, amount: event.target.value })} className={inputClass} />
            </label>
            <label className="block space-y-1.5 text-sm font-medium text-slate-700">
              Reference
              <input maxLength={100} value={entry.reference} onChange={(event) => setEntry({ ...entry, reference: event.target.value })} className={inputClass} />
            </label>
            <label className="block space-y-1.5 text-sm font-medium text-slate-700">
              Due date
              <input type="date" value={entry.due_date} onChange={(event) => setEntry({ ...entry, due_date: event.target.value || null })} className={inputClass} />
            </label>
            <label className="col-span-2 block space-y-1.5 text-sm font-medium text-slate-700">
              Notes
              <textarea rows="2" value={entry.description} onChange={(event) => setEntry({ ...entry, description: event.target.value })} className={inputClass} />
            </label>
          </div>
          <button
            type="submit"
            disabled={saving}
            className="inline-flex w-full items-center justify-center gap-2 rounded-lg bg-blue-700 px-4 py-2.5 text-sm font-semibold text-white hover:bg-blue-800 disabled:opacity-60"
          >
            <Plus size={17} />
            {saving ? "Saving..." : "Record balance"}
          </button>
        </form>

        <section className="min-w-0 rounded-2xl border border-slate-200 bg-white shadow-sm">
          <div className="flex flex-wrap items-end justify-between gap-3 border-b border-slate-100 p-5">
            <div className="flex items-center gap-3">
              <div className="grid h-10 w-10 place-items-center rounded-xl bg-emerald-50 text-emerald-700">
                <BookOpen size={20} />
              </div>
              <div>
                <h2 className="font-bold text-slate-900">Account records</h2>
                <p className="text-xs text-slate-500">
                  {cashierSector
                    ? `${sectors.find((sector) => sector.value === cashierSector)?.label} only`
                    : "Store Manager view: both businesses"}
                </p>
              </div>
            </div>
            <div className="flex gap-2">
              {!cashierSector && (
                <select aria-label="Filter by business" value={selectedSector}                 onChange={(event) => {
                  setSelectedSector(event.target.value);
                  setEntry((current) => ({
                    ...current,
                    sector: event.target.value || "ELECTRONICS",
                  }));
                }} className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm">
                  <option value="">All businesses</option>
                  {sectors.map((sector) => <option key={sector.value} value={sector.value}>{sector.label}</option>)}
                </select>
              )}
              <select aria-label="Filter by account type" value={recordType} onChange={(event) => setRecordType(event.target.value)} className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm">
                <option value="">All types</option>
                {recordTypes.map((type) => <option key={type.value} value={type.value}>{type.label}</option>)}
              </select>
            </div>
          </div>

          <div className="divide-y divide-slate-100">
            {loading ? (
              <p className="p-6 text-sm text-slate-500">Loading account records...</p>
            ) : records.length === 0 ? (
              <p className="p-6 text-sm text-slate-500">No debtor or creditor records for these filters.</p>
            ) : records.map((record) => (
              <article key={record.id} className="space-y-3 p-5">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <h3 className="font-semibold text-slate-900">{record.name}</h3>
                      <span className={`rounded-full px-2.5 py-1 text-xs font-semibold ${record.record_type === "DEBTOR" ? "bg-amber-50 text-amber-800" : "bg-violet-50 text-violet-800"}`}>
                        {record.record_type === "DEBTOR" ? "Debtor" : "Creditor"}
                      </span>
                      {!cashierSector && (
                        <span className="rounded-full bg-slate-100 px-2.5 py-1 text-xs text-slate-600">
                          {sectors.find((sector) => sector.value === record.sector)?.label}
                        </span>
                      )}
                    </div>
                    <p className="mt-1 text-xs text-slate-500">
                      {[record.phone, record.reference && `Ref: ${record.reference}`, record.due_date && `Due: ${record.due_date}`].filter(Boolean).join(" · ") || "No contact or reference details"}
                    </p>
                    {record.description && <p className="mt-2 text-sm text-slate-600">{record.description}</p>}
                  </div>
                  <div className="flex gap-4 text-right text-sm">
                    <div>
                      <p className="text-xs text-slate-500">Original</p>
                      <p className="font-semibold text-slate-700">{money(record.amount)}</p>
                    </div>
                    <div>
                      <p className="text-xs text-slate-500">Outstanding</p>
                      <p className="font-bold text-slate-900">{money(record.balance)}</p>
                    </div>
                  </div>
                </div>

                {record.payments?.length > 0 && (
                  <div className="rounded-lg bg-slate-50 p-3">
                    <p className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">Payments recorded</p>
                    <div className="space-y-1.5">
                      {record.payments.map((item) => (
                        <div key={item.id} className="flex flex-wrap justify-between gap-2 text-xs text-slate-600">
                          <span>{new Date(item.created_at).toLocaleDateString()} · {item.payment_method} · {item.recorded_by_name}</span>
                          <span className="font-semibold text-slate-800">{money(item.amount)}{item.reference ? ` · ${item.reference}` : ""}</span>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {Number(record.balance) > 0 && (
                  activePayment === record.id ? (
                    <form onSubmit={(event) => submitPayment(event, record.id)} className="grid gap-2 rounded-lg bg-blue-50 p-3 sm:grid-cols-2">
                      <input required aria-label="Payment amount" type="number" min="0.01" max={record.balance} step="0.01" placeholder="Amount (KES)" value={payment.amount} onChange={(event) => setPayment({ ...payment, amount: event.target.value })} className={inputClass} />
                      <select aria-label="Payment method" value={payment.payment_method} onChange={(event) => setPayment({ ...payment, payment_method: event.target.value })} className={inputClass}>
                        {paymentMethods.map((method) => <option key={method.value} value={method.value}>{method.label}</option>)}
                      </select>
                      <input aria-label="Payment reference" maxLength={100} placeholder="Reference (optional)" value={payment.reference} onChange={(event) => setPayment({ ...payment, reference: event.target.value })} className={inputClass} />
                      <input aria-label="Payment note" maxLength={255} placeholder="Note (optional)" value={payment.note} onChange={(event) => setPayment({ ...payment, note: event.target.value })} className={inputClass} />
                      <div className="flex gap-2 sm:col-span-2">
                        <button type="submit" disabled={saving} className="inline-flex items-center gap-2 rounded-lg bg-emerald-700 px-3 py-2 text-xs font-semibold text-white hover:bg-emerald-800 disabled:opacity-60">
                          <CircleDollarSign size={15} /> Record payment
                        </button>
                        <button type="button" onClick={() => setActivePayment(null)} className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-slate-700">Cancel</button>
                      </div>
                    </form>
                  ) : (
                    <button type="button" onClick={() => { setActivePayment(record.id); setPayment({ amount: "", payment_method: "CASH", reference: "", note: "" }); }} className="rounded-lg border border-blue-200 px-3 py-2 text-xs font-semibold text-blue-700 hover:bg-blue-50">
                      Record payment
                    </button>
                  )
                )}
              </article>
            ))}
          </div>
        </section>
      </section>
    </div>
  );
}
