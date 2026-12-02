// Buyer-facing wording for the two-calendar-day claim window.
//
// The window itself is decided by the server (Backend/orders/return_window.py)
// and arrives on every order as `return_window_closes_at`. Nothing here
// recomputes it — a browser clock that is a day out must not be able to show a
// buyer a button the API will then refuse, nor hide one it would have allowed.
// These helpers only phrase what the server already said.

import { EXCHANGE_POLICY } from '../content/legalContent';

export const WINDOW_DAYS = EXCHANGE_POLICY.windowDays;
export const WINDOW_UNIT = EXCHANGE_POLICY.windowUnit;

/** "2 calendar days" — the phrase the policy page uses, reused verbatim. */
export const WINDOW_LABEL = `${WINDOW_DAYS} ${WINDOW_UNIT}`;

const DATE_FMT = { day: '2-digit', month: 'short', year: 'numeric' };
const TIME_FMT = { hour: 'numeric', minute: '2-digit', hour12: true };

export function formatDate(value) {
  if (!value) return '';
  return new Date(value).toLocaleDateString('en-IN', DATE_FMT);
}

export function formatDateTime(value) {
  if (!value) return '';
  const d = new Date(value);
  return `${d.toLocaleDateString('en-IN', DATE_FMT)}, ${d.toLocaleTimeString('en-IN', TIME_FMT)}`;
}

/**
 * How long is left, in words, for a countdown next to the button.
 *
 * The cut-off is midnight at the end of the last eligible day, so "closes
 * tomorrow" is more use to a buyer than "1 day 7 hours left".
 */
export function timeLeftLabel(closesAt) {
  if (!closesAt) return '';
  const ms = new Date(closesAt) - new Date();
  if (ms <= 0) return 'Closed';

  const hours = Math.floor(ms / 3_600_000);
  if (hours >= 24) {
    const days = Math.floor(hours / 24);
    return `${days} day${days === 1 ? '' : 's'} left`;
  }
  if (hours >= 1) return `${hours} hour${hours === 1 ? '' : 's'} left`;
  const minutes = Math.max(Math.floor(ms / 60_000), 1);
  return `${minutes} minute${minutes === 1 ? '' : 's'} left`;
}

/** True when the window shuts within a day — worth colouring as urgent. */
export function isClosingSoon(closesAt) {
  if (!closesAt) return false;
  const ms = new Date(closesAt) - new Date();
  return ms > 0 && ms <= 24 * 3_600_000;
}

// Tailwind classes per claim status, matching the order-status pills already
// used on the dashboard and in order history.
export const CLAIM_STATUS_STYLES = {
  SUBMITTED:    'text-amber-600  bg-amber-50  border-amber-200  dark:text-amber-400  dark:bg-amber-400/10  dark:border-amber-400/20',
  UNDER_REVIEW: 'text-blue-600   bg-blue-50   border-blue-200   dark:text-blue-400   dark:bg-blue-400/10   dark:border-blue-400/20',
  APPROVED:     'text-green-600  bg-green-50  border-green-200  dark:text-green-400  dark:bg-green-400/10  dark:border-green-400/20',
  REJECTED:     'text-red-600    bg-red-50    border-red-200    dark:text-red-400    dark:bg-red-400/10    dark:border-red-400/20',
  RESOLVED:     'text-gray-600   bg-gray-100  border-gray-200   dark:text-zinc-300   dark:bg-white/5       dark:border-white/10',
};

export const claimStatusClass = (status) =>
  CLAIM_STATUS_STYLES[status] ?? CLAIM_STATUS_STYLES.SUBMITTED;
