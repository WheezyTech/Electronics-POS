export function getGasAmountDue(subtotal, settings) {
  const amount = Number(subtotal || 0);
  if (!settings?.tax_enabled || settings.prices_include_tax) return amount;
  const scaledTaxCents = amount * Number(settings.tax_rate || 0);
  const lowerTaxCents = Math.floor(scaledTaxCents);
  const fraction = scaledTaxCents - lowerTaxCents;
  const taxCents = Math.abs(fraction - 0.5) < 1e-8
    ? lowerTaxCents + (lowerTaxCents % 2)
    : Math.round(scaledTaxCents);
  return Number((amount + taxCents / 100).toFixed(2));
}
