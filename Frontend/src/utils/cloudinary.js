// Helpers to derive responsive Cloudinary variants from an existing image URL.
//
// The storefront already receives full Cloudinary URLs (e.g.
// https://res.cloudinary.com/<cloud>/image/upload/v123/products/foo.jpg).
// Inserting a transformation segment after `/upload/` lets Cloudinary generate
// a right-sized, modern-format derivative on the fly — no stored variants, no
// backend change, works on today's data as well as migrated media-library URLs.

export const SRCSET_WIDTHS = [200, 400, 800, 1600];

export function isCloudinaryUrl(url) {
  return typeof url === 'string'
    && url.includes('res.cloudinary.com')
    && url.includes('/upload/');
}

// Build a transformed URL. `f_auto` negotiates AVIF/WebP/JPEG per browser,
// `q_auto` picks quality, `c_limit` never upscales past the original.
export function cldUrl(url, { width, quality = 'auto', format = 'auto' } = {}) {
  if (!isCloudinaryUrl(url)) return url;
  const parts = [`f_${format}`, `q_${quality}`];
  if (width) { parts.push(`w_${width}`, 'c_limit'); }
  return url.replace('/upload/', `/upload/${parts.join(',')}/`);
}

export function cldSrcSet(url, widths = SRCSET_WIDTHS) {
  if (!isCloudinaryUrl(url)) return undefined;
  return widths.map((w) => `${cldUrl(url, { width: w })} ${w}w`).join(', ');
}

// Open Graph and Twitter want a fixed 1200x630 frame, and both cache the first
// image they see — so the tag has to state dimensions that are actually true.
// Cloudinary renders any source image into exactly that frame, which means
// product pages get their own share card instead of falling back to the site
// default. `f_jpg` avoids serving AVIF to scrapers that only decode JPEG/PNG.
// Returns null for non-Cloudinary URLs, so callers can fall back rather than
// publish a size they cannot vouch for.
//
// Two reasons this is never the raw upload URL:
//
//   1. Size. WhatsApp refuses a preview image much over ~600 KB and silently
//      falls back to the page's apple-touch-icon — which is how a shared
//      product link came to show the PRO-NOUN logo instead of the garment.
//      The originals are 1-2 MB; q_auto at 1200px lands around 40 KB.
//   2. Shape. Product shots here are portrait (2:3) marketing cards carrying
//      the design number, MRP and size run. `c_pad,b_auto` letterboxes the
//      whole card into the 1.91:1 frame against a background sampled from the
//      image itself; `c_fill` would fill the frame but cut that text off.
export function cldOgUrl(url) {
  if (!isCloudinaryUrl(url)) return null;
  return url.replace('/upload/', '/upload/f_jpg,q_auto,w_1200,h_630,c_pad,b_auto/');
}

// ── Video ────────────────────────────────────────────────────────────────────

/**
 * mm:ss for a duration in seconds — the label on a gallery video thumbnail.
 *
 * Blank rather than "0:00" when the length is unknown: a video whose duration
 * the API did not report should show no badge at all, not a badge claiming it
 * is empty.
 */
export function formatDuration(seconds) {
  if (seconds == null || Number.isNaN(seconds)) return '';
  const total = Math.round(seconds);
  return `${Math.floor(total / 60)}:${String(total % 60).padStart(2, '0')}`;
}
