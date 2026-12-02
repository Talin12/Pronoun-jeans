import React, { useEffect, useRef, useState } from 'react';
import {
  Link2, Link2Off, Search, Loader, AlertTriangle, ExternalLink, X,
} from 'lucide-react';
import { listOffers, listProducts } from '../../api/adminApi';

/**
 * Where a click on one hero slide goes.
 *
 * The destination is picked rather than typed wherever the thing being linked
 * to is already a row: an offer banner for the jeans range points at the
 * *category*, and the server derives /catalog/<slug> from it. That is the
 * whole reason this is a dropdown and not a URL box — a hand-typed link
 * outlives the slug it was copied from, and nobody finds out until a buyer
 * taps the banner and lands on a 404.
 *
 * A typed URL is still offered, for the one case no dropdown can cover: a
 * landing page or an off-site link.
 *
 * Saving is per-field and immediate, the way the rest of this screen works.
 * An unfinished link (a type chosen, no destination yet) is allowed and
 * flagged — the slide simply stays unclickable until it is finished.
 */

const TYPES = [
  { value: 'NONE',     label: 'Not clickable' },
  { value: 'OFFER',    label: 'An offer' },
  { value: 'CATALOG',  label: 'The whole catalogue' },
  { value: 'CATEGORY', label: 'A category' },
  { value: 'PRODUCT',  label: 'A single product' },
  { value: 'URL',      label: 'A link I type' },
];

const INPUT =
  'w-full px-3 py-2.5 rounded-xl border border-gray-200 dark:border-white/10 ' +
  'bg-white dark:bg-zinc-900 text-base sm:text-sm font-semibold ' +
  'text-gray-900 dark:text-zinc-100 focus:outline-none focus:ring-2 focus:ring-accent/40';

/** Mirrors validate_hero_link_url on the server, so the message arrives sooner. */
function urlProblem(value) {
  const v = (value || '').trim();
  if (!v) return '';
  if (v.startsWith('//')) return 'Write an off-site link in full, starting with https://';
  if (v.startsWith('/')) return '';
  if (/^https?:\/\//i.test(v)) return '';
  return 'Enter a path on this site such as /catalog, or a full https:// address.';
}

/** Product search, by name or SKU — the catalogue is too long for a dropdown. */
const ProductPicker = ({ slide, onPick, onClear }) => {
  const [query, setQuery]     = useState('');
  const [results, setResults] = useState(null);
  const [busy, setBusy]       = useState(false);
  const timer = useRef(null);

  useEffect(() => {
    clearTimeout(timer.current);
    const q = query.trim();
    if (q.length < 2) { setResults(null); return undefined; }
    setBusy(true);
    timer.current = setTimeout(() => {
      listProducts({ search: q, page_size: 8 })
        .then(data => setResults(data.results ?? data ?? []))
        .catch(() => setResults([]))
        .finally(() => setBusy(false));
    }, 300);
    return () => clearTimeout(timer.current);
  }, [query]);

  if (slide.link_product) {
    return (
      <div className="flex items-center justify-between gap-2 px-3 py-2.5 rounded-xl border border-gray-200 dark:border-white/10 bg-gray-50 dark:bg-white/5">
        <span className="text-sm font-bold text-gray-900 dark:text-zinc-100 truncate">
          {slide.link_product_name || `Product #${slide.link_product}`}
        </span>
        <button type="button" onClick={onClear} title="Pick a different product"
          className="shrink-0 p-1 rounded-lg text-gray-400 hover:text-red-500 hover:bg-red-50 dark:hover:bg-red-500/10 transition">
          <X size={14} />
        </button>
      </div>
    );
  }

  return (
    <div className="space-y-2">
      <div className="relative">
        <Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-gray-400" />
        <input
          value={query}
          onChange={e => setQuery(e.target.value)}
          placeholder="Search a product by name or SKU"
          className={`${INPUT} pl-9`} />
        {busy && <Loader size={14} className="absolute right-3 top-1/2 -translate-y-1/2 animate-spin text-gray-400" />}
      </div>

      {results !== null && (
        results.length ? (
          <ul className="border border-gray-200 dark:border-white/10 rounded-xl divide-y divide-gray-100 dark:divide-white/5 overflow-hidden">
            {results.map(p => (
              <li key={p.id}>
                <button type="button" onClick={() => { onPick(p.id); setQuery(''); setResults(null); }}
                  className="w-full text-left px-3 py-2 hover:bg-gray-50 dark:hover:bg-white/5 transition">
                  <span className="block text-sm font-bold text-gray-900 dark:text-zinc-100 truncate">{p.name}</span>
                  <span className="block text-xs text-gray-400 dark:text-zinc-500">
                    {p.category_name || 'Unfiled'}
                    {/* An inactive product has no public page, so the server
                        will not link to it — say so before it is picked. */}
                    {!p.is_active && ' · switched off, so it cannot be linked'}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-xs font-semibold text-gray-400 dark:text-zinc-500 px-1">No product matches that.</p>
        )
      )}
    </div>
  );
};

export default function HeroSlideLinkEditor({ slide, categories, onPatch }) {
  const [url, setUrl] = useState(slide.link_url || '');
  const [offers, setOffers] = useState(null);
  const type = slide.link_type || 'NONE';

  // Fetched only once a slide is actually pointed at an offer — most slides
  // are not, and this component is rendered once per row.
  useEffect(() => {
    if (type !== 'OFFER' || offers !== null) return;
    listOffers().then(d => setOffers(d.results ?? d ?? [])).catch(() => setOffers([]));
  }, [type, offers]);

  // The row is re-rendered from the server's copy after every save, so the
  // local draft follows the stored value when another field changes it.
  useEffect(() => { setUrl(slide.link_url || ''); }, [slide.link_url]);

  const urlError = urlProblem(url);

  return (
    <div className="rounded-xl border border-gray-100 dark:border-white/5 bg-gray-50/60 dark:bg-white/[0.02] p-3 space-y-3">
      <div className="flex items-center gap-2">
        {type === 'NONE'
          ? <Link2Off size={13} className="text-gray-400 dark:text-zinc-500" />
          : <Link2 size={13} className="text-accent" />}
        <span className="text-[11px] font-black uppercase tracking-widest text-gray-500 dark:text-zinc-400">
          A click opens
        </span>
      </div>

      <select
        value={type}
        onChange={e => onPatch({ link_type: e.target.value }, 'change what this slide links to')}
        className={INPUT}>
        {TYPES.map(t => <option key={t.value} value={t.value}>{t.label}</option>)}
      </select>

      {type === 'OFFER' && (
        <>
          <select
            value={slide.link_offer ?? ''}
            onChange={e => onPatch(
              { link_offer: e.target.value ? Number(e.target.value) : null },
              'set the offer',
            )}
            className={INPUT}>
            <option value="">{offers === null ? 'Loading offers…' : 'Pick an offer…'}</option>
            {(offers ?? []).map(o => (
              <option key={o.id} value={o.id}>
                {o.title}{o.is_live ? '' : ` (${o.status})`}
              </option>
            ))}
          </select>
          {offers?.length === 0 && (
            <p className="text-xs font-semibold text-gray-400 dark:text-zinc-500">
              No offers yet — create one under Offers first.
            </p>
          )}
        </>
      )}

      {type === 'CATEGORY' && (
        <select
          value={slide.link_category ?? ''}
          onChange={e => onPatch(
            { link_category: e.target.value ? Number(e.target.value) : null },
            'set the category',
          )}
          className={INPUT}>
          <option value="">Pick a category…</option>
          {(categories ?? []).map(c => (
            <option key={c.id} value={c.id}>{c.parent_name ? `${c.parent_name} → ${c.name}` : c.name}</option>
          ))}
        </select>
      )}

      {type === 'PRODUCT' && (
        <ProductPicker
          slide={slide}
          onPick={id => onPatch({ link_product: id }, 'set the product')}
          onClear={() => onPatch({ link_product: null }, 'clear the product')} />
      )}

      {type === 'URL' && (
        <div>
          <input
            value={url}
            onChange={e => setUrl(e.target.value)}
            onBlur={() => {
              const value = url.trim();
              if (urlProblem(value)) return;          // nothing to save until it is valid
              if (value !== (slide.link_url || '')) onPatch({ link_url: value }, 'save the link');
            }}
            placeholder="/catalog or https://example.com/offer"
            className={INPUT} />
          {urlError && (
            <p className="flex items-center gap-1.5 text-xs font-bold text-red-600 dark:text-red-400 mt-1.5">
              <AlertTriangle size={13} /> {urlError}
            </p>
          )}
        </div>
      )}

      {type !== 'NONE' && (
        <input
          defaultValue={slide.cta_label || ''}
          key={`cta-${slide.id}-${type}`}
          placeholder={`Button wording (optional — "${slide.link_label || 'Shop now'}")`}
          onBlur={e => {
            const value = e.target.value.trim();
            if (value !== (slide.cta_label || '')) onPatch({ cta_label: value }, 'save the button wording');
          }}
          className={INPUT} />
      )}

      {/* What the slide actually does now, in the server's own words. */}
      {slide.link_incomplete ? (
        <p className="flex items-center gap-1.5 text-xs font-bold text-amber-600 dark:text-amber-400">
          <AlertTriangle size={13} />
          {type === 'PRODUCT' && slide.link_product
            ? 'That product is switched off, so the slide stays unclickable.'
            : type === 'OFFER' && slide.link_offer
              // The commonest case once a sale ends: the slide is still up,
              // the offer is not, and the slide quietly stops being a link.
              ? 'That offer is not running, so the slide stays unclickable until it is.'
              : 'Finish the link — until then this slide is just a picture.'}
        </p>
      ) : slide.link_target ? (
        <p className="flex items-center gap-1.5 text-xs font-semibold text-gray-500 dark:text-zinc-400 min-w-0">
          <ExternalLink size={13} className="shrink-0" />
          <span className="truncate">
            Opens <span className="font-mono text-gray-700 dark:text-zinc-200">{slide.link_target}</span>
            {' · button reads “'}{slide.link_label}{'”'}
          </span>
        </p>
      ) : null}
    </div>
  );
}
