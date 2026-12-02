import React, { useCallback, useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import {
  BadgePercent, Plus, Loader, Package, Clock, Ticket, ExternalLink, AlertTriangle,
} from 'lucide-react';
import { createOffer, listOffers } from '../../api/adminApi';

/**
 * Every promotion, running or not.
 *
 * Status is the column that matters and it comes from the server: an offer is
 * live only when it is switched on and inside its dates, and this screen must
 * not reach a different verdict from the storefront about the same row.
 */

const STATUS_STYLES = {
  live:      'text-green-700 bg-green-50 border-green-200 dark:text-green-400 dark:bg-green-400/10 dark:border-green-400/20',
  scheduled: 'text-blue-700  bg-blue-50  border-blue-200  dark:text-blue-400  dark:bg-blue-400/10  dark:border-blue-400/20',
  ended:     'text-gray-600  bg-gray-100 border-gray-200  dark:text-zinc-300  dark:bg-white/5      dark:border-white/10',
  draft:     'text-amber-700 bg-amber-50 border-amber-200 dark:text-amber-400 dark:bg-amber-400/10 dark:border-amber-400/20',
};

const dateLabel = (value) =>
  (value ? new Date(value).toLocaleDateString('en-IN', { day: '2-digit', month: 'short', year: 'numeric' }) : null);

const windowLabel = (offer) => {
  const from = dateLabel(offer.starts_at);
  const to   = dateLabel(offer.ends_at);
  if (from && to) return `${from} → ${to}`;
  if (to)         return `Until ${to}`;
  if (from)       return `From ${from}`;
  return 'No end date';
};

export default function AdminOffers() {
  const navigate = useNavigate();
  const [offers, setOffers]     = useState(null);
  const [error, setError]       = useState('');
  const [creating, setCreating] = useState(false);

  const load = useCallback(() => {
    listOffers()
      .then(data => setOffers(data.results ?? data ?? []))
      .catch(() => { setOffers([]); setError('Could not load the offers.'); });
  }, []);

  useEffect(() => { load(); }, [load]);

  const add = () => {
    // Created off and empty, then opened — an offer is built up over a few
    // minutes and should not be on the storefront while it is being written.
    setCreating(true); setError('');
    createOffer({ title: 'New offer', is_active: false })
      .then(offer => navigate(`/admin/offers/${offer.id}`))
      .catch(() => { setError('Could not create an offer.'); setCreating(false); });
  };

  const liveCount = offers?.filter(o => o.is_live).length ?? 0;

  return (
    <div className="max-w-5xl mx-auto">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 mb-6">
        <div>
          <p className="text-accent text-xs font-black uppercase tracking-widest mb-1">Admin Panel</p>
          <h1 className="text-2xl font-black text-gray-900 dark:text-zinc-100">Offers</h1>
          <p className="text-gray-500 dark:text-zinc-400 text-sm mt-1">
            {offers === null ? '—' : `${liveCount} running · ${offers.length} total`}
          </p>
        </div>
        <button onClick={add} disabled={creating}
          className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl bg-accent text-white text-sm font-bold hover:brightness-110 transition shadow-sm shrink-0 disabled:opacity-60">
          {creating ? <Loader size={18} className="animate-spin" /> : <Plus size={18} />} New Offer
        </button>
      </div>

      {error && (
        <div className="mb-4 px-4 py-3 rounded-xl border border-red-200 dark:border-red-500/20 bg-red-50 dark:bg-red-500/10 text-sm font-semibold text-red-700 dark:text-red-400">
          {error}
        </div>
      )}

      {offers === null ? (
        <div className="flex items-center justify-center py-20 text-gray-400"><Loader className="animate-spin" /></div>
      ) : !offers.length ? (
        <div className="text-center py-20 text-gray-400">
          <BadgePercent size={40} className="mx-auto mb-3 opacity-40" />
          <p className="font-semibold">No offers yet</p>
          <p className="text-sm mt-1">Create one, pick the categories it covers, then switch it on.</p>
        </div>
      ) : (
        <div className="space-y-3">
          {offers.map(offer => (
            <Link key={offer.id} to={`/admin/offers/${offer.id}`}
              className="block bg-white dark:bg-zinc-900 border border-gray-100 dark:border-white/5 rounded-2xl p-4 hover:shadow-md hover:border-accent/30 transition">
              <div className="flex items-start gap-4">
                <div className="w-20 h-16 rounded-xl overflow-hidden bg-gray-100 dark:bg-zinc-800 shrink-0 flex items-center justify-center">
                  {offer.thumb_url
                    ? <img src={offer.thumb_url} alt="" className="w-full h-full object-cover" />
                    : <BadgePercent size={20} className="text-gray-300 dark:text-zinc-600" />}
                </div>

                <div className="flex-1 min-w-0">
                  <div className="flex items-center gap-2 flex-wrap">
                    <h2 className="font-black text-gray-900 dark:text-zinc-100 truncate">{offer.title}</h2>
                    <span className={`text-[11px] font-black uppercase tracking-wide px-2 py-0.5 rounded-full border ${STATUS_STYLES[offer.status] ?? STATUS_STYLES.draft}`}>
                      {offer.status}
                    </span>
                    {offer.discount_label && (
                      <span className="text-[11px] font-black uppercase tracking-wide px-2 py-0.5 rounded-full bg-accent/10 text-accent border border-accent/20">
                        {offer.discount_label}
                      </span>
                    )}
                  </div>

                  {offer.headline && (
                    <p className="text-gray-500 dark:text-zinc-400 text-sm mt-0.5 truncate">{offer.headline}</p>
                  )}

                  <div className="flex items-center gap-4 mt-2 text-xs font-semibold text-gray-400 dark:text-zinc-500 flex-wrap">
                    <span className="inline-flex items-center gap-1.5">
                      <Package size={13} /> {offer.product_count} product{offer.product_count === 1 ? '' : 's'}
                    </span>
                    <span className="inline-flex items-center gap-1.5"><Clock size={13} /> {windowLabel(offer)}</span>
                    {offer.coupon_code && (
                      <span className="inline-flex items-center gap-1.5"><Ticket size={13} /> {offer.coupon_code}</span>
                    )}
                    {offer.is_live && (
                      <span className="inline-flex items-center gap-1.5 text-accent"><ExternalLink size={13} /> {offer.url}</span>
                    )}
                  </div>

                  {/* A live offer that resolves to nothing is the one failure
                      this screen can see and the storefront cannot explain. */}
                  {offer.is_live && offer.product_count === 0 && (
                    <p className="flex items-center gap-1.5 text-xs font-bold text-amber-600 dark:text-amber-400 mt-2">
                      <AlertTriangle size={13} /> Running, but covers no products — the page is empty.
                    </p>
                  )}
                </div>
              </div>
            </Link>
          ))}
        </div>
      )}
    </div>
  );
}
