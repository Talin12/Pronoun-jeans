import React from 'react';
import { Link } from 'react-router-dom';
import { RotateCcw, Clock } from 'lucide-react';
import {
  WINDOW_LABEL, timeLeftLabel, isClosingSoon, claimStatusClass, formatDate,
} from '../../utils/returnWindow';

/**
 * The one place that decides what a buyer sees about returning an order.
 *
 * Four states, all driven by fields the API puts on every order, so the
 * dashboard and order history cannot drift apart or disagree with what the
 * claim endpoint will actually accept:
 *
 *   claim filed       → its status, linking to the claim
 *   window open       → the button, with how long is left
 *   delivered, closed → why it is not offered
 *   anything else     → nothing at all
 *
 * `compact` is the table-cell rendering for the dashboard; the default is the
 * roomier one for order-history cards.
 */
const ReturnAction = ({ order, compact = false }) => {
  const claim      = order.return_request;
  const closesAt   = order.return_window_closes_at;
  const delivered  = order.status === 'DELIVERED';

  if (claim) {
    return (
      <Link to={`/returns/${order.id}`}
        className={`inline-flex items-center gap-1.5 text-xs font-bold px-3 py-1.5 rounded-full border transition-opacity hover:opacity-80 ${claimStatusClass(claim.status)}`}
        title={`${claim.reason_display} — filed ${formatDate(claim.created_at)}`}>
        <RotateCcw className="w-3 h-3" />
        {compact ? claim.status_display : `Return: ${claim.status_display}`}
      </Link>
    );
  }

  if (order.can_request_return) {
    const urgent = isClosingSoon(closesAt);
    return (
      <div className={compact ? '' : 'flex items-center gap-2 flex-wrap'}>
        <Link to={`/returns/${order.id}`}
          className="inline-flex items-center gap-1.5 bg-accent/10 text-accent hover:bg-accent/20 border border-accent/20 text-xs font-bold px-3 py-1.5 rounded-lg transition-colors">
          <RotateCcw className="w-3.5 h-3.5" />
          {compact ? 'Return' : 'Return or exchange'}
        </Link>
        <span className={`block text-xs font-semibold ${compact ? 'mt-1' : ''} ${
          urgent ? 'text-red-600 dark:text-red-400' : 'text-gray-400 dark:text-zinc-500'
        }`}>
          {timeLeftLabel(closesAt)}
        </span>
      </div>
    );
  }

  if (delivered) {
    return (
      <span className="inline-flex items-center gap-1.5 text-gray-400 dark:text-zinc-500 text-xs"
        title={`Claims for damaged or wrong goods close ${WINDOW_LABEL} after delivery.`}>
        <Clock className="w-3.5 h-3.5 shrink-0" />
        {compact ? 'Window closed' : 'Return window closed'}
      </span>
    );
  }

  return null;
};

export default ReturnAction;
