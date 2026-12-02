import React, { useCallback, useEffect, useRef, useState } from 'react';
import { useNavigate, useParams, Link } from 'react-router-dom';
import {
  ArrowLeft, Loader, Save, Trash2, Search, Plus, X, Package, AlertTriangle,
  Check, FolderTree, Eye, EyeOff, ExternalLink,
} from 'lucide-react';
import {
  addOfferProducts, deleteOffer, getOffer, listCategories, listCoupons,
  listOfferProducts, listProducts, removeOfferProducts, updateOffer,
} from '../../api/adminApi';
import MediaPicker from '../../components/admin/MediaPicker';

/**
 * One offer: what it says, what it covers, and when it runs.
 *
 * The screen is built around the thing that makes offers cheap to run — an
 * offer covers *categories*, not a hand-kept list of products. Tick "Jeans"
 * and every jeans product is in it, including ones added next month. The
 * product search below is for exceptions, and it adds a whole selection at
 * once, never one product per request.
 *
 * Text fields save when you leave them and everything else saves on the spot,
 * the same as the hero slides screen.
 */

const INPUT =
  'w-full px-3 py-2.5 rounded-xl border border-gray-200 dark:border-white/10 ' +
  'bg-white dark:bg-zinc-900 text-base sm:text-sm font-semibold ' +
  'text-gray-900 dark:text-zinc-100 focus:outline-none focus:ring-2 focus:ring-accent/40';

const LABEL = 'block text-[11px] font-black uppercase tracking-widest text-gray-500 dark:text-zinc-400 mb-1.5';

const CARD = 'bg-white dark:bg-zinc-900 border border-gray-100 dark:border-white/5 rounded-2xl p-5';

/** <input type="datetime-local"> wants 'YYYY-MM-DDTHH:mm' in local time. */
const toLocalInput = (iso) => {
  if (!iso) return '';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  const pad = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
};

const STATUS_STYLES = {
  live:      'text-green-700 bg-green-50 border-green-200 dark:text-green-400 dark:bg-green-400/10 dark:border-green-400/20',
  scheduled: 'text-blue-700  bg-blue-50  border-blue-200  dark:text-blue-400  dark:bg-blue-400/10  dark:border-blue-400/20',
  ended:     'text-gray-600  bg-gray-100 border-gray-200  dark:text-zinc-300  dark:bg-white/5      dark:border-white/10',
  draft:     'text-amber-700 bg-amber-50 border-amber-200 dark:text-amber-400 dark:bg-amber-400/10 dark:border-amber-400/20',
};

/** Search the catalogue and add a whole selection in one request. */
const ProductAdder = ({ onAdd, busy }) => {
  const [query, setQuery]     = useState('');
  const [results, setResults] = useState(null);
  const [picked, setPicked]   = useState(() => new Set());
  const [searching, setSearching] = useState(false);
  const timer = useRef(null);

  useEffect(() => {
    clearTimeout(timer.current);
    const q = query.trim();
    if (q.length < 2) { setResults(null); return undefined; }
    setSearching(true);
    timer.current = setTimeout(() => {
      listProducts({ search: q, page_size: 20 })
        .then(data => setResults(data.results ?? data ?? []))
        .catch(() => setResults([]))
        .finally(() => setSearching(false));
    }, 300);
    return () => clearTimeout(timer.current);
  }, [query]);

  const toggle = (id) => setPicked(prev => {
    const next = new Set(prev);
    if (next.has(id)) next.delete(id); else next.add(id);
    return next;
  });

  const commit = () => {
    if (!picked.size) return;
    onAdd([...picked]).then(() => { setPicked(new Set()); setQuery(''); setResults(null); });
  };

  return (
    <div className="space-y-3">
      <div className="relative">
        <Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-gray-400" />
        <input value={query} onChange={e => setQuery(e.target.value)}
          placeholder="Search the catalogue by name or SKU"
          className={`${INPUT} pl-9`} />
        {searching && <Loader size={14} className="absolute right-3 top-1/2 -translate-y-1/2 animate-spin text-gray-400" />}
      </div>

      {results !== null && (
        results.length ? (
          <>
            <ul className="border border-gray-200 dark:border-white/10 rounded-xl divide-y divide-gray-100 dark:divide-white/5 max-h-72 overflow-y-auto">
              {results.map(p => (
                <li key={p.id}>
                  <button type="button" onClick={() => toggle(p.id)}
                    className="w-full flex items-center gap-3 text-left px-3 py-2 hover:bg-gray-50 dark:hover:bg-white/5 transition">
                    <span className={`w-4 h-4 rounded border flex items-center justify-center shrink-0 ${
                      picked.has(p.id)
                        ? 'bg-accent border-accent text-white'
                        : 'border-gray-300 dark:border-white/20'
                    }`}>
                      {picked.has(p.id) && <Check size={11} />}
                    </span>
                    {p.thumb
                      ? <img src={p.thumb} alt="" className="w-9 h-9 rounded-lg object-cover shrink-0" />
                      : <span className="w-9 h-9 rounded-lg bg-gray-100 dark:bg-zinc-800 shrink-0" />}
                    <span className="min-w-0">
                      <span className="block text-sm font-bold text-gray-900 dark:text-zinc-100 truncate">{p.name}</span>
                      <span className="block text-xs text-gray-400 dark:text-zinc-500">
                        {p.category_name || 'Unfiled'}{!p.is_active && ' · switched off'}
                      </span>
                    </span>
                  </button>
                </li>
              ))}
            </ul>

            <button type="button" onClick={commit} disabled={!picked.size || busy}
              className="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-accent text-white text-sm font-bold disabled:opacity-50 transition">
              {busy ? <Loader size={15} className="animate-spin" /> : <Plus size={15} />}
              Add {picked.size || ''} selected
            </button>
          </>
        ) : (
          <p className="text-xs font-semibold text-gray-400 dark:text-zinc-500 px-1">Nothing matches that.</p>
        )
      )}
    </div>
  );
};

export default function AdminOfferEditor() {
  const { id } = useParams();
  const navigate = useNavigate();

  const [offer, setOffer]           = useState(null);
  const [categories, setCategories] = useState([]);
  const [coupons, setCoupons]       = useState([]);
  const [covered, setCovered]       = useState(null);   // resolved products
  const [saving, setSaving]         = useState(false);
  const [busyProducts, setBusy]     = useState(false);
  const [error, setError]           = useState('');
  const [note, setNote]             = useState('');

  const loadProducts = useCallback(() => {
    listOfferProducts(id)
      .then(setCovered)
      .catch(() => setCovered({ count: 0, named_count: 0, products: [] }));
  }, [id]);

  useEffect(() => {
    getOffer(id).then(setOffer).catch(() => setError('Could not load this offer.'));
    loadProducts();
    listCategories().then(d => setCategories(d.results ?? d ?? [])).catch(() => {});
    listCoupons().then(d => setCoupons(d.results ?? d ?? [])).catch(() => {});
  }, [id, loadProducts]);

  /** One save path. The server's copy wins, so derived fields stay honest. */
  const patch = (body) => {
    setSaving(true); setError('');
    return updateOffer(id, body)
      .then(saved => { setOffer(saved); loadProducts(); return saved; })
      .catch(err => {
        const detail = err.response?.data;
        setError(detail?.ends_at?.[0] || detail?.title?.[0] || 'Could not save that change.');
      })
      .finally(() => setSaving(false));
  };

  const addProducts = (ids) => {
    setBusy(true); setError(''); setNote('');
    return addOfferProducts(id, ids)
      .then(saved => { setOffer(saved); loadProducts(); setNote(`Added ${ids.length} product${ids.length === 1 ? '' : 's'}.`); })
      .catch(() => setError('Could not add those products.'))
      .finally(() => setBusy(false));
  };

  const removeProduct = (productId) => {
    setBusy(true); setError(''); setNote('');
    return removeOfferProducts(id, [productId])
      .then(saved => {
        setOffer(saved);
        loadProducts();
        // Removing the named entry does not remove it from the offer when a
        // category still covers it — say so rather than leave the admin
        // wondering why the row came back.
        if (saved.still_covered_by_category?.length) {
          setNote('Still in the offer: one of the categories above covers it.');
        }
      })
      .catch(() => setError('Could not remove that product.'))
      .finally(() => setBusy(false));
  };

  const toggleCategory = (categoryId) => {
    const current = offer.categories ?? [];
    const next = current.includes(categoryId)
      ? current.filter(c => c !== categoryId)
      : [...current, categoryId];
    patch({ categories: next });
  };

  const remove = () => {
    deleteOffer(id).then(() => navigate('/admin/offers')).catch(() => setError('Could not delete this offer.'));
  };

  if (!offer) {
    return (
      <div className="flex items-center justify-center py-20 text-gray-400">
        {error ? <span className="text-sm font-semibold text-red-500">{error}</span> : <Loader className="animate-spin" />}
      </div>
    );
  }

  const namedProducts = covered?.products.filter(p => p.via === 'product') ?? [];
  const viaCategory   = covered?.products.filter(p => p.via === 'category') ?? [];

  return (
    <div className="max-w-4xl mx-auto pb-10">
      <Link to="/admin/offers"
        className="inline-flex items-center gap-2 text-gray-500 dark:text-zinc-400 hover:text-gray-900 dark:hover:text-white text-sm font-semibold mb-5">
        <ArrowLeft size={16} /> All offers
      </Link>

      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-6">
        <div className="min-w-0">
          <p className="text-accent text-xs font-black uppercase tracking-widest mb-1">Offer</p>
          <h1 className="text-2xl font-black text-gray-900 dark:text-zinc-100 truncate">{offer.title}</h1>
          <div className="flex items-center gap-2 mt-1.5 flex-wrap">
            <span className={`text-[11px] font-black uppercase tracking-wide px-2 py-0.5 rounded-full border ${STATUS_STYLES[offer.status]}`}>
              {offer.status}
            </span>
            <span className="text-xs font-semibold text-gray-400 dark:text-zinc-500">
              {offer.product_count} product{offer.product_count === 1 ? '' : 's'}
            </span>
            {offer.is_live && (
              <a href={offer.url} target="_blank" rel="noopener noreferrer"
                className="inline-flex items-center gap-1 text-xs font-bold text-accent hover:underline">
                <ExternalLink size={12} /> {offer.url}
              </a>
            )}
          </div>
        </div>

        <div className="flex items-center gap-2 shrink-0">
          {saving && <span className="inline-flex items-center gap-1.5 text-xs font-bold text-gray-400"><Loader size={13} className="animate-spin" /> Saving</span>}
          <button onClick={() => patch({ is_active: !offer.is_active })}
            className={`inline-flex items-center gap-1.5 px-4 py-2.5 rounded-xl border text-sm font-bold transition ${
              offer.is_active
                ? 'bg-green-50 dark:bg-green-500/10 text-green-700 dark:text-green-400 border-green-200 dark:border-green-500/20'
                : 'bg-gray-100 dark:bg-white/5 text-gray-500 dark:text-zinc-400 border-gray-200 dark:border-white/10'
            }`}>
            {offer.is_active ? <Eye size={15} /> : <EyeOff size={15} />}
            {offer.is_active ? 'Switched on' : 'Switched off'}
          </button>
        </div>
      </div>

      {error && (
        <div className="mb-4 px-4 py-3 rounded-xl border border-red-200 dark:border-red-500/20 bg-red-50 dark:bg-red-500/10 text-sm font-semibold text-red-700 dark:text-red-400">
          {error}
        </div>
      )}
      {note && (
        <div className="mb-4 px-4 py-3 rounded-xl border border-blue-200 dark:border-blue-500/20 bg-blue-50 dark:bg-blue-500/10 text-sm font-semibold text-blue-700 dark:text-blue-400">
          {note}
        </div>
      )}

      <div className="space-y-5">

        {/* ── What it says ── */}
        <section className={CARD}>
          <h2 className="text-sm font-black text-gray-900 dark:text-zinc-100 mb-4">What buyers read</h2>
          <div className="space-y-4">
            <div>
              <label className={LABEL}>Title</label>
              <input defaultValue={offer.title} key={`title-${offer.id}`}
                onBlur={e => { const v = e.target.value.trim(); if (v && v !== offer.title) patch({ title: v }); }}
                className={INPUT} />
            </div>
            <div>
              <label className={LABEL}>Headline</label>
              <input defaultValue={offer.headline} key={`headline-${offer.id}`}
                placeholder='One line, e.g. "Flat 20% off every jeans set"'
                onBlur={e => { const v = e.target.value.trim(); if (v !== offer.headline) patch({ headline: v }); }}
                className={INPUT} />
            </div>
            <div>
              <label className={LABEL}>Details</label>
              <textarea defaultValue={offer.description} key={`desc-${offer.id}`} rows={4}
                placeholder="The terms, in full. Shown under the heading on the offer page."
                onBlur={e => { const v = e.target.value.trim(); if (v !== offer.description) patch({ description: v }); }}
                className={`${INPUT} resize-y`} />
            </div>
            <div>
              <label className={LABEL}>Banner</label>
              <MediaPicker type="offer" id={offer.id} role="primary" single
                folder="offers" label="Offer banner"
                onChange={() => getOffer(id).then(setOffer).catch(() => {})} />
              <p className="text-xs text-gray-400 dark:text-zinc-500 mt-1.5">
                Shown on the offers page and across the top of this offer's own page.
              </p>
            </div>
          </div>
        </section>

        {/* ── The discount ── */}
        <section className={CARD}>
          <h2 className="text-sm font-black text-gray-900 dark:text-zinc-100 mb-1">What buyers get</h2>
          <p className="text-xs text-gray-500 dark:text-zinc-400 mb-4">
            The coupon is what actually discounts the order at checkout. Attaching it here
            puts its code and its terms on the offer page, so the two cannot disagree.
          </p>
          <div className="grid sm:grid-cols-2 gap-4">
            <div>
              <label className={LABEL}>Coupon</label>
              <select value={offer.coupon ?? ''}
                onChange={e => patch({ coupon: e.target.value ? Number(e.target.value) : null })}
                className={INPUT}>
                <option value="">No coupon — a curated edit</option>
                {coupons.map(c => (
                  <option key={c.id} value={c.id}>
                    {c.code} — {c.discount_type === 'percentage' ? `${c.discount_value}%` : `₹${c.discount_value}`}
                    {c.is_currently_valid ? '' : ' (not currently valid)'}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className={LABEL}>Badge on each product</label>
              <input defaultValue={offer.badge_text} key={`badge-${offer.id}`}
                placeholder={offer.discount_label || 'e.g. 20% OFF'}
                onBlur={e => { const v = e.target.value.trim(); if (v !== offer.badge_text) patch({ badge_text: v }); }}
                className={INPUT} />
              <p className="text-xs text-gray-400 dark:text-zinc-500 mt-1.5">
                {offer.discount_label
                  ? <>Currently showing <span className="font-bold">{offer.discount_label}</span>.</>
                  : 'Blank, and with no coupon, means no badge.'}
              </p>
            </div>
          </div>
        </section>

        {/* ── Which products ── */}
        <section className={CARD}>
          <h2 className="text-sm font-black text-gray-900 dark:text-zinc-100 mb-1">Which products</h2>
          <p className="text-xs text-gray-500 dark:text-zinc-400 mb-4">
            Tick the categories the offer covers — everything filed under them is included,
            sub-categories and anything added later too. Add individual products below only
            for the exceptions.
          </p>

          <label className={LABEL}><FolderTree size={12} className="inline mr-1" /> Categories</label>
          <div className="flex flex-wrap gap-2 mb-5">
            {categories.length === 0 && (
              <span className="text-xs text-gray-400">No categories yet.</span>
            )}
            {categories.map(c => {
              const on = (offer.categories ?? []).includes(c.id);
              return (
                <button key={c.id} type="button" onClick={() => toggleCategory(c.id)} disabled={saving}
                  className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full border text-xs font-bold transition disabled:opacity-60 ${
                    on
                      ? 'bg-accent text-white border-accent'
                      : 'bg-white dark:bg-zinc-900 text-gray-600 dark:text-zinc-300 border-gray-200 dark:border-white/10 hover:border-accent/40'
                  }`}>
                  {on && <Check size={12} />}
                  {c.parent_name ? `${c.parent_name} → ${c.name}` : c.name}
                </button>
              );
            })}
          </div>

          <label className={LABEL}><Plus size={12} className="inline mr-1" /> Add individual products</label>
          <ProductAdder onAdd={addProducts} busy={busyProducts} />
        </section>

        {/* ── What it resolves to ── */}
        <section className={CARD}>
          <div className="flex items-center justify-between gap-3 mb-4">
            <h2 className="text-sm font-black text-gray-900 dark:text-zinc-100">
              In this offer{covered ? ` · ${covered.count}` : ''}
            </h2>
            {covered && covered.count > 0 && (
              <span className="text-xs font-semibold text-gray-400 dark:text-zinc-500">
                {viaCategory.length} by category · {namedProducts.length} added individually
              </span>
            )}
          </div>

          {covered === null ? (
            <div className="flex items-center justify-center py-10 text-gray-400"><Loader className="animate-spin" size={18} /></div>
          ) : covered.count === 0 ? (
            <p className="flex items-center gap-1.5 text-sm font-bold text-amber-600 dark:text-amber-400 py-4">
              <AlertTriangle size={14} /> Nothing yet — tick a category above, or add products.
            </p>
          ) : (
            <ul className="divide-y divide-gray-100 dark:divide-white/5 max-h-[28rem] overflow-y-auto">
              {covered.products.map(p => (
                <li key={p.id} className="flex items-center gap-3 py-2">
                  {p.thumb
                    ? <img src={p.thumb} alt="" className="w-10 h-10 rounded-lg object-cover shrink-0" />
                    : <span className="w-10 h-10 rounded-lg bg-gray-100 dark:bg-zinc-800 shrink-0 flex items-center justify-center">
                        <Package size={14} className="text-gray-300 dark:text-zinc-600" />
                      </span>}
                  <span className="min-w-0 flex-1">
                    <span className="block text-sm font-bold text-gray-900 dark:text-zinc-100 truncate">{p.name}</span>
                    <span className="block text-xs text-gray-400 dark:text-zinc-500">
                      {p.category_name || 'Unfiled'} · {p.via === 'category' ? 'via category' : 'added individually'}
                    </span>
                  </span>
                  {p.via === 'product' ? (
                    <button type="button" onClick={() => removeProduct(p.id)} disabled={busyProducts}
                      title="Remove from this offer"
                      className="shrink-0 p-1.5 rounded-lg text-gray-400 hover:text-red-500 hover:bg-red-50 dark:hover:bg-red-500/10 transition disabled:opacity-50">
                      <X size={14} />
                    </button>
                  ) : (
                    // No button at all: a product in by category can only be
                    // taken out by unticking the category, and a dead Remove
                    // would be a lie about what this screen can do.
                    <span className="shrink-0 w-7" />
                  )}
                </li>
              ))}
            </ul>
          )}
        </section>

        {/* ── When it runs ── */}
        <section className={CARD}>
          <h2 className="text-sm font-black text-gray-900 dark:text-zinc-100 mb-4">When it runs</h2>
          <div className="grid sm:grid-cols-2 gap-4">
            <div>
              <label className={LABEL}>Starts</label>
              <input type="datetime-local" defaultValue={toLocalInput(offer.starts_at)} key={`from-${offer.id}`}
                onBlur={e => patch({ starts_at: e.target.value ? new Date(e.target.value).toISOString() : null })}
                className={INPUT} />
              <p className="text-xs text-gray-400 dark:text-zinc-500 mt-1.5">Blank: live as soon as it is switched on.</p>
            </div>
            <div>
              <label className={LABEL}>Ends</label>
              <input type="datetime-local" defaultValue={toLocalInput(offer.ends_at)} key={`to-${offer.id}`}
                onBlur={e => patch({ ends_at: e.target.value ? new Date(e.target.value).toISOString() : null })}
                className={INPUT} />
              <p className="text-xs text-gray-400 dark:text-zinc-500 mt-1.5">
                Blank: runs until switched off. After this, the page and any hero slide
                pointing at it stop by themselves.
              </p>
            </div>
          </div>
        </section>

        <div className="flex items-center justify-between gap-3 pt-2">
          <span className="inline-flex items-center gap-1.5 text-xs text-gray-400 dark:text-zinc-500">
            <Save size={13} /> Changes save as you make them.
          </span>
          <button onClick={remove}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl border border-gray-200 dark:border-white/10 text-xs font-bold text-red-500 hover:bg-red-50 dark:hover:bg-red-500/10 transition">
            <Trash2 size={13} /> Delete offer
          </button>
        </div>
      </div>
    </div>
  );
}
