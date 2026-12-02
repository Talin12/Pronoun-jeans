import React, { useCallback, useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import {
  ArrowLeft, BadgePercent, Clock, Loader, Package, Tag, Copy, Check,
} from 'lucide-react';
import api from '../api/axios';
import { useAuthStore } from '../store/useAuthStore';
import ProductCard from '../components/shared/ProductCard';
import ResponsiveImage from '../components/shared/ResponsiveImage';
import Seo from '../components/seo/Seo';
import JsonLd from '../components/seo/JsonLd';
import { breadcrumbSchema } from '../config/schema';
import { SITE_DESCRIPTION } from '../content/seoContent';
import { usePrerenderReady } from '../hooks/usePrerenderReady';
import BootstrapData from '../lib/BootstrapData';
import { readBootstrap } from '../lib/bootstrap';
import { offerEndsLabel, couponTermsLabel } from '../utils/offers';

// Trimmed to what a card renders, as the category page does — the full
// payload would put tens of kilobytes of JSON in the HTML to save one fetch.
const forBootstrap = (products) => products.map(p => ({
  id: p.id, slug: p.slug, name: p.name, image: p.image,
  category_name: p.category_name, moq: p.moq,
  variations: (p.variations ?? []).map(v => ({ id: v.id, pieces: v.pieces, size: v.size })),
}));

/** The code, with a one-tap copy — it has to be typed at checkout. */
const CouponCode = ({ code, terms }) => {
  const [copied, setCopied] = useState(false);

  const copy = () => {
    navigator.clipboard?.writeText(code)
      .then(() => { setCopied(true); setTimeout(() => setCopied(false), 2000); })
      .catch(() => {});
  };

  return (
    <div className="inline-flex flex-col gap-1.5">
      <div className="inline-flex items-center gap-2">
        <span className="text-white/60 text-xs font-bold uppercase tracking-widest">Use code</span>
        <button type="button" onClick={copy}
          className="inline-flex items-center gap-2 bg-white/15 hover:bg-white/25 border border-white/25 border-dashed rounded-lg px-3 py-1.5 transition-colors">
          <span className="font-mono font-black text-white tracking-widest">{code}</span>
          {copied ? <Check className="w-3.5 h-3.5 text-green-300" /> : <Copy className="w-3.5 h-3.5 text-white/70" />}
        </button>
      </div>
      {couponTermsLabel(terms) && (
        <span className="text-white/60 text-xs font-semibold">
          {couponTermsLabel(terms)} · applied at checkout
        </span>
      )}
    </div>
  );
};

const OfferDetail = () => {
  const { slug } = useParams();
  const { isAuthenticated } = useAuthStore();

  const [boot] = useState(() => readBootstrap(`offer:${slug}`));
  const [offer, setOffer]       = useState(boot?.offer ?? null);
  const [products, setProducts] = useState(boot?.products ?? []);
  const [loading, setLoading]   = useState(!boot);
  const [missing, setMissing]   = useState(false);

  const load = useCallback(() => {
    setLoading(true);
    // The offer and its products are two requests on purpose: the products
    // come from the same catalogue endpoint, payload and cache every other
    // product grid uses, so a card here cannot differ from one anywhere else.
    Promise.all([
      api.get(`products/offers/${slug}/`),
      api.get(`products/catalog/?offer=${encodeURIComponent(slug)}`),
    ])
      .then(([offerRes, productRes]) => {
        setOffer(offerRes.data);
        setProducts(productRes.data?.results ?? productRes.data ?? []);
        setMissing(false);
      })
      // 404 is the ordinary case for an offer that has ended, not a fault:
      // the server stops serving it the moment it stops being live.
      .catch(err => { if (err.response?.status === 404) setMissing(true); })
      .finally(() => setLoading(false));
  }, [slug]);

  useEffect(() => { load(); }, [load]);

  usePrerenderReady(!loading);

  if (loading && !offer) {
    return (
      <div className="flex items-center justify-center min-h-[60vh] bg-gray-50 dark:bg-zinc-950">
        <Loader className="animate-spin text-accent w-10 h-10" />
      </div>
    );
  }

  if (missing || !offer) {
    return (
      <div className="p-10 bg-gray-50 dark:bg-zinc-950 min-h-[60vh]">
        <Seo title="Offer not found" description={SITE_DESCRIPTION} canonical={`/offers/${slug}`} noindex />
        <div className="max-w-xl mx-auto text-center py-20">
          <BadgePercent className="text-gray-300 dark:text-zinc-700 w-16 h-16 mx-auto mb-4" />
          <h1 className="text-gray-900 dark:text-zinc-100 text-2xl font-black mb-2">This offer has finished</h1>
          <p className="text-gray-500 dark:text-zinc-400">It may have ended, or not started yet.</p>
          <Link to="/offers" className="mt-6 inline-flex items-center gap-2 bg-accent text-white font-bold px-6 py-3 rounded-full text-sm">
            See what is running now
          </Link>
        </div>
      </div>
    );
  }

  const crumbs = [
    { name: 'Home', path: '/' },
    { name: 'Offers', path: '/offers' },
    { name: offer.title, path: `/offers/${offer.slug}` },
  ];

  return (
    <div className="bg-gray-50 dark:bg-zinc-950 min-h-screen">
      <BootstrapData id={`offer:${slug}`} data={{ offer, products: forBootstrap(products) }} />
      <Seo
        title={offer.title}
        description={offer.headline || `${offer.title} — wholesale offer at Pronoun Jeans.`}
        canonical={`/offers/${offer.slug}`}
        image={offer.image}
      >
        <JsonLd data={breadcrumbSchema(crumbs)} />
      </Seo>

      {/* ── Offer header ── */}
      <header className="relative overflow-hidden bg-zinc-900">
        {offer.image && (
          <ResponsiveImage src={offer.image} alt={offer.title} priority
            sizes="100vw"
            className="absolute inset-0 w-full h-full object-cover opacity-45" />
        )}
        <div className="absolute inset-0 bg-gradient-to-r from-black/85 via-black/60 to-black/30" />

        <div className="relative max-w-6xl mx-auto px-6 sm:px-10 py-14 sm:py-20">
          <Link to="/offers"
            className="inline-flex items-center gap-2 text-white/60 hover:text-white transition-colors mb-6 text-sm font-semibold">
            <ArrowLeft className="w-4 h-4" /> All offers
          </Link>

          <div className="flex flex-wrap items-center gap-3 mb-4">
            {offer.discount_label && (
              <span className="bg-accent text-white text-xs font-black uppercase tracking-widest px-3 py-1.5 rounded-full">
                {offer.discount_label}
              </span>
            )}
            {offerEndsLabel(offer.ends_at) && (
              <span className="inline-flex items-center gap-1.5 text-white/70 text-xs font-bold bg-white/10 border border-white/20 px-3 py-1.5 rounded-full">
                <Clock className="w-3.5 h-3.5" /> {offerEndsLabel(offer.ends_at)}
              </span>
            )}
          </div>

          <h1 className="text-white text-4xl sm:text-5xl font-black leading-tight max-w-3xl">{offer.title}</h1>
          {offer.headline && (
            <p className="text-white/75 text-lg mt-3 max-w-2xl">{offer.headline}</p>
          )}

          {offer.coupon_code && (
            <div className="mt-7">
              <CouponCode code={offer.coupon_code} terms={offer.coupon_terms} />
            </div>
          )}
        </div>
      </header>

      <div className="max-w-6xl mx-auto px-6 sm:px-10 py-12">
        {offer.description && (
          <div className="max-w-3xl mb-10">
            <h2 className="text-gray-900 dark:text-zinc-100 text-lg font-black mb-2">Offer details</h2>
            {offer.description.split(/\n{2,}/).map((para, i) => (
              <p key={i} className="text-gray-600 dark:text-zinc-400 text-sm leading-relaxed mb-2">{para}</p>
            ))}
          </div>
        )}

        <div className="flex items-center gap-2 mb-6">
          <Tag className="text-accent w-4 h-4" />
          <h2 className="text-gray-900 dark:text-zinc-100 text-2xl font-black">
            {products.length} product{products.length === 1 ? '' : 's'} in this offer
          </h2>
        </div>

        {loading && products.length === 0 ? (
          <div className="flex items-center justify-center py-28">
            <Loader className="animate-spin text-accent w-10 h-10" />
          </div>
        ) : products.length === 0 ? (
          <div className="text-center py-20">
            <Package className="text-gray-300 dark:text-zinc-700 w-16 h-16 mx-auto mb-4" />
            <p className="text-gray-500 dark:text-zinc-400 text-lg">
              Nothing is listed under this offer yet.
            </p>
            <Link to="/catalog" className="mt-4 inline-flex items-center gap-1 text-accent text-sm font-bold hover:underline">
              Browse the full catalogue
            </Link>
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-8">
            {products.map(product => (
              <ProductCard key={product.id} product={product}
                isAuthenticated={isAuthenticated} badge={offer.discount_label} />
            ))}
          </div>
        )}
      </div>
    </div>
  );
};

export default OfferDetail;
