import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import api from "../../api/axios";
import webLogo from "../../../assets/branding/Electronics POS Web logo.png";

const money = (value) =>
  new Intl.NumberFormat("en-KE", {
    style: "currency",
    currency: "KES",
    minimumFractionDigits: 2,
  }).format(Number(value || 0));

const dateTime = (value) => {
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? "—"
    : date.toLocaleString("en-KE", {
        dateStyle: "medium",
        timeStyle: "short",
      });
};

export default function PublicReceipt() {
  const { token } = useParams();
  const [result, setResult] = useState(null);
  const currentResult = result?.token === token ? result : null;
  const receipt = currentResult?.receipt;
  const loading = !currentResult;
  const unavailable = currentResult?.unavailable;

  useEffect(() => {
    let active = true;
    api.get(`/sales/public-receipts/${encodeURIComponent(token)}/`, {
      skipAuth: true,
    })
      .then((response) => {
        if (active) setResult({ token, receipt: response.data });
      })
      .catch(() => {
        if (active) setResult({ token, unavailable: true });
      });

    return () => {
      active = false;
    };
  }, [token]);

  useEffect(() => {
    const existingMeta = document.head.querySelector('meta[name="robots"]');
    const meta = existingMeta || document.createElement("meta");
    const previousContent = meta.content;
    meta.name = "robots";
    meta.content = "noindex,nofollow";
    if (!existingMeta) document.head.appendChild(meta);
    return () => {
      if (existingMeta) {
        meta.content = previousContent;
      } else {
        meta.remove();
      }
    };
  }, []);

  if (loading) {
    return (
      <main className="grid min-h-[50vh] place-items-center px-4">
        <p className="text-sm text-slate-500">Loading receipt...</p>
      </main>
    );
  }

  if (unavailable || !receipt) {
    return (
      <main className="mx-auto max-w-xl px-4 py-16 text-center">
        <h1 className="text-2xl font-bold text-slate-900">Receipt unavailable</h1>
        <p className="mt-3 text-sm text-slate-600">
          This receipt link is invalid, expired, or no longer available.
        </p>
      </main>
    );
  }

  return (
    <main className="mx-auto max-w-3xl px-4 py-8 sm:px-6">
      <article className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm">
        <header className="flex flex-wrap items-center justify-between gap-4 border-b border-slate-100 p-5 sm:p-7">
          <div>
            <p className="text-xs font-semibold uppercase tracking-wide text-blue-700">
              {receipt.receipt_type}
            </p>
            <h1 className="mt-1 text-2xl font-bold text-slate-900">
              Receipt details
            </h1>
            <p className="mt-1 break-all text-sm text-slate-500">
              {receipt.reference}
            </p>
          </div>
          <button
            type="button"
            onClick={() => window.print()}
            className="rounded-lg bg-blue-700 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-800 print:hidden"
          >
            Print receipt
          </button>
        </header>

        <div className="space-y-6 p-5 sm:p-7">
          <div className="flex justify-center border-b border-slate-100 pb-5">
            <img src={webLogo} alt="Electronics POS" className="h-16 max-w-64 object-contain" />
          </div>

          <dl className="grid gap-4 text-sm sm:grid-cols-2">
            <div>
              <dt className="text-slate-500">Date</dt>
              <dd className="mt-1 font-medium text-slate-900">{dateTime(receipt.created_at)}</dd>
            </div>
            <div>
              <dt className="text-slate-500">Cashier</dt>
              <dd className="mt-1 font-medium text-slate-900">{receipt.cashier_name || "—"}</dd>
            </div>
            <div>
              <dt className="text-slate-500">Location</dt>
              <dd className="mt-1 font-medium text-slate-900">{receipt.location_name || "—"}</dd>
            </div>
            <div>
              <dt className="text-slate-500">Customer</dt>
              <dd className="mt-1 font-medium text-slate-900">{receipt.customer_name || "Walk-in customer"}</dd>
            </div>
            <div>
              <dt className="text-slate-500">Customer phone</dt>
              <dd className="mt-1 font-medium text-slate-900">{receipt.customer_phone || "—"}</dd>
            </div>
          </dl>

          <div className="overflow-x-auto rounded-xl border border-slate-200">
            <table className="w-full min-w-[520px] text-left text-sm">
              <thead className="bg-slate-50 text-xs uppercase text-slate-500">
                <tr>
                  <th className="px-4 py-3">Item</th>
                  <th className="px-4 py-3 text-right">Qty</th>
                  <th className="px-4 py-3 text-right">Unit price</th>
                  <th className="px-4 py-3 text-right">Amount</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {(receipt.items || []).map((item, index) => (
                  <tr key={item.id || `${item.product_name}-${index}`}>
                    <td className="px-4 py-3">
                      <p className="font-medium text-slate-900">{item.product_name}</p>
                      {item.sku && <p className="mt-1 text-xs text-slate-500">SKU: {item.sku}</p>}
                    </td>
                    <td className="px-4 py-3 text-right">{item.quantity}</td>
                    <td className="px-4 py-3 text-right">{money(item.unit_price)}</td>
                    <td className="px-4 py-3 text-right font-medium">{money(item.line_total)}</td>
                  </tr>
                ))}
                {!receipt.items?.length && (
                  <tr>
                    <td colSpan="4" className="px-4 py-5 text-center text-slate-500">
                      No receipt items were recorded.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>

          <div className="ml-auto max-w-sm space-y-2 text-sm">
            <div className="flex justify-between gap-4">
              <span className="text-slate-500">Subtotal</span>
              <span>{money(receipt.subtotal)}</span>
            </div>
            <div className="flex justify-between gap-4">
              <span className="text-slate-500">Discount</span>
              <span>{money(receipt.discount_amount)}</span>
            </div>
            <div className="flex justify-between gap-4">
              <span className="text-slate-500">Tax</span>
              <span>{money(receipt.tax_amount)}</span>
            </div>
            <div className="flex justify-between gap-4 border-t border-slate-200 pt-3 text-base font-bold text-slate-900">
              <span>Total</span>
              <span>{money(receipt.total_amount)}</span>
            </div>
          </div>

          <section className="border-t border-slate-100 pt-5">
            <h2 className="font-semibold text-slate-900">Payment(s)</h2>
            {(receipt.payments || []).length ? (
              <div className="mt-3 space-y-3">
                {receipt.payments.map((payment, index) => (
                  <div
                    key={payment.id || `${payment.payment_method}-${index}`}
                    className="flex flex-wrap items-start justify-between gap-2 text-sm"
                  >
                    <div>
                      <p className="font-medium text-slate-800">{payment.payment_method}</p>
                      {payment.transaction_reference && (
                        <p className="mt-1 break-all text-xs text-slate-500">
                          Reference: {payment.transaction_reference}
                        </p>
                      )}
                    </div>
                    <p className="font-semibold text-slate-900">{money(payment.amount)}</p>
                  </div>
                ))}
              </div>
            ) : (
              <p className="mt-2 text-sm text-slate-500">No payment details recorded.</p>
            )}
          </section>

          <p className="border-t border-slate-100 pt-4 text-center text-xs text-slate-500">
            This receipt was retrieved securely from Electronics POS.
          </p>
        </div>
      </article>
    </main>
  );
}
