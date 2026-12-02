import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { BadgePercent, ArrowRight, Loader, Package, Clock } from 'lucide-react';
import api from '../api/axios';
import ResponsiveImage from '../components/shared/ResponsiveImage';
import Seo from '../components/seo/Seo';
import { SITE_DESCRIPTION } from '../content/seoContent';
import { usePrerenderReady } from '../hooks/usePrerenderReady';
import BootstrapData from '../lib/BootstrapData';
import { readBootstrap } from '../lib/bootstrap';
import { offerEndsLabel } from '../utils/offers';

const BOOTSTRAP = readBootstrap('offers');

/**
 * Everything currently on offer, one card each.
 *
 * The server decides which offers are live — switched on, started, not
 * finished — so this page never has to reason about dates, and can never
 * advertise a sale that ended last night because a device clock is wrong.
 */
const Offers = () => {
  const [offers, setOffers]   = useState(BOOTSTRAP?.offers ?? []);
  const [loading, setLoading] = useState(!BOOTSTRAP);

  useEffect(() => {
    api.get('products/offers/')
      .then(res => setOffers(res.data?.results ?? res.data ?? []))
      .catch(() => {})
      .finally(() => setLoading(false));
  }, []);

  usePrerenderReady(!loading);

  return (
    <div className="p-6 sm:p-10 bg-gray-50 dark:bg-zinc-950 min-h-screen">
      <BootstrapData id="offers" data={{ offers }} />
      <Seo
        title="Wholesale Offers & Deals"
        description={`Current wholesale offers on Pronoun Jeans bottom-wear. ${SITE_DESCRIPTION}`}
        canonical="/offers"
      />

      <div className="max-w-6xl mx-auto">
        <div className="mb-10">
          <div className="flex items-center gap-2 mb-2">
            <BadgePercent className="text-accent w-5 h-5" />
            <span className="text-accent text-xs font-bold uppercase tracking-widest">Offers</span>
          </div>
          <h1 className="text-gray-900 dark:text-zinc-100 text-4xl font-black">Running offers</h1>
          <p className="text-gray-500 dark:text-zinc-400 mt-2">
            Every deal on now, and the products each one covers.
          </p>
        </div>

        {loading && offers.length === 0 ? (
          <div className="flex items-center justify-center py-28">
            <Loader className="animate-spin text-accent w-10 h-10" />
          </div>
        ) : offers.length === 0 ? (
          <div className="text-center py-20">
            <BadgePercent className="text-gray-300 dark:text-zinc-700 w-16 h-16 mx-auto mb-4" />
            <p className="text-gray-500 dark:text-zinc-400 text-lg">No offers are running just now.</p>
            <Link to="/catalog" className="mt-4 inline-flex items-center gap-1 text-accent text-sm font-bold hover:underline">
              Browse the full catalogue <ArrowRight className="w-3.5 h-3.5" />
            </Link>
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
            {offers.map(offer => (
              <Link key={offer.id} to={`/offers/${offer.slug}`}
                className="group block bg-white dark:bg-zinc-900 rounded-2xl overflow-hidden border border-gray-200 dark:border-white/5 hover:border-accent/40 hover:shadow-md transition-all duration-300 hover:-translate-y-1">
                <div className="h-52 relative bg-gray-100 dark:bg-zinc-800 overflow-hidden">
                  {offer.image ? (
                    <ResponsiveImage src={offer.image} alt={offer.title}
                      sizes="(max-width: 768px) 100vw, 50vw"
                      className="w-full h-full object-cover group-hover:scale-105 transition-transform duration-500" />
                  ) : (
                    <div className="w-full h-full flex items-center justify-center bg-gradient-to-br from-accent/15 to-accent/5">
                      <BadgePercent className="w-14 h-14 text-accent/40" />
                    </div>
                  )}
                  {offer.discount_label && (
                    <span className="absolute top-3 left-3 bg-accent text-white text-xs font-black uppercase tracking-wide px-3 py-1.5 rounded-full shadow-sm">
                      {offer.discount_label}
                    </span>
                  )}
                </div>

                <div className="p-6">
                  <h2 className="text-gray-900 dark:text-zinc-100 text-xl font-black leading-snug">{offer.title}</h2>
                  {offer.headline && (
                    <p className="text-gray-600 dark:text-zinc-400 text-sm mt-1.5 line-clamp-2">{offer.headline}</p>
                  )}

                  <div className="flex items-center gap-4 mt-4 text-xs font-semibold text-gray-500 dark:text-zinc-500">
                    <span className="inline-flex items-center gap-1.5">
                      <Package className="w-3.5 h-3.5" />
                      {offer.product_count} product{offer.product_count === 1 ? '' : 's'}
                    </span>
                    {offerEndsLabel(offer.ends_at) && (
                      <span className="inline-flex items-center gap-1.5">
                        <Clock className="w-3.5 h-3.5" /> {offerEndsLabel(offer.ends_at)}
                      </span>
                    )}
                  </div>

                  <span className="inline-flex items-center gap-1.5 text-accent text-sm font-bold mt-5">
                    See the products <ArrowRight className="w-3.5 h-3.5 group-hover:translate-x-0.5 transition-transform" />
                  </span>
                </div>
              </Link>
            ))}
          </div>
        )}
      </div>
    </div>
  );
};

export default Offers;
