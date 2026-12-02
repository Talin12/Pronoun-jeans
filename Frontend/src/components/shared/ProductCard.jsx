import React from 'react';
import { Link } from 'react-router-dom';
import { Package, BadgeCheck, Lock } from 'lucide-react';
import ResponsiveImage from './ResponsiveImage';
import { moqLabel } from '../../content/seoContent';

/**
 * One product in a grid.
 *
 * Lifted out of CategoryProducts so the offer pages show a product exactly as
 * the catalogue does — same MOQ rule, same "login for pricing" lock, same
 * image sizing. A second copy of this markup would have drifted the first
 * time either page was touched.
 *
 * `badge` is the one addition: an offer paints "20% OFF" over the picture.
 * Everything else about the card is identical wherever it appears.
 */
const ProductCard = ({ product, isAuthenticated, badge = null }) => (
  // `block` keeps the anchor laid out exactly as the div was; the card holds
  // nothing else interactive, so it can be one link.
  <Link to={`/product/${product.slug}`}
    className="group block bg-white dark:bg-zinc-900 rounded-2xl overflow-hidden border border-gray-200 dark:border-white/5 hover:border-gray-300 dark:hover:border-white/20 hover:shadow-md transition-all duration-300 hover:-translate-y-1 cursor-pointer">
    <div className="h-64 overflow-hidden relative bg-gray-100 dark:bg-zinc-900">
      {product.image ? (
        <ResponsiveImage src={product.image} alt={product.name}
          sizes="(max-width: 768px) 100vw, (max-width: 1024px) 50vw, 33vw"
          className="w-full h-full object-cover group-hover:scale-105 transition-transform duration-500"
          onError={(e) => { e.target.style.display = 'none'; }} />
      ) : (
        <div className="w-full h-full flex items-center justify-center">
          <Package className="w-16 h-16 text-gray-300 dark:text-zinc-700" />
        </div>
      )}

      {badge && (
        <div className="absolute top-3 left-3 bg-accent text-white text-xs font-black uppercase tracking-wide px-3 py-1 rounded-full shadow-sm">
          {badge}
        </div>
      )}

      {isAuthenticated ? (
        <div className="absolute top-3 right-3 bg-white/90 dark:bg-zinc-900/80 backdrop-blur-sm text-gray-700 dark:text-zinc-300 text-xs font-bold px-3 py-1 rounded-full flex items-center gap-1 border border-gray-200 dark:border-white/10">
          <BadgeCheck className="w-3 h-3" /> MOQ: {moqLabel(product)}
        </div>
      ) : (
        <div className="absolute top-3 right-3 bg-white/90 dark:bg-zinc-900/80 backdrop-blur-sm text-gray-400 dark:text-zinc-500 text-xs font-bold px-3 py-1 rounded-full flex items-center gap-1 border border-gray-200 dark:border-white/10">
          <Lock className="w-3 h-3" /> Login for pricing
        </div>
      )}
    </div>
    <div className="p-5">
      <p className="text-accent text-xs font-bold uppercase tracking-widest mb-1">{product.category_name || 'UNCATEGORIZED'}</p>
      <h3 className="text-gray-900 dark:text-zinc-100 font-bold text-lg leading-snug mb-3 line-clamp-2">{product.name}</h3>
      <p className="text-gray-500 dark:text-zinc-500 text-sm mb-4">
        {(product.variations ?? []).length} variation{(product.variations ?? []).length !== 1 ? 's' : ''} available
      </p>
      <div className="w-full bg-accent hover:bg-red-700 text-white font-semibold py-2.5 rounded-xl transition-colors duration-200 text-sm text-center">
        {isAuthenticated ? 'View Variations' : 'View Product'}
      </div>
    </div>
  </Link>
);

export default ProductCard;
