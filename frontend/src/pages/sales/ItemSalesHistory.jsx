import { useEffect, useMemo, useState } from "react";
import { ArrowUpRight, Package, Search } from "lucide-react";
import { Link } from "react-router-dom";

import api from "../../api/axios";

const money = (value) =>
  new Intl.NumberFormat("en-KE", {
    style: "currency",
    currency: "KES",
    minimumFractionDigits: 2,
  }).format(Number(value || 0));

const quantity = (value) =>
  Number(value || 0).toLocaleString("en-KE", {
    maximumFractionDigits: 3,
  });

const getList = (data) =>
  Array.isArray(data) ? data : data?.results || data?.products || [];

const soldAt = (sale) =>
  sale.client_completed_at || sale.completed_at || sale.created_at;

const formatDateTime = (value) =>
  value
    ? new Date(value).toLocaleString("en-KE", {
        dateStyle: "medium",
        timeStyle: "short",
      })
    : "—";

export default function ItemSalesHistory() {
  const [products, setProducts] = useState([]);
  const [sales, setSales] = useState([]);
  const [productSearch, setProductSearch] = useState("");
  const [selectedProductId, setSelectedProductId] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    Promise.all([
      api.get("/products/products/", { params: { ordering: "name" } }),
      api.get("/sales/sales/", {
        params: { status: "COMPLETED", ordering: "-completed_at" },
      }),
    ])
      .then(([productResponse, salesResponse]) => {
        if (!active) return;
        setProducts(getList(productResponse.data));
        setSales(getList(salesResponse.data));
      })
      .catch((requestError) => {
        if (active) {
          setError(
            requestError.response?.data?.detail ||
            "Item sales history could not be loaded."
          );
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, []);

  const selectedProduct = products.find(
    (product) => String(product.id) === String(selectedProductId)
  );
  const matchingProducts = useMemo(() => {
    const term = productSearch.trim().toLocaleLowerCase();
    if (!term || selectedProductId) return [];
    return products
      .filter((product) =>
        [product.name, product.sku, product.barcode]
          .some((value) => String(value || "").toLocaleLowerCase().includes(term))
      )
      .slice(0, 8);
  }, [productSearch, products, selectedProductId]);

  const itemSales = useMemo(() => {
    if (!selectedProductId) return [];
    return sales
      .flatMap((sale) =>
        (sale.items || [])
          .filter((item) => String(item.product) === String(selectedProductId))
          .map((item) => ({ sale, item, soldAt: soldAt(sale) }))
      )
      .sort((left, right) => new Date(right.soldAt) - new Date(left.soldAt));
  }, [sales, selectedProductId]);

  const totalQuantity = itemSales.reduce(
    (total, row) => total + Number(row.item.quantity || 0),
    0
  );
  const totalSales = itemSales.reduce(
    (total, row) => total + Number(row.item.line_total || 0),
    0
  );

  return (
    <div className="mx-auto max-w-6xl space-y-6">
      <header>
        <p className="text-sm font-semibold text-blue-700">Sales reporting</p>
        <h1 className="mt-1 text-2xl font-bold text-slate-900">Item Sales History</h1>
        <p className="mt-1 text-sm text-slate-500">
          Select a product to see every completed sale line, its quantity, price, sale time, and reference.
        </p>
      </header>

      {error && (
        <p role="alert" className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700">
          {error}
        </p>
      )}

      <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
        <div className="max-w-2xl">
          <label htmlFor="item-sales-product-search" className="block text-sm font-semibold text-slate-700">
            Find a product
          </label>
          <div className="relative mt-2">
            <Search size={18} className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
            <input
              id="item-sales-product-search"
              type="search"
              value={productSearch}
              onChange={(event) => {
                setProductSearch(event.target.value);
                setSelectedProductId("");
              }}
              placeholder="Search product name, SKU, or barcode..."
              aria-label="Search product name, SKU, or barcode"
              className="w-full rounded-xl border border-slate-300 py-3 pl-10 pr-3 text-sm outline-none focus:border-blue-500"
            />
            {matchingProducts.length > 0 && (
              <div className="absolute inset-x-0 top-full z-10 mt-1 overflow-hidden rounded-xl border border-slate-200 bg-white shadow-lg">
                {matchingProducts.map((product) => (
                  <button
                    key={product.id}
                    type="button"
                    onClick={() => {
                      setSelectedProductId(String(product.id));
                      setProductSearch("");
                    }}
                    className="flex w-full items-center justify-between gap-3 border-b border-slate-100 px-4 py-3 text-left last:border-0 hover:bg-blue-50"
                  >
                    <span className="font-medium text-slate-800">{product.name}</span>
                    <span className="shrink-0 text-xs text-slate-500">{product.sku || "No SKU"}</span>
                  </button>
                ))}
              </div>
            )}
          </div>
        </div>

        {selectedProduct && (
          <div className="mt-4 flex flex-wrap items-center justify-between gap-3 rounded-xl bg-blue-50 p-4">
            <div className="flex items-center gap-3">
              <div className="grid h-10 w-10 place-items-center rounded-lg bg-white text-blue-700">
                <Package size={20} />
              </div>
              <div>
                <p className="font-semibold text-blue-950">{selectedProduct.name}</p>
                <p className="text-xs text-blue-800">
                  {[selectedProduct.sku, selectedProduct.barcode].filter(Boolean).join(" · ") || "No SKU or barcode"}
                </p>
              </div>
            </div>
            <button
              type="button"
              onClick={() => setSelectedProductId("")}
              className="text-sm font-semibold text-blue-700 hover:underline"
            >
              Change product
            </button>
          </div>
        )}
      </section>

      {selectedProduct && (
        <>
          <section className="grid gap-3 sm:grid-cols-3">
            {[
              ["Pieces sold", quantity(totalQuantity)],
              ["Sales containing this product", quantity(itemSales.length)],
              ["Sales amount", money(totalSales)],
            ].map(([label, value]) => (
              <article key={label} className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
                <p className="text-xs font-medium text-slate-500">{label}</p>
                <p className="mt-2 text-xl font-bold text-slate-900">{value}</p>
              </article>
            ))}
          </section>

          <section className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm">
            <div className="border-b border-slate-100 px-5 py-4">
              <h2 className="font-bold text-slate-900">Completed sale entries</h2>
              <p className="mt-1 text-xs text-slate-500">
                Each row is a sale containing {selectedProduct.name}; open its reference to inspect the full transaction.
              </p>
            </div>
            {loading ? (
              <p className="p-5 text-sm text-slate-500">Loading sales history...</p>
            ) : itemSales.length === 0 ? (
              <p className="p-5 text-sm text-slate-500">This product has no completed sales.</p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[780px] text-left text-sm">
                  <thead className="bg-slate-50 text-xs uppercase tracking-wide text-slate-500">
                    <tr>
                      <th className="px-5 py-3">Date sold</th>
                      <th className="px-5 py-3">Sale reference</th>
                      <th className="px-5 py-3">Cashier / Location</th>
                      <th className="px-5 py-3 text-right">Quantity</th>
                      <th className="px-5 py-3 text-right">Unit price</th>
                      <th className="px-5 py-3 text-right">Line amount</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {itemSales.map(({ sale, item }) => (
                      <tr key={`${sale.id}-${item.id}`} className="hover:bg-slate-50">
                        <td className="whitespace-nowrap px-5 py-4 text-slate-700">
                          {formatDateTime(soldAt(sale))}
                        </td>
                        <td className="px-5 py-4">
                          <Link
                            to="/sales"
                            state={{ saleId: sale.id }}
                            className="inline-flex items-center gap-1 font-semibold text-blue-700 hover:underline"
                          >
                            {sale.reference}
                            <ArrowUpRight size={14} />
                          </Link>
                        </td>
                        <td className="px-5 py-4">
                          <p className="font-medium text-slate-800">{sale.cashier_name || "—"}</p>
                          <p className="mt-1 text-xs text-slate-500">{sale.location_name || "—"}</p>
                        </td>
                        <td className="px-5 py-4 text-right text-slate-700">{quantity(item.quantity)}</td>
                        <td className="px-5 py-4 text-right text-slate-700">{money(item.unit_price)}</td>
                        <td className="px-5 py-4 text-right font-semibold text-slate-900">{money(item.line_total)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </>
      )}
    </div>
  );
}
