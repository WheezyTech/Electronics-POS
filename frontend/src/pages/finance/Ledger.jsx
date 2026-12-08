import { useCallback, useEffect, useMemo, useState } from "react";
import {
  BookOpen,
  CircleDollarSign,
  FileText,
  Plus,
  Printer,
  RefreshCw,
  Trash2,
  X,
} from "lucide-react";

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
  due_date: "",
  items: [],
  initial_payment: "",
  initial_payment_method: "CASH",
  initial_payment_reference: "",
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
  const [locations, setLocations] = useState([]);
  const [selectedLocation, setSelectedLocation] = useState("");
  const [catalog, setCatalog] = useState([]);
  const [catalogLoading, setCatalogLoading] = useState(true);
  const [selectedCatalogItem, setSelectedCatalogItem] = useState("");
  const [newItemQuantity, setNewItemQuantity] = useState("1");
  const [newItemPrice, setNewItemPrice] = useState("");
  const [entry, setEntry] = useState(() => createEmptyEntry(cashierSector || "ELECTRONICS"));
  const [invoiceRecord, setInvoiceRecord] = useState(null);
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

  const isManager = ["ADMINISTRATOR", "STORE_MANAGER"].includes(user?.role) ||
    user?.is_superuser;
  const entryTotal = entry.items.reduce(
    (total, item) => total + Number(item.quantity) * Number(item.unit_price),
    0
  );
  const initialPayment = Number(entry.initial_payment || 0);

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

  useEffect(() => {
    let active = true;
    api.get("/inventory/locations/")
      .then((response) => {
        if (!active) return;
        const activeLocations = getList(response.data).filter(
          (location) => location.is_active
        );
        setLocations(activeLocations);
        const defaultLocation = activeLocations.find(
          (location) => location.is_default
        ) || activeLocations[0];
        if (defaultLocation) setSelectedLocation(String(defaultLocation.id));
      })
      .catch((requestError) => {
        if (active) {
          setError(
            requestError.response?.data?.detail ||
            "Stock locations could not be loaded."
          );
        }
      });

    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (!entry.sector || !selectedLocation) return undefined;
    let active = true;
    api.get("/ledger/catalog/", {
      params: {
        sector: entry.sector,
        record_type: entry.record_type,
        location: selectedLocation,
      },
    })
      .then((response) => {
        if (active) setCatalog(getList(response.data));
      })
      .catch((requestError) => {
        if (active) {
          setCatalog([]);
          setError(
            requestError.response?.data?.detail ||
            "Available sector stock could not be loaded."
          );
        }
      })
      .finally(() => {
        if (active) setCatalogLoading(false);
      });

    return () => {
      active = false;
    };
  }, [entry.record_type, entry.sector, selectedLocation]);

  const selectedStockItem = useMemo(
    () => catalog.find((item) =>
      `${item.item_type}:${item.item_id}` === selectedCatalogItem
    ),
    [catalog, selectedCatalogItem]
  );

  const addItem = () => {
    if (!selectedStockItem) return;
    const alreadyAdded = entry.items.some(
      (item) =>
        item.item_type === selectedStockItem.item_type &&
        item.item_id === selectedStockItem.item_id
    );
    if (alreadyAdded) {
      setError("That item is already on this invoice.");
      return;
    }
    if (
      Number(newItemQuantity) <= 0 ||
      Number(newItemQuantity) > Number(selectedStockItem.available_quantity)
    ) {
      setError(
        `Enter a quantity within the available stock (${selectedStockItem.available_quantity}).`
      );
      return;
    }
    const unitPrice = selectedStockItem.unit_price || newItemPrice;
    if (!unitPrice || Number(unitPrice) <= 0) {
      setError("Enter a unit price for this item before adding it.");
      return;
    }
    setError("");
    setEntry((current) => ({
      ...current,
      items: [...current.items, {
        ...selectedStockItem,
        quantity: newItemQuantity,
        unit_price: String(unitPrice),
      }],
    }));
    setSelectedCatalogItem("");
    setNewItemQuantity("1");
    setNewItemPrice("");
  };

  const removeItem = (itemType, itemId) => {
    setEntry((current) => ({
      ...current,
      items: current.items.filter(
        (item) => item.item_type !== itemType || item.item_id !== itemId
      ),
    }));
  };

  const updateLine = (itemType, itemId, field, value) => {
    setEntry((current) => ({
      ...current,
      items: current.items.map((item) =>
        item.item_type === itemType && item.item_id === itemId
          ? { ...item, [field]: value }
          : item
      ),
    }));
  };

  const submitEntry = async (event) => {
    event.preventDefault();
    if (!entry.items.length) {
      setError("Add at least one in-stock item to this invoice.");
      return;
    }
    if (initialPayment > entryTotal) {
      setError("The initial payment cannot exceed the invoice total.");
      return;
    }
    setSaving(true);
    setError("");
    setMessage("");
    try {
      await api.post("/ledger/records/", {
        ...entry,
        items_input: entry.items.map((item) => ({
          item_type: item.item_type,
          item_id: item.item_id,
          location: item.location,
          quantity: item.quantity,
          unit_price: Number(item.unit_price),
        })),
        initial_payment: initialPayment,
        ...(initialPayment > 0
          ? {
              initial_payment_method: entry.initial_payment_method,
              initial_payment_reference: entry.initial_payment_reference,
            }
          : {}),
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
                onChange={(event) => {
                  setSelectedSector(event.target.value);
                  setCatalogLoading(true);
                  setSelectedCatalogItem("");
                  setEntry((current) => ({
                    ...current,
                    sector: event.target.value,
                    items: [],
                  }));
                }}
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
                  onChange={(event) => {
                    setCatalogLoading(true);
                    setSelectedCatalogItem("");
                    setEntry((current) => ({
                      ...current,
                      [name]: event.target.value,
                      items: [],
                    }));
                  }}
                  className={inputClass}
                >
                  {options.map((option) => (
                    <option key={option.value} value={option.value}>{option.label}</option>
                  ))}
                </select>
              </label>
            ))}
            <label className="col-span-2 block space-y-1.5 text-sm font-medium text-slate-700">
              Stock location
              <select
                required
                value={selectedLocation}
                onChange={(event) => {
                  setSelectedLocation(event.target.value);
                  setCatalogLoading(true);
                  setSelectedCatalogItem("");
                  setEntry((current) => ({ ...current, items: [] }));
                }}
                className={inputClass}
              >
                <option value="">Select stock location</option>
                {locations.map((location) => (
                  <option key={location.id} value={location.id}>{location.name}</option>
                ))}
              </select>
            </label>
            <div className="col-span-2 space-y-3 rounded-xl border border-slate-200 bg-slate-50 p-4">
              <div>
                <h3 className="text-sm font-semibold text-slate-800">Invoice items</h3>
                <p className="mt-1 text-xs text-slate-500">
                  Only items currently in stock at the selected location are available. Stock will not be changed by this ledger record.
                </p>
              </div>
              <select
                aria-label="Select an in-stock item"
                value={selectedCatalogItem}
                onChange={(event) => {
                  setSelectedCatalogItem(event.target.value);
                  const stockItem = catalog.find(
                    (item) => `${item.item_type}:${item.item_id}` === event.target.value
                  );
                  setNewItemPrice(stockItem?.unit_price ? String(stockItem.unit_price) : "");
                  setNewItemQuantity("1");
                }}
                disabled={!selectedLocation || catalogLoading}
                className={inputClass}
              >
                <option value="">
                  {catalogLoading ? "Loading available stock..." : "Select product or gas item"}
                </option>
                {catalog.map((item) => (
                  <option
                    key={`${item.item_type}:${item.item_id}`}
                    value={`${item.item_type}:${item.item_id}`}
                  >
                    {item.name} · In stock: {item.available_quantity} · {money(item.unit_price)}
                  </option>
                ))}
              </select>
              {selectedStockItem && (
                <div className="grid gap-3 sm:grid-cols-[1fr_1fr_auto]">
                  <label className="block space-y-1.5 text-xs font-medium text-slate-600">
                    Quantity (max {selectedStockItem.available_quantity})
                    <input
                      type="number"
                      min="0.001"
                      max={selectedStockItem.available_quantity}
                      step={
                        ["FULL_CYLINDER", "EMPTY_CYLINDER"].includes(selectedStockItem.item_type)
                          ? "1"
                          : "0.001"
                      }
                      value={newItemQuantity}
                      onChange={(event) => setNewItemQuantity(event.target.value)}
                      className={inputClass}
                    />
                  </label>
                  <label className="block space-y-1.5 text-xs font-medium text-slate-600">
                    Unit price (KES)
                    <input
                      type="number"
                      min="0.01"
                      step="0.01"
                      value={selectedStockItem.unit_price || newItemPrice}
                      readOnly={Number(selectedStockItem.unit_price) > 0}
                      onChange={(event) => setNewItemPrice(event.target.value)}
                      className={`${inputClass} disabled:bg-slate-100`}
                    />
                  </label>
                  <button
                    type="button"
                    onClick={addItem}
                    className="self-end inline-flex items-center justify-center gap-2 rounded-lg bg-blue-700 px-4 py-2.5 text-sm font-semibold text-white hover:bg-blue-800"
                  >
                    <Plus size={16} /> Add item
                  </button>
                </div>
              )}
              {catalog.length === 0 && selectedLocation && !catalogLoading && (
                <p className="text-xs text-amber-700">
                  No {entry.sector === "ELECTRONICS" ? "electronics products" : "Gas & LPG accessories or cylinders"} are currently in stock at this location.
                </p>
              )}
              {entry.items.length > 0 && (
                <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
                  <table className="w-full min-w-[560px] text-left text-xs">
                    <thead className="bg-white text-slate-500">
                      <tr>
                        <th className="px-3 py-2">Item</th>
                        <th className="px-3 py-2">Quantity</th>
                        <th className="px-3 py-2">Unit price</th>
                        <th className="px-3 py-2 text-right">Line total</th>
                        <th className="px-3 py-2"><span className="sr-only">Remove</span></th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {entry.items.map((item) => (
                        <tr key={`${item.item_type}:${item.item_id}`}>
                          <td className="px-3 py-2 font-medium text-slate-800">
                            {item.name}
                            <span className="mt-0.5 block text-[11px] font-normal text-slate-500">{item.location_name}</span>
                          </td>
                          <td className="px-3 py-2">
                            <input
                              aria-label={`Quantity of ${item.name}`}
                              type="number"
                              min="0.001"
                              max={item.available_quantity}
                              step={["FULL_CYLINDER", "EMPTY_CYLINDER"].includes(item.item_type) ? "1" : "0.001"}
                              value={item.quantity}
                              onChange={(event) => updateLine(item.item_type, item.item_id, "quantity", event.target.value)}
                              className="w-24 rounded border border-slate-300 px-2 py-1"
                            />
                          </td>
                          <td className="px-3 py-2">{money(item.unit_price)}</td>
                          <td className="px-3 py-2 text-right font-semibold">
                            {money(Number(item.quantity) * Number(item.unit_price))}
                          </td>
                          <td className="px-3 py-2 text-right">
                            <button
                              type="button"
                              onClick={() => removeItem(item.item_type, item.item_id)}
                              aria-label={`Remove ${item.name}`}
                              className="rounded p-1 text-red-600 hover:bg-red-50"
                            >
                              <Trash2 size={15} />
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                  <div className="flex justify-end border-t border-slate-100 px-3 py-3 text-sm">
                    <span className="mr-4 text-slate-500">Invoice total</span>
                    <span className="font-bold text-slate-900">{money(entryTotal)}</span>
                  </div>
                </div>
              )}
            </div>
            <label className="col-span-2 block space-y-1.5 text-sm font-medium text-slate-700">
              {entry.record_type === "DEBTOR" ? "Customer name" : "Supplier / creditor name"}
              <input required maxLength={150} value={entry.name} onChange={(event) => setEntry({ ...entry, name: event.target.value })} className={inputClass} />
            </label>
            <label className="block space-y-1.5 text-sm font-medium text-slate-700">
              Phone
              <input maxLength={30} value={entry.phone} onChange={(event) => setEntry({ ...entry, phone: event.target.value })} className={inputClass} />
            </label>
            <label className="block space-y-1.5 text-sm font-medium text-slate-700">
              External reference
              <input maxLength={100} value={entry.reference} onChange={(event) => setEntry({ ...entry, reference: event.target.value })} className={inputClass} />
            </label>
            <label className="block space-y-1.5 text-sm font-medium text-slate-700">
              Due date
              <input type="date" value={entry.due_date} onChange={(event) => setEntry({ ...entry, due_date: event.target.value || null })} className={inputClass} />
            </label>
            <label className="block space-y-1.5 text-sm font-medium text-slate-700">
              Amount paid now (KES)
              <input
                type="number"
                min="0"
                max={entryTotal}
                step="0.01"
                value={entry.initial_payment}
                onChange={(event) => setEntry({ ...entry, initial_payment: event.target.value })}
                className={inputClass}
              />
            </label>
            {initialPayment > 0 && (
              <>
                <label className="block space-y-1.5 text-sm font-medium text-slate-700">
                  Payment method
                  <select
                    required
                    value={entry.initial_payment_method}
                    onChange={(event) => setEntry({ ...entry, initial_payment_method: event.target.value })}
                    className={inputClass}
                  >
                    {paymentMethods.map((method) => (
                      <option key={method.value} value={method.value}>{method.label}</option>
                    ))}
                  </select>
                </label>
                <label className="block space-y-1.5 text-sm font-medium text-slate-700">
                  Payment reference
                  <input
                    maxLength={100}
                    value={entry.initial_payment_reference}
                    onChange={(event) => setEntry({ ...entry, initial_payment_reference: event.target.value })}
                    className={inputClass}
                  />
                </label>
              </>
            )}
            <div className="col-span-2 grid grid-cols-2 gap-3 rounded-lg bg-blue-50 p-3 text-sm sm:grid-cols-3">
              <div><p className="text-xs text-slate-500">Invoice total</p><p className="mt-1 font-bold text-slate-900">{money(entryTotal)}</p></div>
              <div><p className="text-xs text-slate-500">Paid now</p><p className="mt-1 font-bold text-emerald-700">{money(initialPayment)}</p></div>
              <div className="col-span-2 sm:col-span-1"><p className="text-xs text-slate-500">Balance to pay later</p><p className="mt-1 font-bold text-amber-700">{money(Math.max(0, entryTotal - initialPayment))}</p></div>
            </div>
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
            {saving ? "Saving..." : "Create invoice & record balance"}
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
                    : isManager
                      ? "Manager view: both businesses"
                      : "Your business records"}
                </p>
              </div>
            </div>
            <div className="flex gap-2">
              {!cashierSector && (
                <select aria-label="Filter by business" value={selectedSector} onChange={(event) => {
                  setSelectedSector(event.target.value);
                  setEntry((current) => ({
                    ...current,
                    sector: event.target.value || "ELECTRONICS",
                    items: [],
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
                      {[record.invoice_number, record.phone, record.reference && `Ref: ${record.reference}`, record.due_date && `Due: ${record.due_date}`].filter(Boolean).join(" · ") || "No contact or reference details"}
                    </p>
                    {record.description && <p className="mt-2 text-sm text-slate-600">{record.description}</p>}
                  </div>
                  <div className="flex gap-4 text-right text-sm">
                    <div>
                      <p className="text-xs text-slate-500">Invoice total</p>
                      <p className="font-semibold text-slate-700">{money(record.amount)}</p>
                    </div>
                    <div>
                      <p className="text-xs text-slate-500">Paid</p>
                      <p className="font-semibold text-emerald-700">{money(record.amount_paid)}</p>
                    </div>
                    <div>
                      <p className="text-xs text-slate-500">Outstanding</p>
                      <p className="font-bold text-slate-900">{money(record.balance)}</p>
                    </div>
                  </div>
                </div>

                {record.items?.length > 0 && (
                  <div className="overflow-x-auto rounded-lg border border-slate-200">
                    <table className="w-full min-w-[460px] text-left text-xs">
                      <thead className="bg-slate-50 text-slate-500">
                        <tr>
                          <th className="px-3 py-2">Item</th>
                          <th className="px-3 py-2 text-right">Quantity</th>
                          <th className="px-3 py-2 text-right">Unit price</th>
                          <th className="px-3 py-2 text-right">Total</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-100">
                        {record.items.map((item) => (
                          <tr key={item.id}>
                            <td className="px-3 py-2">
                              <span className="font-medium text-slate-800">{item.item_name}</span>
                              <span className="mt-0.5 block text-slate-500">{item.location_name}</span>
                            </td>
                            <td className="px-3 py-2 text-right">{item.quantity}</td>
                            <td className="px-3 py-2 text-right">{money(item.unit_price)}</td>
                            <td className="px-3 py-2 text-right font-semibold">{money(item.line_total)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}

                <button
                  type="button"
                  onClick={() => setInvoiceRecord(record)}
                  className="inline-flex items-center gap-2 rounded-lg border border-blue-200 px-3 py-2 text-xs font-semibold text-blue-700 hover:bg-blue-50"
                >
                  <FileText size={15} /> View / print invoice
                </button>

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

      {invoiceRecord && (
        <div className="fixed inset-0 z-50 overflow-y-auto bg-slate-950/50 p-4">
          <style>{`
            @media print {
              body * { visibility: hidden !important; }
              .ledger-print-page, .ledger-print-page * { visibility: visible !important; }
              .ledger-print-page {
                position: fixed !important;
                inset: 0 !important;
                width: 100% !important;
                max-width: none !important;
                margin: 0 !important;
                border: 0 !important;
                box-shadow: none !important;
              }
              .ledger-print-actions { display: none !important; }
            }
          `}</style>
          <div className="ledger-print-page mx-auto my-6 max-w-3xl rounded-2xl bg-white p-8 shadow-2xl">
            <div className="ledger-print-actions mb-6 flex justify-end gap-2">
              <button
                type="button"
                onClick={() => window.print()}
                className="inline-flex items-center gap-2 rounded-lg bg-blue-700 px-4 py-2.5 text-sm font-semibold text-white hover:bg-blue-800"
              >
                <Printer size={16} /> Print invoice
              </button>
              <button
                type="button"
                onClick={() => setInvoiceRecord(null)}
                aria-label="Close invoice"
                className="rounded-lg border border-slate-300 p-2 text-slate-600 hover:bg-slate-50"
              >
                <X size={18} />
              </button>
            </div>

            <header className="border-b-2 border-slate-900 pb-5">
              <p className="text-sm font-bold uppercase tracking-widest text-blue-700">
                {sectors.find((sector) => sector.value === invoiceRecord.sector)?.label} business
              </p>
              <h2 className="mt-2 text-3xl font-bold text-slate-900">
                {invoiceRecord.record_type === "DEBTOR" ? "Customer Invoice" : "Creditor Invoice"}
              </h2>
              <div className="mt-4 grid gap-2 text-sm sm:grid-cols-2">
                <p><span className="text-slate-500">Invoice:</span> <strong>{invoiceRecord.invoice_number}</strong></p>
                <p><span className="text-slate-500">Date:</span> <strong>{new Date(invoiceRecord.created_at).toLocaleString()}</strong></p>
              </div>
            </header>

            <section className="grid gap-2 border-b border-slate-200 py-5 text-sm sm:grid-cols-2">
              <div>
                <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                  {invoiceRecord.record_type === "DEBTOR" ? "Customer" : "Creditor / Supplier"}
                </p>
                <p className="mt-1 font-semibold text-slate-900">{invoiceRecord.name}</p>
                {invoiceRecord.phone && <p className="mt-1 text-slate-600">{invoiceRecord.phone}</p>}
              </div>
              <div>
                {invoiceRecord.reference && (
                  <p><span className="text-slate-500">External reference:</span> {invoiceRecord.reference}</p>
                )}
                {invoiceRecord.due_date && (
                  <p className="mt-1"><span className="text-slate-500">Due date:</span> {invoiceRecord.due_date}</p>
                )}
              </div>
            </section>

            <table className="mt-5 w-full text-left text-sm">
              <thead className="border-b border-slate-300 text-xs uppercase text-slate-500">
                <tr>
                  <th className="py-3 pr-3">Description</th>
                  <th className="py-3 px-2 text-right">Qty</th>
                  <th className="py-3 px-2 text-right">Unit price</th>
                  <th className="py-3 pl-2 text-right">Amount</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {(invoiceRecord.items || []).map((item) => (
                  <tr key={item.id}>
                    <td className="py-3 pr-3">
                      <p className="font-medium text-slate-900">{item.item_name}</p>
                      <p className="mt-0.5 text-xs text-slate-500">
                        {[item.sku, item.location_name].filter(Boolean).join(" · ")}
                      </p>
                    </td>
                    <td className="px-2 py-3 text-right">{item.quantity}</td>
                    <td className="px-2 py-3 text-right">{money(item.unit_price)}</td>
                    <td className="py-3 pl-2 text-right font-medium">{money(item.line_total)}</td>
                  </tr>
                ))}
                {!invoiceRecord.items?.length && (
                  <tr><td colSpan="4" className="py-5 text-center text-slate-500">No item details were recorded for this entry.</td></tr>
                )}
              </tbody>
            </table>

            <section className="ml-auto mt-6 max-w-sm space-y-2 border-t border-slate-200 pt-4 text-sm">
              <div className="flex justify-between"><span className="text-slate-600">Invoice total</span><strong>{money(invoiceRecord.amount)}</strong></div>
              <div className="flex justify-between"><span className="text-slate-600">Amount paid</span><strong className="text-emerald-700">{money(invoiceRecord.amount_paid)}</strong></div>
              <div className="flex justify-between border-t border-slate-200 pt-2 text-base"><span className="font-semibold">Balance due</span><strong className="text-amber-700">{money(invoiceRecord.balance)}</strong></div>
            </section>

            {invoiceRecord.description && (
              <p className="mt-6 border-t border-slate-200 pt-4 text-sm text-slate-600">
                <strong>Notes:</strong> {invoiceRecord.description}
              </p>
            )}
            <footer className="mt-10 border-t border-slate-200 pt-4 text-center text-xs text-slate-500">
              Thank you. Please retain this invoice for your records.
            </footer>
          </div>
        </div>
      )}
    </div>
  );
}
