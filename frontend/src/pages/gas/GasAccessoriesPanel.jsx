import { useState } from "react";
import api from "../../api/axios";
import ReceiptPreview from "../../components/ReceiptPreview";
import { getGasAmountDue } from "./gasPricing";
import { Boxes, Flame, PackageCheck, Plus, ShoppingBag, Truck } from "lucide-react";

const money = (value) => `KSh ${Number(value || 0).toLocaleString("en-KE", { minimumFractionDigits: 2 })}`;
const paymentOptions = [
  ["CASH", "Cash"],
  ["MPESA", "M-Pesa"],
  ["BANK", "Bank"],
  ["CARD", "Card"],
  ["OTHER", "Other"],
];
const bankOptions = [
  ["KCB", "KCB"],
  ["COOP_BANK", "Co-op Bank"],
];
const paymentMethodLabel = (paymentMethod, bankName) => {
  const method = paymentOptions.find(([value]) => value === paymentMethod)?.[1] || paymentMethod;
  if (paymentMethod !== "BANK") return method;
  const bank = bankOptions.find(([value]) => value === bankName)?.[1];
  return bank ? `Bank · ${bank}` : "Bank (not specified)";
};
const paymentDetails = (sale) => {
  if (sale.payments?.length) {
    return sale.payments.map((payment) => ({
      payment_method: payment.payment_method,
      bank_name: payment.bank_name,
      amount: Number(payment.amount || 0),
    }));
  }
  if (!sale.payment_method) return [];
  return [{
    payment_method: sale.payment_method,
    bank_name: sale.bank_name,
    amount: Number(sale.total_amount || 0),
  }];
};
const accessoryTypes = [
  ["BURNER", "Burner"],
  ["REGULATOR", "Regulator"],
  ["HOSE", "Hose / Pipe"],
  ["COOKER", "Cooker"],
  ["CONNECTOR", "Connector"],
  ["OTHER", "Other"],
];
const newPayment = (method = "CASH", amount = "0.00") => ({
  id: `${Date.now()}-${Math.random()}`,
  payment_method: method,
  bank_name: "",
  amount,
  transaction_reference: "",
});

function errorText(error) {
  const data = error.response?.data;
  if (typeof data?.detail === "string") return data.detail;
  if (typeof data?.error === "string") return data.error;
  if (data && typeof data === "object") {
    return Object.entries(data)
      .map(([field, messages]) => {
        const text = Array.isArray(messages)
          ? messages.join(", ")
          : typeof messages === "object"
            ? JSON.stringify(messages)
            : String(messages);
        return `${field.replaceAll("_", " ")}: ${text}`;
      })
      .join(" ");
  }
  return error.message || "The request could not be completed.";
}

function accessoryReceipt(sale) {
  return {
    receipt_type: "GAS_ACCESSORY_SALE",
    reference: sale.reference,
    created_at: sale.created_at,
    location_name: sale.location_name,
    cashier_name: sale.recorded_by_name,
    customer_name: sale.customer_name,
    customer_phone: sale.customer_phone,
    subtotal: sale.tax_included
      ? String(Number(sale.subtotal) - Number(sale.tax_amount || 0))
      : sale.subtotal,
    discount_amount: "0.00",
    tax_amount: sale.tax_amount || "0.00",
    total_amount: sale.total_amount,
    sync_status: "SYNCHRONIZED",
    items: (sale.items || []).map((item) => ({
      id: item.id,
      product_name: `${item.accessory_name}${item.sku ? ` (${item.sku})` : ""}`,
      quantity: item.quantity,
      unit_price: item.unit_price,
      line_total: item.line_total,
    })),
    payments: (sale.payments || []).map((payment) => ({
      id: payment.id,
      payment_method: payment.payment_method,
      bank_name: payment.bank_name,
      amount: payment.amount,
      transaction_reference: payment.transaction_reference,
    })),
  };
}

export default function GasAccessoriesPanel({
  accessories,
  stock,
  movements,
  sales,
  locations,
  businessSettings,
  canManage,
  canReceive,
  onRefresh,
}) {
  const [catalog, setCatalog] = useState({
    name: "",
    sku: "",
    accessory_type: "BURNER",
    compatible_cylinder_size: "",
    description: "",
    cost_price: "",
    selling_price: "",
  });
  const [editingId, setEditingId] = useState(null);
  const [receipt, setReceipt] = useState({
    location: "",
    accessory: "",
    quantity: "1",
    direction: "ADD",
    unit_cost: "",
    reference: "",
    notes: "",
  });
  const [sale, setSale] = useState({
    location: "",
    customer_name: "",
    customer_phone: "",
    payment_method: "CASH",
    bank_name: "",
    transaction_reference: "",
  });
  const [saleItems, setSaleItems] = useState([{ accessory: "", quantity: "1" }]);
  const [splitMode, setSplitMode] = useState(false);
  const [splitPayments, setSplitPayments] = useState([newPayment()]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [receiptSale, setReceiptSale] = useState(null);

  const stockFor = (accessoryId, locationId) =>
    stock.find(
      (row) =>
        String(row.accessory) === String(accessoryId) &&
        String(row.location) === String(locationId)
    )?.quantity || 0;
  const activeAccessories = accessories.filter((item) => item.is_active);
  const stockRows = accessories.flatMap((accessory) =>
    locations.map((location) => {
      const current = stock.find(
        (row) =>
          String(row.accessory) === String(accessory.id) &&
          String(row.location) === String(location.id)
      );
      return {
        id: current?.id || `${accessory.id}-${location.id}`,
        accessory: accessory.id,
        accessory_name: accessory.name,
        accessory_sku: accessory.sku,
        accessory_type: accessory.accessory_type,
        compatible_cylinder_size: accessory.compatible_cylinder_size,
        selling_price: accessory.selling_price,
        location: location.id,
        location_name: location.name,
        quantity: current?.quantity || 0,
      };
    })
  );
  const subtotal = saleItems.reduce((sum, item) => {
    const accessory = accessories.find(
      (candidate) => String(candidate.id) === String(item.accessory)
    );
    return sum + Number(accessory?.selling_price || 0) * Number(item.quantity || 0);
  }, 0);
  const due = getGasAmountDue(subtotal, businessSettings);

  const runRequest = async (request, successMessage) => {
    setBusy(true);
    setError("");
    setMessage("");
    try {
      const response = await request();
      setMessage(successMessage);
      await onRefresh();
      return response.data;
    } catch (requestError) {
      setError(errorText(requestError));
      return null;
    } finally {
      setBusy(false);
    }
  };

  const saveCatalog = async (event) => {
    event.preventDefault();
    const payload = {
      ...catalog,
      sku: catalog.sku.trim(),
      compatible_cylinder_size: catalog.compatible_cylinder_size.trim(),
      cost_price: catalog.cost_price || "0.00",
    };
    const result = await runRequest(
      () => editingId
        ? api.patch(`/gas/accessories/${editingId}/`, payload)
        : api.post("/gas/accessories/", payload),
      editingId ? "Gas accessory updated." : "Gas accessory added."
    );
    if (result) {
      setCatalog({
        name: "",
        sku: "",
        accessory_type: "BURNER",
        compatible_cylinder_size: "",
        description: "",
        cost_price: "",
        selling_price: "",
      });
      setEditingId(null);
    }
  };

  const receiveStock = async (event) => {
    event.preventDefault();
    const result = await runRequest(
      () => api.post("/gas/accessory-stock/record/", {
        ...receipt,
        quantity_delta: Number(receipt.quantity) * (receipt.direction === "REMOVE" ? -1 : 1),
        unit_cost: receipt.unit_cost || "0.00",
      }),
      "Gas accessory stock received."
    );
    if (result) {
      setReceipt((current) => ({
        ...current,
        quantity: "1",
        unit_cost: "",
        reference: "",
        notes: "",
      }));
    }
  };

  const sellAccessories = async (event) => {
    event.preventDefault();
    setError("");
    let payments;
    if (splitMode) {
      payments = splitPayments.map(({ payment_method, bank_name, amount, transaction_reference }) => ({
        payment_method,
        bank_name: bank_name || "",
        amount: Number(amount || 0),
        transaction_reference: transaction_reference.trim(),
      }));
      if (payments.some((payment) => !Number.isFinite(payment.amount) || payment.amount <= 0)) {
        setError("Enter an amount greater than zero for every payment method.");
        return;
      }
      const paidCents = payments.reduce(
        (sum, payment) => sum + Math.round(payment.amount * 100),
        0
      );
      if (paidCents !== Math.round(due * 100)) {
        setError("Payment amounts must add up exactly to the total due.");
        return;
      }
      if (payments.some(
        (payment) =>
          payment.payment_method === "MPESA" && !payment.transaction_reference
      )) {
        setError("Enter the M-Pesa transaction reference for each M-Pesa payment.");
        return;
      }
      if (payments.some(
        (payment) =>
          (payment.payment_method === "BANK" && !payment.bank_name) ||
          (payment.payment_method !== "BANK" && payment.bank_name)
      )) {
        setError("Select KCB or Co-op Bank for every bank payment.");
        return;
      }
    }
    const recorded = await runRequest(
      () => api.post("/gas/accessory-sales/create_sale/", {
        location: sale.location,
        customer_name: sale.customer_name,
        customer_phone: sale.customer_phone,
        items: saleItems.map((item) => ({
          accessory: Number(item.accessory),
          quantity: Number(item.quantity),
        })),
        ...(splitMode
          ? { payments }
          : {
              payment_method: sale.payment_method,
              bank_name: sale.bank_name,
              transaction_reference: sale.transaction_reference,
            }),
      }),
      "Gas accessory sale recorded."
    );
    if (recorded) {
      setReceiptSale(accessoryReceipt(recorded));
      setSaleItems([{ accessory: "", quantity: "1" }]);
      setSale((current) => ({
        ...current,
        customer_name: "",
        customer_phone: "",
        transaction_reference: "",
        bank_name: "",
      }));
    }
  };

  const availableItems = activeAccessories.filter(
    (item) => stockFor(item.id, sale.location) > 0
  );
  const totalUnitsOnHand = stockRows.reduce(
    (total, row) => total + Number(row.quantity || 0),
    0
  );
  const changeField = (setter, key, value) =>
    setter((current) => ({ ...current, [key]: value }));

  return (
    <div className="space-y-6">
      {message && <div role="status" className="rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800">{message}</div>}
      {error && <div role="alert" className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800">{error}</div>}

      <div className="grid gap-3 sm:grid-cols-3">
        {[
          { label: "Active accessories", value: activeAccessories.length, detail: "Gas-only catalogue", icon: Flame, tone: "bg-orange-100 text-orange-700" },
          { label: "Units on hand", value: totalUnitsOnHand, detail: "Across all locations", icon: Boxes, tone: "bg-blue-100 text-blue-700" },
          { label: "Standalone sales", value: sales.length, detail: "Recent transactions", icon: ShoppingBag, tone: "bg-emerald-100 text-emerald-700" },
        ].map(({ label, value, detail, icon: Icon, tone }) => (
          <article key={label} className="flex items-center gap-3 rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
            <span className={`grid h-11 w-11 shrink-0 place-items-center rounded-xl ${tone}`}><Icon size={20}/></span>
            <div className="min-w-0">
              <p className="text-xs font-medium text-slate-500">{label}</p>
              <p className="mt-0.5 text-xl font-bold text-slate-900">{Number(value).toLocaleString("en-KE")}</p>
              <p className="text-xs text-slate-500">{detail}</p>
            </div>
          </article>
        ))}
      </div>

      {canManage && (
        <section className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm sm:p-5">
          <div className="mb-5 flex items-center gap-3">
            <span className="grid h-10 w-10 place-items-center rounded-xl bg-orange-100 text-orange-700"><Flame size={19}/></span>
            <div>
              <h2 className="text-lg font-bold text-slate-900">Accessory catalogue</h2>
              <p className="text-sm text-slate-500">Gas accessories have a separate catalogue and stock from electronics.</p>
            </div>
          </div>
          <form onSubmit={saveCatalog} className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
            <label className="text-sm">Item name
              <input required value={catalog.name} onChange={(event) => changeField(setCatalog, "name", event.target.value)} className="mt-1.5 min-h-11 w-full rounded-xl border border-slate-300 px-3 py-2.5 outline-none focus:border-blue-500 focus:ring-4 focus:ring-blue-500/10" placeholder="Burner, regulator, hose" />
            </label>
            <label className="text-sm">SKU (optional)
              <input value={catalog.sku} onChange={(event) => changeField(setCatalog, "sku", event.target.value)} className="mt-1.5 min-h-11 w-full rounded-xl border border-slate-300 px-3 py-2.5 outline-none focus:border-blue-500 focus:ring-4 focus:ring-blue-500/10" />
            </label>
            <label className="text-sm">Type
              <select value={catalog.accessory_type} onChange={(event) => changeField(setCatalog, "accessory_type", event.target.value)} className="mt-1.5 min-h-11 w-full rounded-xl border border-slate-300 bg-white px-3 py-2.5 outline-none focus:border-blue-500 focus:ring-4 focus:ring-blue-500/10">
                {accessoryTypes.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
              </select>
            </label>
            <label className="text-sm">Cylinder fit / variant
              <input value={catalog.compatible_cylinder_size} onChange={(event) => changeField(setCatalog, "compatible_cylinder_size", event.target.value)} className="mt-1.5 min-h-11 w-full rounded-xl border border-slate-300 px-3 py-2.5 outline-none focus:border-blue-500 focus:ring-4 focus:ring-blue-500/10" placeholder="13 kg, 6 kg, or universal" />
            </label>
            <label className="text-sm">Cost price
              <input required type="number" min="0" step="0.01" value={catalog.cost_price} onChange={(event) => changeField(setCatalog, "cost_price", event.target.value)} className="mt-1.5 min-h-11 w-full rounded-xl border border-slate-300 px-3 py-2.5 outline-none focus:border-blue-500 focus:ring-4 focus:ring-blue-500/10" />
            </label>
            <label className="text-sm">Selling price
              <input required type="number" min="0.01" step="0.01" value={catalog.selling_price} onChange={(event) => changeField(setCatalog, "selling_price", event.target.value)} className="mt-1.5 min-h-11 w-full rounded-xl border border-slate-300 px-3 py-2.5 outline-none focus:border-blue-500 focus:ring-4 focus:ring-blue-500/10" />
            </label>
            <label className="text-sm md:col-span-2">Description
              <input value={catalog.description} onChange={(event) => changeField(setCatalog, "description", event.target.value)} className="mt-1.5 min-h-11 w-full rounded-xl border border-slate-300 px-3 py-2.5 outline-none focus:border-blue-500 focus:ring-4 focus:ring-blue-500/10" placeholder="Optional notes or compatibility details" />
            </label>
            <div className="flex items-end gap-2">
              <button disabled={busy} className="inline-flex min-h-11 items-center gap-2 rounded-xl bg-blue-700 px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-blue-800 disabled:opacity-50">
                {editingId ? <PackageCheck size={16}/> : <Plus size={16}/>}
                {editingId ? "Save changes" : "Add accessory"}
              </button>
              {editingId && <button type="button" onClick={() => { setEditingId(null); setCatalog({ name: "", sku: "", accessory_type: "BURNER", compatible_cylinder_size: "", description: "", cost_price: "", selling_price: "" }); }} className="rounded-lg border px-4 py-2.5 text-sm">Cancel</button>}
            </div>
          </form>
        </section>
      )}

      {canReceive && (
        <section className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm sm:p-5">
          <div className="mb-4 flex items-center gap-3">
            <span className="grid h-10 w-10 place-items-center rounded-xl bg-emerald-100 text-emerald-700"><Truck size={19}/></span>
            <div>
              <h2 className="text-lg font-bold text-slate-900">Receive or adjust stock</h2>
              <p className="text-sm text-slate-500">Update accessory quantities for a specific location.</p>
            </div>
          </div>
          <form onSubmit={receiveStock} className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
            <label className="text-sm">Location
              <select required value={receipt.location} onChange={(event) => changeField(setReceipt, "location", event.target.value)} className="mt-1.5 min-h-11 w-full rounded-xl border border-slate-300 bg-white px-3 py-2.5 outline-none focus:border-blue-500 focus:ring-4 focus:ring-blue-500/10">
                <option value="">Select location</option>
                {locations.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
              </select>
            </label>
            <label className="text-sm">Accessory
              <select required value={receipt.accessory} onChange={(event) => changeField(setReceipt, "accessory", event.target.value)} className="mt-1.5 min-h-11 w-full rounded-xl border border-slate-300 bg-white px-3 py-2.5 outline-none focus:border-blue-500 focus:ring-4 focus:ring-blue-500/10">
                <option value="">Select accessory</option>
                {activeAccessories.map((item) => <option key={item.id} value={item.id}>{item.name}{item.compatible_cylinder_size ? ` · ${item.compatible_cylinder_size}` : ""}</option>)}
              </select>
            </label>
            <label className="text-sm">Quantity
              <input required type="number" min="1" step="1" value={receipt.quantity} onChange={(event) => changeField(setReceipt, "quantity", event.target.value)} className="mt-1.5 min-h-11 w-full rounded-xl border border-slate-300 px-3 py-2.5" />
            </label>
            {canManage && <label className="text-sm">Adjustment
              <select value={receipt.direction} onChange={(event) => changeField(setReceipt, "direction", event.target.value)} className="mt-1.5 min-h-11 w-full rounded-xl border border-slate-300 bg-white px-3 py-2.5">
                <option value="ADD">Add stock</option>
                <option value="REMOVE">Remove stock</option>
              </select>
            </label>}
            <label className="text-sm">Unit cost (optional)
              <input type="number" min="0" step="0.01" value={receipt.unit_cost} onChange={(event) => changeField(setReceipt, "unit_cost", event.target.value)} className="mt-1.5 min-h-11 w-full rounded-xl border border-slate-300 px-3 py-2.5" />
            </label>
            <label className="text-sm">Invoice / reference
              <input value={receipt.reference} onChange={(event) => changeField(setReceipt, "reference", event.target.value)} className="mt-1.5 min-h-11 w-full rounded-xl border border-slate-300 px-3 py-2.5" />
            </label>
            <label className="text-sm">Notes
              <input value={receipt.notes} onChange={(event) => changeField(setReceipt, "notes", event.target.value)} className="mt-1.5 min-h-11 w-full rounded-xl border border-slate-300 px-3 py-2.5" />
            </label>
            <div className="flex items-end"><button disabled={busy} className="inline-flex min-h-11 items-center gap-2 rounded-xl bg-emerald-700 px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-emerald-800 disabled:opacity-50"><PackageCheck size={16}/>{canManage && receipt.direction === "REMOVE" ? "Adjust stock" : "Receive stock"}</button></div>
          </form>
        </section>
      )}

      {canReceive && (
        <section className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm sm:p-5">
          <div className="mb-4 flex items-center gap-3">
            <span className="grid h-10 w-10 place-items-center rounded-xl bg-blue-100 text-blue-700"><ShoppingBag size={19}/></span>
            <div>
              <h2 className="text-lg font-bold text-slate-900">Sell gas accessories</h2>
              <p className="text-sm text-slate-500">Build a multi-item sale from available stock.</p>
            </div>
          </div>
          <form onSubmit={sellAccessories} className="mt-4 space-y-4">
            <div className="grid gap-3 md:grid-cols-3">
              <label className="text-sm">Location
                <select required value={sale.location} onChange={(event) => {
                  changeField(setSale, "location", event.target.value);
                  setSaleItems([{ accessory: "", quantity: "1" }]);
                }} className="mt-1.5 min-h-11 w-full rounded-xl border border-slate-300 bg-white px-3 py-2.5 outline-none focus:border-blue-500 focus:ring-4 focus:ring-blue-500/10">
                  <option value="">Select location</option>
                  {locations.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
                </select>
              </label>
              <label className="text-sm">Customer name (optional)
                <input value={sale.customer_name} onChange={(event) => changeField(setSale, "customer_name", event.target.value)} className="mt-1.5 min-h-11 w-full rounded-xl border border-slate-300 px-3 py-2.5" />
              </label>
              <label className="text-sm">Customer phone (optional)
                <input value={sale.customer_phone} onChange={(event) => changeField(setSale, "customer_phone", event.target.value)} className="mt-1.5 min-h-11 w-full rounded-xl border border-slate-300 px-3 py-2.5" />
              </label>
            </div>
            {saleItems.map((item, index) => {
              const selected = accessories.find(
                (candidate) => String(candidate.id) === String(item.accessory)
              );
              const used = saleItems.filter((_, row) => row !== index).map((row) => String(row.accessory));
              return (
                <div key={index} className="grid items-end gap-3 rounded-xl border border-slate-200 bg-slate-50/60 p-3 sm:grid-cols-[1fr_150px_auto]">
                  <label className="text-sm">Accessory
                    <select required value={item.accessory} onChange={(event) => setSaleItems((current) => current.map((row, rowIndex) => rowIndex === index ? { ...row, accessory: event.target.value } : row))} className="mt-1.5 min-h-11 w-full rounded-xl border border-slate-300 bg-white px-3 py-2.5">
                      <option value="">Select in-stock accessory</option>
                      {availableItems.filter((option) => !used.includes(String(option.id)) || String(option.id) === String(item.accessory)).map((option) => (
                        <option key={option.id} value={option.id}>
                          {option.name}{option.compatible_cylinder_size ? ` · ${option.compatible_cylinder_size}` : ""} · {stockFor(option.id, sale.location)} available · {money(option.selling_price)}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="text-sm">Quantity
                    <input required type="number" min="1" max={selected ? stockFor(selected.id, sale.location) : undefined} step="1" value={item.quantity} onChange={(event) => setSaleItems((current) => current.map((row, rowIndex) => rowIndex === index ? { ...row, quantity: event.target.value } : row))} className="mt-1.5 min-h-11 w-full rounded-xl border border-slate-300 bg-white px-3 py-2.5" />
                  </label>
                  {saleItems.length > 1 && <button type="button" onClick={() => setSaleItems((current) => current.filter((_, rowIndex) => rowIndex !== index))} className="rounded-lg border px-3 py-2.5 text-sm text-red-700">Remove</button>}
                </div>
              );
            })}
            <button type="button" onClick={() => setSaleItems((current) => [...current, { accessory: "", quantity: "1" }])} className="inline-flex min-h-10 items-center gap-2 rounded-lg border border-blue-200 px-3 py-2 text-sm font-medium text-blue-700 transition hover:bg-blue-50"><Plus size={15}/>Add another item</button>
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl bg-slate-900 p-4 text-sm text-white">
              <span className="text-slate-300">{saleItems.length} {saleItems.length === 1 ? "item" : "items"} · Subtotal {money(subtotal)}</span>
              <span className="text-lg font-bold">Amount due: {money(due)}</span>
            </div>
            <div className="rounded-xl border p-3">
              <label className="flex items-center gap-2 text-sm font-medium">
                <input type="checkbox" checked={splitMode} onChange={(event) => {
                  setSplitMode(event.target.checked);
                  if (event.target.checked) setSplitPayments([newPayment("CASH", due.toFixed(2))]);
                }} />
                Split payment across methods
              </label>
              {splitMode ? (
                <div className="mt-3 space-y-3">
                  {splitPayments.map((payment) => (
                    <div key={payment.id} className="grid gap-2 sm:grid-cols-[1.4fr_1fr_1fr_1fr_auto]">
                      <select value={payment.payment_method} onChange={(event) => setSplitPayments((current) => current.map((row) => row.id === payment.id ? { ...row, payment_method: event.target.value, bank_name: event.target.value === "BANK" ? row.bank_name : "" } : row))} className="rounded-lg border p-2.5">
                        {paymentOptions.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
                      </select>
                      <input type="number" min="0.01" step="0.01" value={payment.amount} onChange={(event) => setSplitPayments((current) => current.map((row) => row.id === payment.id ? { ...row, amount: event.target.value } : row))} className="rounded-lg border p-2.5" aria-label="Payment amount" />
                      {payment.payment_method === "BANK" && <select required value={payment.bank_name} onChange={(event) => setSplitPayments((current) => current.map((row) => row.id === payment.id ? { ...row, bank_name: event.target.value } : row))} className="rounded-lg border p-2.5" aria-label="Bank">
                        <option value="">Select bank</option>
                        {bankOptions.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
                      </select>}
                      {payment.payment_method !== "CASH" && <input required={payment.payment_method === "MPESA"} value={payment.transaction_reference} onChange={(event) => setSplitPayments((current) => current.map((row) => row.id === payment.id ? { ...row, transaction_reference: event.target.value } : row))} className="rounded-lg border p-2.5" placeholder="Transaction reference" />}
                      {splitPayments.length > 1 && <button type="button" onClick={() => setSplitPayments((current) => current.filter((row) => row.id !== payment.id))} className="px-2 text-sm text-red-700">Remove</button>}
                    </div>
                  ))}
                  <button type="button" onClick={() => {
                    const allocated = splitPayments.reduce((sum, item) => sum + Number(item.amount || 0), 0);
                    setSplitPayments((current) => [...current, newPayment("BANK", Math.max(0, due - allocated).toFixed(2))]);
                  }} className="text-sm text-blue-700">Add payment method</button>
                </div>
              ) : (
                <div className="mt-3 grid gap-3 sm:grid-cols-2">
                  <label className="text-sm">Payment method
                    <select required value={sale.payment_method} onChange={(event) => setSale((current) => ({ ...current, payment_method: event.target.value, bank_name: event.target.value === "BANK" ? current.bank_name : "" }))} className="mt-1 w-full rounded-lg border p-2.5">
                      {paymentOptions.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
                    </select>
                  </label>
                  {sale.payment_method === "BANK" && <label className="text-sm">Bank
                    <select required value={sale.bank_name} onChange={(event) => changeField(setSale, "bank_name", event.target.value)} className="mt-1 w-full rounded-lg border p-2.5">
                    <option value="">Select bank</option>
                    {bankOptions.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
                    </select>
                  </label>}
                  {sale.payment_method !== "CASH" && <label className="text-sm">Transaction reference
                    <input required={sale.payment_method === "MPESA"} value={sale.transaction_reference} onChange={(event) => changeField(setSale, "transaction_reference", event.target.value)} className="mt-1 w-full rounded-lg border p-2.5" />
                  </label>}
                </div>
              )}
            </div>
            <button disabled={busy || !sale.location || !saleItems.length} className="rounded-lg bg-blue-700 px-4 py-2.5 text-sm font-semibold text-white disabled:opacity-50">Record accessory sale</button>
          </form>
        </section>
      )}

      <section className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 px-5 py-4">
          <div>
            <h2 className="text-lg font-bold text-slate-900">Accessory stock by location</h2>
            <p className="mt-1 text-sm text-slate-500">On-hand quantities, compatibility, and selling prices.</p>
          </div>
          <span className="rounded-full bg-slate-100 px-3 py-1 text-xs font-semibold text-slate-600">{stockRows.length} stock rows</span>
        </div>
        <div className="overflow-x-auto">
          <table className="min-w-full text-left text-sm">
            <thead className="bg-slate-50 text-xs font-semibold uppercase tracking-wide text-slate-500"><tr>{["Accessory", "Type", "Variant", "SKU", "Location", "On hand", "Selling price", ...(canManage ? ["Actions"] : [])].map((heading) => <th key={heading} className="whitespace-nowrap px-4 py-3">{heading}</th>)}</tr></thead>
            <tbody>
              {stockRows.map((row) => {
                const item = accessories.find((accessory) => String(accessory.id) === String(row.accessory));
                if (!item) return null;
                return <tr key={row.id} className="border-t">
                  <td className="px-4 py-3 font-medium">{row.accessory_name}</td>
                  <td className="px-4 py-3">{item.accessory_type}</td>
                  <td className="px-4 py-3">{row.compatible_cylinder_size || "—"}</td>
                  <td className="px-4 py-3">{row.accessory_sku || "—"}</td>
                  <td className="px-4 py-3">{row.location_name}</td>
                  <td className="px-4 py-3"><span className={`inline-flex min-w-9 justify-center rounded-full px-2.5 py-1 text-xs font-semibold ${row.quantity > 0 ? "bg-emerald-50 text-emerald-700" : "bg-slate-100 text-slate-500"}`}>{row.quantity}</span></td>
                  <td className="px-4 py-3">{money(row.selling_price)}</td>
                  {canManage && <td className="px-4 py-3"><button type="button" onClick={() => { setEditingId(item.id); setCatalog({ name: item.name, sku: item.sku || "", accessory_type: item.accessory_type, compatible_cylinder_size: item.compatible_cylinder_size || "", description: item.description || "", cost_price: item.cost_price, selling_price: item.selling_price }); window.scrollTo({ top: 0, behavior: "smooth" }); }} className="text-blue-700">Edit</button></td>}
                </tr>;
              })}
              {!stockRows.length && <tr><td colSpan={canManage ? 8 : 7} className="px-4 py-4 text-slate-500">Add a gas accessory and a stock location to begin tracking inventory.</td></tr>}
            </tbody>
          </table>
        </div>
      </section>

      <section className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm">
        <div className="border-b border-slate-100 px-5 py-4">
          <h2 className="text-lg font-bold text-slate-900">Recent stock movements</h2>
          <p className="mt-1 text-sm text-slate-500">A traceable record of accessory receipts and adjustments.</p>
        </div>
        <div className="overflow-x-auto">
          <table className="min-w-full text-left text-sm">
            <thead className="bg-slate-50 text-xs font-semibold uppercase tracking-wide text-slate-500"><tr>{["Date", "Type", "Accessory", "Location", "Change", "Balance", "Reference"].map((heading) => <th key={heading} className="whitespace-nowrap px-4 py-3">{heading}</th>)}</tr></thead>
            <tbody>{movements.slice(0, 100).map((row) => <tr key={row.id} className="border-t border-slate-100 transition hover:bg-slate-50"><td className="whitespace-nowrap px-4 py-3">{new Date(row.created_at).toLocaleString()}</td><td className="px-4 py-3">{row.movement_type}</td><td className="px-4 py-3 font-medium text-slate-800">{row.accessory_name}</td><td className="px-4 py-3">{row.location_name}</td><td className={`px-4 py-3 font-semibold ${row.quantity_delta > 0 ? "text-emerald-700" : "text-red-700"}`}>{row.quantity_delta > 0 ? "+" : ""}{row.quantity_delta}</td><td className="px-4 py-3">{row.quantity_after}</td><td className="px-4 py-3">{row.reference || "—"}</td></tr>)}
              {!movements.length && <tr><td colSpan="7" className="px-4 py-4 text-slate-500">No accessory movements recorded.</td></tr>}
            </tbody>
          </table>
        </div>
      </section>

      <section className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 px-5 py-4">
          <div>
            <h2 className="text-lg font-bold text-slate-900">Standalone accessory sales</h2>
            <p className="mt-1 text-sm text-slate-500">Accessory-only purchases with their receipt history.</p>
          </div>
          <span className="rounded-full bg-blue-50 px-3 py-1 text-xs font-semibold text-blue-700">{sales.length} sales</span>
        </div>
        <div className="overflow-x-auto">
          <table className="min-w-full text-left text-sm">
            <thead className="bg-slate-50 text-xs font-semibold uppercase tracking-wide text-slate-500"><tr>{["Date", "Reference", "Location", "Items", "Total", "Payment / amount", "Actions"].map((heading) => <th key={heading} className="whitespace-nowrap px-4 py-3">{heading}</th>)}</tr></thead>
            <tbody>{sales.map((item) => <tr key={item.id} className="border-t border-slate-100 transition hover:bg-slate-50"><td className="whitespace-nowrap px-4 py-3">{new Date(item.created_at).toLocaleString()}</td><td className="px-4 py-3 font-medium text-slate-800">{item.reference}</td><td className="px-4 py-3">{item.location_name}</td><td className="max-w-sm px-4 py-3">{(item.items || []).map((line) => `${line.accessory_name} × ${line.quantity}`).join(", ")}</td><td className="whitespace-nowrap px-4 py-3 font-semibold text-slate-900">{money(item.total_amount)}</td><td className="px-4 py-3">{paymentDetails(item).length ? <div className="space-y-1">{paymentDetails(item).map((payment, index) => <div key={`${payment.payment_method}-${index}`} className="whitespace-nowrap">            {paymentMethodLabel(payment.payment_method, payment.bank_name)} · <span className="font-semibold">{money(payment.amount)}</span></div>)}</div> : "—"}</td><td className="px-4 py-3"><button type="button" onClick={() => setReceiptSale(accessoryReceipt(item))} className="whitespace-nowrap rounded-lg px-2 py-1 font-medium text-blue-700 transition hover:bg-blue-50">Print receipt</button></td></tr>)}
              {!sales.length && <tr><td colSpan="7" className="px-4 py-4 text-slate-500">No standalone accessory sales yet.</td></tr>}
            </tbody>
          </table>
        </div>
      </section>
      {receiptSale && <ReceiptPreview sale={receiptSale} onClose={() => setReceiptSale(null)} />}
    </div>
  );
}
