
import { useCallback, useEffect, useState } from "react";
import api from "../../api/axios";
import {
  RefreshCw, Download, BarChart3, Package,
  ShoppingCart, TrendingUp, AlertCircle, FileText
} from "lucide-react";

const DEFAULT_REPORT_DATE = "2026-12-02";

const money = (value) =>
  `KSh ${Number(value || 0).toLocaleString("en-KE", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2
  })}`;

const escapeHtml = (value) =>
  String(value ?? "").replace(/[&<>"']/g, (character) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;"
  })[character]);

const formatDateTime = (value) =>
  new Date(value).toLocaleString("en-KE", {
    timeZone: "Africa/Nairobi",
    dateStyle: "medium",
    timeStyle: "medium"
  });

const paymentLabel = (method, bankName) => ({
  BANK: bankName
    ? `Bank · ${{ KCB: "KCB", COOP_BANK: "Co-op Bank" }[bankName] || bankName}`
    : "Bank (not specified)",
  MPESA: "M-Pesa",
  CASH: "Cash",
  CARD: "Card",
  NOT_RECORDED: "Not recorded"
}[method] || method);

const formatLabel = (value) =>
  String(value)
    .replaceAll("_", " ")
    .replace(/\b\w/g, (letter) => letter.toUpperCase());

function findMetrics(data, prefix = "") {
  const output = [];

  if (!data || typeof data !== "object") return output;

  Object.entries(data).forEach(([key, value]) => {
    const label = prefix
      ? `${prefix} / ${formatLabel(key)}`
      : formatLabel(key);

    if (
      value === null ||
      ["string", "number", "boolean"].includes(typeof value)
    ) {
      const displayValue =
        value === null && ["date_from", "date_to"].includes(key)
          ? "All time"
          : value === null
          ? "Not available"
          : value;
      output.push({ label, value: displayValue });
    } else if (Array.isArray(value)) {
      output.push({
        label,
        value: `${value.length} records`,
        array: value
      });
    } else if (typeof value === "object") {
      output.push(...findMetrics(value, label));
    }
  });

  return output;
}

function formatMetricValue(value, label) {
  const isMoney = /revenue|refund|amount|profit|discount|tax|invoiced|paid|outstanding|overdue|estimated cost value/i.test(
    label
  );
  const numericValue =
    typeof value === "number"
      ? value
      : typeof value === "string" &&
        value.trim() !== "" &&
        Number.isFinite(Number(value))
      ? Number(value)
      : null;

  if (numericValue === null) return String(value);
  if (isMoney) return money(numericValue);
  return numericValue.toLocaleString("en-KE", { maximumFractionDigits: 3 });
}

function downloadCSV(filename, rows) {
  if (!rows.length) return;

  const headers = Object.keys(rows[0]);

  const escapeCSV = (value) => {
    const text = String(value ?? "");
    return `"${text.replaceAll('"', '""')}"`;
  };

  const csv = [
    headers.map(escapeCSV).join(","),
    ...rows.map((row) =>
      headers.map((header) => escapeCSV(row[header])).join(",")
    )
  ].join("\n");

  const blob = new Blob(["\uFEFF" + csv], {
    type: "text/csv;charset=utf-8;"
  });

  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");

  link.href = url;
  link.download = filename;
  link.click();

  URL.revokeObjectURL(url);
}

function ReportSection({ title, icon: Icon, data, loading, error }) {
  const metrics = findMetrics(data);

  return (
    <section className="overflow-hidden rounded-xl border bg-white">
      <div className="flex items-center justify-between border-b p-5">
        <div className="flex items-center gap-3">
          <div className="rounded-lg bg-blue-50 p-2 text-blue-700">
            <Icon size={20} />
          </div>
          <h2 className="font-semibold text-gray-900">{title}</h2>
        </div>

        {data && (
          <button
            onClick={() =>
              downloadCSV(
                `${title.toLowerCase().replaceAll(" ", "_")}.csv`,
                metrics.map((item) => ({
                  Metric: item.label,
                  Value: item.value
                }))
              )
            }
            className="inline-flex items-center gap-2 rounded-lg border px-3 py-2 text-xs font-medium hover:bg-gray-50"
          >
            <Download size={14} />
            Export CSV
          </button>
        )}
      </div>

      <div className="p-5">
        {loading ? (
          <p className="text-sm text-gray-500">Loading report...</p>
        ) : error ? (
          <div className="flex gap-2 text-sm text-red-600">
            <AlertCircle size={17} />
            <span>{error}</span>
          </div>
        ) : !data ? (
          <p className="text-sm text-gray-500">No report data available.</p>
        ) : metrics.length === 0 ? (
          <p className="text-sm text-gray-500">The report returned no metrics.</p>
        ) : (
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {metrics.map((metric, index) => (
              <div
                key={`${metric.label}-${index}`}
                className="rounded-lg bg-gray-50 p-4"
              >
                <p className="text-xs font-medium text-gray-500">
                  {metric.label}
                </p>
                <p className="mt-2 break-words text-lg font-bold text-gray-900">
                  {formatMetricValue(metric.value, metric.label)}
                </p>
              </div>
            ))}
          </div>
        )}
      </div>
    </section>
  );
}

export default function Reports() {
  const [dashboard, setDashboard] = useState(null);
  const [inventory, setInventory] = useState(null);
  const [purchasing, setPurchasing] = useState(null);
  const [salesHistory, setSalesHistory] = useState(null);
  const [salesDateFrom, setSalesDateFrom] = useState(DEFAULT_REPORT_DATE);
  const [salesDateTo, setSalesDateTo] = useState(DEFAULT_REPORT_DATE);

  const [loading, setLoading] = useState(true);
  const [errors, setErrors] = useState({});
  const [salesHistoryLoading, setSalesHistoryLoading] = useState(false);
  const [salesHistoryError, setSalesHistoryError] = useState("");

  const loadReports = async () => {
    setLoading(true);
    setErrors({});

    const requests = [
      {
        key: "dashboard",
        url: "/reports/dashboard/",
        setter: setDashboard
      },
      {
        key: "inventory",
        url: "/reports/inventory/",
        setter: setInventory
      },
      {
        key: "purchasing",
        url: "/reports/purchasing/",
        setter: setPurchasing
      }
    ];

    await Promise.all(
      requests.map(async (request) => {
        try {
          const response = await api.get(request.url);
          request.setter(response.data);
        } catch (error) {
          request.setter(null);

          setErrors((current) => ({
            ...current,
            [request.key]:
              error.response?.data?.detail ||
              error.response?.data?.message ||
              `Unable to load ${request.key} report.`
          }));
        }
      })
    );

    setLoading(false);
  };

  useEffect(() => {
    loadReports();
  }, []);

  const loadSalesHistory = useCallback(async (dateFrom, dateTo) => {
    setSalesHistoryLoading(true);
    setSalesHistoryError("");

    try {
      const response = await api.get("/reports/sales-history/", {
        params: {
          date_from: dateFrom || undefined,
          date_to: dateTo || undefined
        }
      });
      setSalesHistory(response.data);
    } catch (error) {
      setSalesHistory(null);
      setSalesHistoryError(
        error.response?.data?.error ||
        error.response?.data?.detail ||
        "Unable to load sales history."
      );
    } finally {
      setSalesHistoryLoading(false);
    }
  }, []);

  useEffect(() => {
    loadSalesHistory(DEFAULT_REPORT_DATE, DEFAULT_REPORT_DATE);
  }, [loadSalesHistory]);

  const printSalesHistory = () => {
    if (!salesHistory?.transactions?.length) return;

    const printWindow = window.open("", "_blank");
    if (!printWindow) {
      setSalesHistoryError("Allow pop-ups to generate the sales PDF.");
      return;
    }

    const transactions = salesHistory.transactions;
    const total = transactions.reduce(
      (sum, transaction) => sum + Number(transaction.amount || 0),
      0
    );
    const rows = transactions.map((transaction) => {
      const items = transaction.items
        .map((item) =>
          `${escapeHtml(item.quantity)} × ${escapeHtml(item.name)}`
        )
        .join("<br>");
      const payments = transaction.payments
        .map((payment) =>
          `${escapeHtml(paymentLabel(payment.method, payment.bank_name))} · ${escapeHtml(money(payment.amount))}`
        )
        .join("<br>");

      return `<tr>
        <td>${escapeHtml(formatDateTime(transaction.date_time))}</td>
        <td><strong>${escapeHtml(transaction.sector)}</strong><br>${escapeHtml(transaction.type)}</td>
        <td class="reference">${escapeHtml(transaction.reference)}</td>
        <td>${escapeHtml(transaction.cashier)}<br><span>${escapeHtml(transaction.location)}</span></td>
        <td>${items || "—"}</td>
        <td>${payments || "—"}</td>
        <td class="amount">${escapeHtml(money(transaction.amount))}</td>
      </tr>`;
    }).join("");

    printWindow.document.open();
    printWindow.document.write(`<!doctype html>
      <html lang="en">
        <head>
          <meta charset="utf-8">
          <title>Sales history report</title>
          <style>
            @page { size: A4 landscape; margin: 12mm; }
            * { box-sizing: border-box; }
            body { color: #172033; font: 10px "Trebuchet MS", Arial, sans-serif; }
            header { border-bottom: 3px solid #1d4ed8; margin-bottom: 18px; padding-bottom: 12px; }
            h1 { color: #14213d; font: 700 25px Georgia, Cambria, serif; margin: 0 0 6px; }
            .subtitle { color: #526179; font-size: 11px; }
            .summary { color: #14213d; font: 700 12px Georgia, Cambria, serif; margin-top: 12px; }
            table { border-collapse: collapse; table-layout: fixed; width: 100%; }
            th { background: #14213d; color: white; font-size: 9px; letter-spacing: .04em; padding: 8px 6px; text-align: left; text-transform: uppercase; }
            td { border-bottom: 1px solid #dbe2ec; line-height: 1.45; overflow-wrap: anywhere; padding: 7px 6px; vertical-align: top; }
            tbody tr:nth-child(even) { background: #f3f6fb; }
            th:nth-child(1) { width: 14%; }
            th:nth-child(2) { width: 12%; }
            th:nth-child(3) { width: 18%; }
            th:nth-child(4) { width: 17%; }
            th:nth-child(5) { width: 17%; }
            th:nth-child(6) { width: 14%; }
            th:nth-child(7) { width: 12%; }
            .reference { font-family: Consolas, monospace; font-size: 9px; }
            .amount { font-weight: 700; text-align: right; white-space: nowrap; }
            span { color: #526179; }
            tfoot td { border-top: 2px solid #14213d; font-weight: 700; }
            .footer { color: #64748b; font-size: 8px; margin-top: 12px; text-align: right; }
            tr { break-inside: avoid; }
          </style>
        </head>
        <body>
          <header>
            <h1>Sales History</h1>
            <div class="subtitle">Period: ${escapeHtml(salesDateFrom || "All dates")} to ${escapeHtml(salesDateTo || "All dates")} · Electronics and Gas &amp; LPG</div>
            <div class="summary">${transactions.length.toLocaleString("en-KE")} transactions · Total sales ${escapeHtml(money(total))}</div>
          </header>
          <table>
            <thead><tr><th>Date &amp; time</th><th>Sector / type</th><th>Reference</th><th>Cashier / location</th><th>Items / quantity</th><th>Payment details</th><th>Sale amount</th></tr></thead>
            <tbody>${rows}</tbody>
            <tfoot><tr><td colspan="6">Total sales</td><td class="amount">${escapeHtml(money(total))}</td></tr></tfoot>
          </table>
          <div class="footer">Generated ${escapeHtml(new Date().toLocaleString("en-KE", { timeZone: "Africa/Nairobi" }))}</div>
        </body>
      </html>`);
    printWindow.document.close();
    printWindow.focus();
    printWindow.setTimeout(() => {
      printWindow.print();
    }, 250);
  };

  const dashboardMetrics = findMetrics(dashboard);

  const findValue = (keywords) => {
    const match = dashboardMetrics.find((metric) =>
      keywords.some((keyword) =>
        metric.label.toLowerCase().includes(keyword)
      )
    );

    return match?.value;
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
        <div>
          <h1 className="text-2xl font-bold text-gray-900">
            Reports & Analytics
          </h1>
          <p className="text-sm text-gray-500">
            Monitor business performance, inventory and purchasing.
          </p>
        </div>

        <button
          onClick={loadReports}
          disabled={loading}
          className="inline-flex items-center justify-center gap-2 rounded-lg border bg-white px-4 py-2.5 text-sm font-medium hover:bg-gray-50 disabled:opacity-50"
        >
          <RefreshCw size={16} />
          Refresh Reports
        </button>
      </div>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <div className="rounded-xl border bg-white p-5">
          <div className="flex items-center justify-between">
            <p className="text-sm text-gray-500">Sales-related metric</p>
            <TrendingUp className="text-green-600" />
          </div>
          <p className="mt-2 text-xl font-bold">
            {findValue(["sales today", "today sales", "total sales"]) !== undefined
              ? money(findValue(["sales today", "today sales", "total sales"]))
              : "See report"}
          </p>
        </div>

        <div className="rounded-xl border bg-white p-5">
          <div className="flex items-center justify-between">
            <p className="text-sm text-gray-500">Inventory metric</p>
            <Package className="text-blue-600" />
          </div>
          <p className="mt-2 text-xl font-bold">
            {findValue(["total products", "product count", "stock items"]) !== undefined
              ? Number(findValue(["total products", "product count", "stock items"])).toLocaleString("en-KE")
              : "See report"}
          </p>
        </div>

        <div className="rounded-xl border bg-white p-5">
          <div className="flex items-center justify-between">
            <p className="text-sm text-gray-500">Purchasing metric</p>
            <ShoppingCart className="text-purple-600" />
          </div>
          <p className="mt-2 text-xl font-bold">
            {findValue(["purchase total", "total purchases", "purchase amount"]) !== undefined
              ? money(findValue(["purchase total", "total purchases", "purchase amount"]))
              : "See report"}
          </p>
        </div>

        <div className="rounded-xl border bg-white p-5">
          <div className="flex items-center justify-between">
            <p className="text-sm text-gray-500">Profit metric</p>
            <BarChart3 className="text-orange-600" />
          </div>
          <p className="mt-2 text-xl font-bold">
            {findValue(["gross profit", "total profit", "net profit"]) !== undefined
              ? money(findValue(["gross profit", "total profit", "net profit"]))
              : "See report"}
          </p>
        </div>
      </div>

      <ReportSection
        title="Business Dashboard"
        icon={BarChart3}
        data={dashboard}
        loading={loading}
        error={errors.dashboard}
      />

      <ReportSection
        title="Inventory Report"
        icon={Package}
        data={inventory}
        loading={loading}
        error={errors.inventory}
      />

      <ReportSection
        title="Purchasing Report"
        icon={ShoppingCart}
        data={purchasing}
        loading={loading}
        error={errors.purchasing}
      />

      <section className="overflow-hidden rounded-xl border bg-white">
        <div className="flex flex-col justify-between gap-4 border-b p-5 lg:flex-row lg:items-center">
          <div className="flex items-center gap-3">
            <div className="rounded-lg bg-blue-50 p-2 text-blue-700">
              <FileText size={20} />
            </div>
            <div>
              <h2 className="font-semibold text-gray-900">Sales History PDF</h2>
              <p className="text-sm text-gray-500">
                Export electronics and gas sales with payment details. Customer names are excluded.
              </p>
            </div>
          </div>
          <div className="flex flex-wrap items-end gap-2">
            <label className="grid gap-1 text-xs font-medium text-gray-600">
              From
              <input
                type="date"
                value={salesDateFrom}
                onChange={(event) => setSalesDateFrom(event.target.value)}
                className="rounded-lg border px-3 py-2 text-sm text-gray-900"
              />
            </label>
            <label className="grid gap-1 text-xs font-medium text-gray-600">
              To
              <input
                type="date"
                value={salesDateTo}
                onChange={(event) => setSalesDateTo(event.target.value)}
                className="rounded-lg border px-3 py-2 text-sm text-gray-900"
              />
            </label>
            <button
              onClick={() => loadSalesHistory(salesDateFrom, salesDateTo)}
              disabled={salesHistoryLoading}
              className="inline-flex items-center gap-2 rounded-lg border px-3 py-2 text-sm font-medium hover:bg-gray-50 disabled:opacity-50"
            >
              <RefreshCw size={15} />
              Load sales
            </button>
            <button
              onClick={printSalesHistory}
              disabled={!salesHistory?.transactions?.length || salesHistoryLoading}
              className="inline-flex items-center gap-2 rounded-lg bg-blue-700 px-3 py-2 text-sm font-medium text-white hover:bg-blue-800 disabled:opacity-50"
            >
              <Download size={15} />
              Save as PDF
            </button>
          </div>
        </div>

        <div className="p-5">
          {salesHistoryLoading ? (
            <p className="text-sm text-gray-500">Loading sales history...</p>
          ) : salesHistoryError ? (
            <div className="flex gap-2 text-sm text-red-600">
              <AlertCircle size={17} />
              <span>{salesHistoryError}</span>
            </div>
          ) : !salesHistory?.transactions?.length ? (
            <p className="text-sm text-gray-500">No sales found for this date range.</p>
          ) : (
            <>
              <p className="mb-3 text-sm font-medium text-gray-700">
                {salesHistory.transactions.length.toLocaleString("en-KE")} transactions · Total{" "}
                {money(salesHistory.transactions.reduce(
                  (sum, transaction) => sum + Number(transaction.amount || 0),
                  0
                ))}
              </p>
              <div className="overflow-x-auto">
                <table className="min-w-[900px] w-full text-left text-xs">
                  <thead className="bg-gray-50 text-gray-600">
                    <tr>
                      <th className="p-2">Date &amp; time</th>
                      <th className="p-2">Sector / type</th>
                      <th className="p-2">Reference</th>
                      <th className="p-2">Cashier / location</th>
                      <th className="p-2">Items / quantity</th>
                      <th className="p-2">Payment details</th>
                      <th className="p-2 text-right">Amount</th>
                    </tr>
                  </thead>
                  <tbody>
                    {salesHistory.transactions.map((transaction) => (
                      <tr key={`${transaction.sector}-${transaction.reference}`} className="border-t align-top">
                        <td className="whitespace-nowrap p-2">{formatDateTime(transaction.date_time)}</td>
                        <td className="p-2">{transaction.sector}<br />{transaction.type}</td>
                        <td className="p-2 font-mono">{transaction.reference}</td>
                        <td className="p-2">{transaction.cashier}<br />{transaction.location}</td>
                        <td className="p-2">
                          {transaction.items.map((item, index) => (
                            <div key={`${item.name}-${index}`}>{item.quantity} × {item.name}</div>
                          ))}
                        </td>
                        <td className="p-2">
                          {transaction.payments.map((payment, index) => (
                            <div key={`${payment.method}-${index}`}>
                              {paymentLabel(payment.method, payment.bank_name)} · {money(payment.amount)}
                            </div>
                          ))}
                        </td>
                        <td className="whitespace-nowrap p-2 text-right font-semibold">{money(transaction.amount)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )}
        </div>
      </section>

      <div className="rounded-xl border border-blue-200 bg-blue-50 p-4 text-sm text-blue-900">
        <strong>Reporting note:</strong> The figures displayed above come from
        your backend report endpoints. Detailed date-range analysis, cashier
        comparisons and product profitability require corresponding backend
        report data.
      </div>
    </div>
  );
}
