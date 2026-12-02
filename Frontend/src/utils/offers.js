// Wording for offers. The server decides what is live and what an offer
// covers; nothing here re-decides either, it only phrases what arrived.

const DATE_FMT = { day: 'numeric', month: 'short' };

/** "Ends 31 Dec", or "Ends today" on the last day. Empty when open-ended. */
export function offerEndsLabel(endsAt) {
  if (!endsAt) return '';
  const end = new Date(endsAt);
  if (Number.isNaN(end.getTime())) return '';

  const msLeft = end - new Date();
  if (msLeft <= 0) return 'Ended';
  if (msLeft <= 24 * 3_600_000) return 'Ends today';
  return `Ends ${end.toLocaleDateString('en-IN', DATE_FMT)}`;
}

/**
 * The coupon's conditions in one sentence, for the line under the code.
 *
 * Built from the coupon's own fields rather than written by hand, so what the
 * offer page promises is what checkout will actually apply.
 */
export function couponTermsLabel(terms) {
  if (!terms) return '';
  const value = Number(terms.discount_value);
  const off   = terms.discount_type === 'percentage'
    ? `${value % 1 === 0 ? value : value.toFixed(2)}% off`
    : `₹${value.toLocaleString('en-IN')} off`;

  const minimum = Number(terms.min_order_value);
  const floor   = minimum > 0 ? ` on orders over ₹${minimum.toLocaleString('en-IN')}` : '';
  return `${off} your order${floor}`;
}
