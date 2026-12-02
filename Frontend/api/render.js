// Server-rendered HTML for the pages search engines need to read:
//   /                 → page=home
//   /catalog          → page=catalog
//   /catalog/:slug    → page=category
//   /product/:slug    → page=product
//   /about            → page=about
//   /contact          → page=contact
// (wired up by the rewrites in vercel.json).
//
// Why this exists: the storefront is a client-rendered SPA, so the HTML a
// crawler first receives had an empty <div id="root"> — no H1, no product
// text, one generic title for every URL. This function takes the built SPA
// shell, fills <head> with the page's real title/description/canonical and
// fills #root with real, readable content (H1, copy, product and category
// links), then sends it. React boots on top exactly as before and replaces
// #root with the interactive page.
//
// Deliberately NOT a prerender: no headless browser, nothing at build time.
// It is plain string templating over the public API, cached at Vercel's edge.
//
// Anything rendered here must also be on the React page (same copy, from
// src/content/seoContent.js) — the server HTML is a faithful preview of the
// page, never content only crawlers see.

import fs from 'node:fs/promises';
import path from 'node:path';

import {
  SITE_URL, absoluteUrl, apiGet, escapeHtml as esc, listCategories, listProducts,
} from './_lib/catalog.js';
import {
  BRAND, BUSINESS, ADDRESS_LINES, SITE_DESCRIPTION, HOME_HEADING, HOME_TITLE, HOME_INTRO, HOME_ABOUT, HOME_FAQS,
  CATALOG_TITLE, CATALOG_DESCRIPTION,
  ABOUT_TITLE, ABOUT_DESCRIPTION,
  CONTACT_TITLE, CONTACT_DESCRIPTION, CONTACT_HEADING, CONTACT_INTRO,
  categoryContent, faqSchema, moqLabel, piecesLabel, sizeRanges, plainText,
  withBrandSuffix, clampDescription,
  productSeoTitle, productSeoDescription, categorySeoTitle, categorySeoDescription,
  formatPhone, telHref, waHref, WHATSAPP_ENQUIRY, productEnquiry, mark, grievanceContact,
} from '../src/content/seoContent.js';
import { aboutContent, aboutAddressLines, aboutHighlights } from '../src/content/aboutContent.js';
import { legalPage, contactValue, LEGAL_SLUGS } from '../src/content/legalContent.js';
// The LocalBusiness builder, shared with src/config/schema.js. This file used
// to carry its own hand-copied contactSchema(), which is how the server HTML
// came to publish different opening hours from the React page.
import { contactLocalBusinessSchema } from '../src/content/schemaBuilders.js';
// The same 1200x630 Cloudinary derivative the React <Seo> builds. Shared, not
// re-stated here: this head is the one a scraper actually reads, so it must
// name the identical image the page claims once React has booted.
import { cldOgUrl } from '../src/utils/cloudinary.js';

const DEFAULT_OG_IMAGE = `${SITE_URL}/og-default.jpg`;

// ── The SPA shell ───────────────────────────────────────────────────────────
//
// vite.config.js emits the built index.html as dist/app.html (so that "/" is
// not a static file and reaches this function). vercel.json ships that file
// inside this function's own bundle (functions → includeFiles), so the shell
// is normally read straight off the local filesystem — the same path used
// under `vercel dev`.
//
// The network fetch is the fallback, and it is only trusted briefly. The
// earlier reasoning here — the function is per-deploy, so its cached shell
// cannot go stale — missed that the fetch goes through the public CDN, which
// for a short window after a deploy still answers with the *previous*
// deploy's /app. That shell names asset bundles this deployment no longer
// serves, so the SSR text renders and then React never boots because its
// <script> 404s. Caching it for the life of the instance made that outage
// permanent; a short TTL lets the next request heal it.

const NETWORK_SHELL_TTL_MS = 60_000;

let shellPromise = null;
let shellExpires = 0;

async function loadShell(origin) {
  const candidates = [
    path.join(process.cwd(), 'dist', 'app.html'),
    path.join(process.cwd(), 'app.html'),
  ];
  for (const file of candidates) {
    // Local: this deployment's own shell, so it can be kept indefinitely.
    try { return { html: await fs.readFile(file, 'utf8'), ttl: Infinity }; } catch { /* try the next */ }
  }
  // Preview deployments sit behind Vercel Authentication; the automation
  // bypass secret (when configured) lets the function read its own shell.
  const bypass = process.env.VERCEL_AUTOMATION_BYPASS_SECRET;
  // `/app` (cleanUrls form of app.html). In production read it from the
  // public domain: the forwarded host there can be the *.vercel.app
  // deployment URL, which sits behind Vercel Authentication and answers with
  // a login page instead of the shell.
  const base = process.env.VERCEL_ENV === 'production' ? SITE_URL : origin;
  const res = await fetch(`${base}/app`, {
    redirect: 'follow',
    headers: bypass ? { 'x-vercel-protection-bypass': bypass } : {},
  });
  if (!res.ok) throw new Error(`shell fetch → ${res.status}`);
  const html = await res.text();
  if (!/<div id="root">\s*<\/div>/.test(html)) throw new Error('shell fetch returned something other than the app shell');
  return { html, ttl: NETWORK_SHELL_TTL_MS };
}

function getShell(origin) {
  if (!shellPromise || Date.now() >= shellExpires) {
    // Set provisionally before awaiting, so concurrent requests on a cold
    // instance share one load instead of starting a fetch each.
    shellExpires = Date.now() + NETWORK_SHELL_TTL_MS;
    shellPromise = loadShell(origin)
      .then(({ html, ttl }) => {
        shellExpires = ttl === Infinity ? Infinity : Date.now() + ttl;
        return html;
      })
      .catch((err) => { shellPromise = null; shellExpires = 0; throw err; });
  }
  return shellPromise;
}

// ── HTML helpers ────────────────────────────────────────────────────────────

const jsonForScript = (data) => JSON.stringify(data).replace(/</g, '\\u003c');

const bootstrap = (key, data) =>
  `<script type="application/json" data-bootstrap="${esc(key)}">${jsonForScript(data)}</script>`;

// Every head tag carries data-default-meta, which <Seo> removes on mount
// before adding its own — so the server tags and React's never coexist.
function headTags({ title, description, canonical, image, type = 'website', noindex = false, jsonLd = [] }) {
  const t = esc(title);
  const d = esc(description);
  const u = esc(canonical);
  // Never the raw upload: a 1-2 MB portrait original is over WhatsApp's
  // preview limit, and it drops the image rather than resize it — the share
  // card then falls back to the apple-touch-icon (the bare logo). cldOgUrl
  // returns null for anything not on Cloudinary, where the frame can't be
  // guaranteed, and the site card is the honest answer there.
  const img = esc(cldOgUrl(image) || DEFAULT_OG_IMAGE);
  return [
    `<title data-default-meta>${t}</title>`,
    `<meta data-default-meta name="description" content="${d}" />`,
    `<link data-default-meta rel="canonical" href="${u}" />`,
    noindex && '<meta data-default-meta name="robots" content="noindex, nofollow" />',
    `<meta data-default-meta property="og:type" content="${esc(type)}" />`,
    `<meta data-default-meta property="og:site_name" content="${esc(BRAND)}" />`,
    `<meta data-default-meta property="og:title" content="${t}" />`,
    `<meta data-default-meta property="og:description" content="${d}" />`,
    `<meta data-default-meta property="og:url" content="${u}" />`,
    `<meta data-default-meta property="og:image" content="${img}" />`,
    `<meta data-default-meta property="og:image:secure_url" content="${img}" />`,
    '<meta data-default-meta property="og:image:type" content="image/jpeg" />',
    // True by construction: every URL above is either the 1200x630 Cloudinary
    // derivative or og-default.jpg, which is generated at that same size.
    '<meta data-default-meta property="og:image:width" content="1200" />',
    '<meta data-default-meta property="og:image:height" content="630" />',
    `<meta data-default-meta property="og:image:alt" content="${t}" />`,
    '<meta data-default-meta property="og:locale" content="en_IN" />',
    '<meta data-default-meta name="twitter:card" content="summary_large_image" />',
    `<meta data-default-meta name="twitter:title" content="${t}" />`,
    `<meta data-default-meta name="twitter:description" content="${d}" />`,
    `<meta data-default-meta name="twitter:image" content="${img}" />`,
    `<meta data-default-meta name="twitter:image:alt" content="${t}" />`,
    ...jsonLd.map((data) =>
      `<script data-default-meta type="application/ld+json">${jsonForScript(data)}</script>`),
  ].filter(Boolean).join('\n    ');
}

const DEFAULT_TAG = /<(title|meta|link)\b[^>]*\bdata-default-meta\b[^>]*>(?:[^<]*<\/title>)?\s*/gi;

// The replacements are passed as functions, not strings: in a replacement
// string `$$`, `$&`, `` $` `` and `$1` are special, so JSON-LD carrying
// priceRange "$$" arrived as "$", and a product name holding `$&` would paste
// the matched tag — or the whole document before it — into the page.
function assemble(shell, { head, body, data = '' }) {
  return shell
    .replace(DEFAULT_TAG, '')
    .replace('</head>', () => `    ${head}\n  </head>`)
    .replace(/<div id="root">\s*<\/div>/, () => `<div id="root">${data}<div class="ssr">${body}</div></div>`);
}

// Readable without JavaScript, and close enough to the real layout that the
// hand-over to React is not a jolt. Scoped to .ssr so it cannot leak.
const SSR_STYLE = `<style>
.ssr{max-width:72rem;margin:0 auto;padding:2rem 1.25rem;font-family:system-ui,-apple-system,"Segoe UI",sans-serif;color:#18181b;line-height:1.6}
.ssr nav{font-size:.85rem;margin-bottom:1rem}.ssr nav a{color:#dc2626;margin-right:.75rem}
.ssr h1{font-size:2rem;font-weight:800;line-height:1.2;margin:.25rem 0 .75rem}
.ssr h2{font-size:1.35rem;font-weight:800;margin:2rem 0 .75rem}.ssr h3{font-size:1rem;font-weight:700;margin:1rem 0 .25rem}
.ssr p{margin:.5rem 0;max-width:48rem;color:#3f3f46}.ssr a{color:inherit}
.ssr ul.grid{list-style:none;padding:0;display:grid;gap:1rem;grid-template-columns:repeat(auto-fill,minmax(14rem,1fr))}
.ssr ul.grid img{width:100%;height:12rem;object-fit:cover;border-radius:.75rem;background:#f4f4f5}
.ssr ul.grid a{display:block;text-decoration:none;font-weight:600}
.ssr .hero-img{max-width:28rem;width:100%;border-radius:1rem}
.ssr dl{display:grid;grid-template-columns:max-content 1fr;gap:.25rem 1rem}.ssr dt{font-weight:700}
@media (prefers-color-scheme:dark){.ssr{color:#f4f4f5}.ssr p{color:#a1a1aa}}
</style>`;

const crumbs = (items) => `<nav aria-label="Breadcrumb">${items
  .map(({ name, path: p }) => `<a href="${esc(p)}">${esc(name)}</a>`).join(' › ')}</nav>`;

const breadcrumbSchema = (items) => ({
  '@context': 'https://schema.org',
  '@type': 'BreadcrumbList',
  itemListElement: items.map((item, i) => ({
    '@type': 'ListItem', position: i + 1, name: item.name, item: absoluteUrl(item.path),
  })),
});

const faqBlock = (faqs) => faqs.length ? `
  <section><h2>Frequently asked questions</h2>
  ${faqs.map((f) => `<h3>${esc(f.q)}</h3><p>${esc(f.a)}</p>`).join('\n  ')}
  </section>` : '';

const productCard = (p) => `<li><a href="/product/${esc(p.slug)}">${p.image
  ? `<img src="${esc(p.image)}" alt="${esc(p.name)}" loading="lazy" width="400" height="400" />` : ''}
  <span>${esc(p.name)}</span></a></li>`;

const categoryCard = (c) => `<li><a href="/catalog/${esc(c.slug)}">${c.image
  ? `<img src="${esc(c.image)}" alt="${esc(c.name)}" loading="lazy" width="400" height="300" />` : ''}
  <span>${esc(c.name)}</span></a></li>`;

const paragraphs = (list) => list.map((p) => `<p>${esc(p)}</p>`).join('\n  ');

// Mirrors CategoryProducts.jsx's forBootstrap: just what a card renders.
const cardData = (products) => products.map((p) => ({
  id: p.id, slug: p.slug, name: p.name, image: p.image,
  category_name: p.category_name, moq: p.moq,
  variations: (p.variations ?? []).map((v) => ({ id: v.id, pieces: v.pieces, size: v.size })),
}));

// ── Pages ───────────────────────────────────────────────────────────────────

async function homePage() {
  const [categories, products, slides] = await Promise.all([
    listCategories(), listProducts(), apiGet('products/hero-slides/').catch(() => []),
  ]);
  const shown = categories.slice(0, 6);
  return {
    head: headTags({
      title: withBrandSuffix(HOME_TITLE),
      description: clampDescription(SITE_DESCRIPTION),
      canonical: absoluteUrl('/'),
      jsonLd: [faqSchema(HOME_FAQS)],
    }),
    data: bootstrap('home', { slides: Array.isArray(slides) ? slides : [], categories: shown }),
    body: `
  <h1>${esc(HOME_HEADING)}</h1>
  <p>${esc(HOME_INTRO)}</p>
  <h2>Shop by category</h2>
  <ul class="grid">${categories.map(categoryCard).join('')}</ul>
  <h2>About Pronoun Jeans</h2>
  ${paragraphs(HOME_ABOUT)}
  <h2>Latest wholesale styles</h2>
  <ul class="grid">${products.slice(0, 12).map(productCard).join('')}</ul>
  ${faqBlock(HOME_FAQS)}`,
  };
}

async function offersPage() {
  const offers = (await apiGet('products/offers/')) ?? [];
  const list = Array.isArray(offers) ? offers : [];
  return {
    head: headTags({
      title: withBrandSuffix('Wholesale Offers & Deals'),
      description: clampDescription(
        `Current wholesale offers on Pronoun Jeans men's bottom-wear. ${SITE_DESCRIPTION}`),
      canonical: absoluteUrl('/offers'),
    }),
    data: bootstrap('offers', { offers: list }),
    body: `
  <h1>Running offers</h1>
  <p>Every deal on now, and the products each one covers.</p>
  ${list.length
    ? `<ul class="grid">${list.map((o) => `<li><a href="/offers/${esc(o.slug)}">
    ${o.image ? `<img src="${esc(o.image)}" alt="${esc(o.title)}" loading="lazy" width="400" height="300" />` : ''}
    <span>${esc(o.title)}${o.discount_label ? ` — ${esc(o.discount_label)}` : ''}</span></a>
    ${o.headline ? `<p>${esc(o.headline)}</p>` : ''}</li>`).join('')}</ul>`
    : '<p>No offers are running just now. <a href="/catalog">Browse the full catalogue</a>.</p>'}`,
  };
}

async function offerPage(slug) {
  const offer = await apiGet(`products/offers/${encodeURIComponent(slug)}/`);
  // Null is the ordinary case for an offer that has ended: the API stops
  // serving it, and the handler turns this into a real 404 rather than a page
  // advertising a finished sale.
  if (!offer) return null;

  const products = (await listProducts(`offer=${encodeURIComponent(slug)}`)) ?? [];
  const items = [
    { name: 'Home', path: '/' },
    { name: 'Offers', path: '/offers' },
    { name: offer.title, path: `/offers/${offer.slug}` },
  ];
  return {
    head: headTags({
      title: withBrandSuffix(offer.title),
      description: clampDescription(offer.headline || `${offer.title} — wholesale offer at Pronoun Jeans.`),
      canonical: absoluteUrl(`/offers/${offer.slug}`),
      image: offer.image,
      jsonLd: [breadcrumbSchema(items)],
    }),
    data: bootstrap(`offer:${slug}`, { offer, products: cardData(products) }),
    body: `
  ${crumbs(items)}
  <h1>${esc(offer.title)}</h1>
  ${offer.headline ? `<p>${esc(offer.headline)}</p>` : ''}
  ${offer.coupon_code ? `<p>Use code <strong>${esc(offer.coupon_code)}</strong> at checkout.</p>` : ''}
  ${offer.description ? `<p>${esc(offer.description)}</p>` : ''}
  <h2>${products.length} product${products.length === 1 ? '' : 's'} in this offer</h2>
  ${products.length
    ? `<ul class="grid">${products.map(productCard).join('')}</ul>`
    : '<p><a href="/catalog">Browse the full catalogue</a>.</p>'}`,
  };
}

async function catalogPage() {
  const [categories, products] = await Promise.all([listCategories(), listProducts()]);
  const items = [{ name: 'Home', path: '/' }, { name: 'Catalogue', path: '/catalog' }];
  return {
    head: headTags({
      title: withBrandSuffix(CATALOG_TITLE),
      description: clampDescription(CATALOG_DESCRIPTION),
      canonical: absoluteUrl('/catalog'),
      jsonLd: [breadcrumbSchema(items)],
    }),
    data: bootstrap('catalog', { categories }),
    body: `
  ${crumbs(items)}
  <h1>Wholesale Men's Bottom-wear Catalogue</h1>
  <p>${esc(CATALOG_DESCRIPTION)}</p>
  ${categories.map((c) => {
    const inCat = products.filter((p) => p.category === c.id || p.category_name === c.name);
    return `<section>
    <h2><a href="/catalog/${esc(c.slug)}">${esc(c.name)}</a></h2>
    <p>${esc(categoryContent(c).paragraphs[0])}</p>
    ${inCat.length ? `<ul>${inCat.map((p) => `<li><a href="/product/${esc(p.slug)}">${esc(p.name)}</a></li>`).join('')}</ul>` : ''}
  </section>`;
  }).join('\n  ')}`,
  };
}

async function categoryPage(slug) {
  const category = await apiGet(`products/categories/${encodeURIComponent(slug)}/`);
  if (!category) return null;
  const products = await listProducts(`category=${encodeURIComponent(slug)}`);
  const copy = categoryContent(category);
  const items = [
    { name: 'Home', path: '/' },
    { name: 'Catalogue', path: '/catalog' },
    { name: category.name, path: `/catalog/${category.slug}` },
  ];
  return {
    head: headTags({
      title: withBrandSuffix(categorySeoTitle(category)),
      description: clampDescription((category.description || '').trim() || categorySeoDescription(category)),
      canonical: absoluteUrl(`/catalog/${category.slug}`),
      image: category.image,
      jsonLd: [breadcrumbSchema(items), faqSchema(copy.faqs)],
    }),
    data: bootstrap(`category:${slug}`, {
      name: category.name,
      description: category.description || '',
      content: category.content || '',
      faqs: category.faqs || [],
      subcategories: category.subcategories || [],
      products: cardData(products),
    }),
    body: `
  ${crumbs(items)}
  <h1>${esc(category.name)}</h1>
  <p>${products.length} product${products.length === 1 ? '' : 's'} available</p>
  <ul class="grid">${products.map(productCard).join('')}</ul>
  <section>
  <h2>${esc(copy.heading)}</h2>
  ${paragraphs(copy.paragraphs)}
  </section>
  ${faqBlock(copy.faqs)}`,
  };
}

async function productPage(slug) {
  const [product, categories] = await Promise.all([
    apiGet(`products/catalog/${encodeURIComponent(slug)}/`),
    listCategories().catch(() => []),
  ]);
  if (!product) return null;

  const title = withBrandSuffix((product.meta_title || '').trim() || productSeoTitle(product));
  const description = clampDescription((product.meta_description || '').trim() || productSeoDescription(product));
  const categorySlug = categories.find((c) => c.id === product.category)?.slug;
  const items = [
    { name: 'Home', path: '/' },
    { name: 'Catalogue', path: '/catalog' },
    ...(product.category_name
      ? [{ name: product.category_name, path: categorySlug ? `/catalog/${categorySlug}` : '/catalog' }]
      : []),
    { name: product.name, path: `/product/${product.slug}` },
  ];

  const descriptionText = plainText(product.description).split('\n\n');
  const fabricText = plainText(product.fabric_details).split('\n\n');
  const colours = [...new Set((product.variations ?? []).map((v) => v.color_name || v.color).filter((c) => c && c !== 'Default'))];
  const ranges = sizeRanges(product);
  const pcs = piecesLabel(product);
  const specs = [
    ...(product.attributes ?? []).map((a) => [a.name, a.values.join(', ')]),
    ranges.length && ['Size sets', ranges.join(', ')],
    pcs && ['Pieces per set', pcs],
    ['Minimum order', moqLabel(product)],
    colours.length && ['Colours', colours.join(', ')],
  ].filter(Boolean);

  return {
    head: headTags({
      title, description,
      canonical: absoluteUrl(`/product/${product.slug}`),
      image: product.og_image || product.image,
      type: 'product',
    }),
    body: `
  ${crumbs(items)}
  ${product.image ? `<img class="hero-img" src="${esc(product.image)}" alt="${esc(product.name)}" width="600" height="600" />` : ''}
  <h1>${esc(product.name)}</h1>
  ${product.category_name ? `<p>Wholesale ${esc(product.category_name)} by ${esc(BRAND)}, Ahmedabad</p>` : ''}
  <dl>${specs.map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join('')}</dl>
  ${descriptionText.filter(Boolean).length ? `<h2>Product details</h2>\n  ${paragraphs(descriptionText.filter(Boolean))}` : ''}
  ${fabricText.filter(Boolean).length ? `<h2>Fabric</h2>\n  ${paragraphs(fabricText.filter(Boolean))}` : ''}
  <p>Wholesale prices are shown to verified B2B buyers after signing in.</p>
  <p><a href="${esc(waHref(BUSINESS.whatsapp, productEnquiry(product, { url: absoluteUrl(`/product/${product.slug}`) })))}">Enquire about ${esc(product.name)} on WhatsApp</a></p>`,
  };
}

// Renders from src/content/aboutContent.js — the same objects AboutUs.jsx
// renders — so the client's copy exists in exactly one place and the variant
// switch moves both at once.
function aboutPage() {
  const items = [{ name: 'Home', path: '/' }, { name: 'About', path: '/about' }];
  const { h1, tagline, intro, sections, closing } = aboutContent();
  return {
    head: headTags({
      title: withBrandSuffix(ABOUT_TITLE),
      description: clampDescription(ABOUT_DESCRIPTION),
      canonical: absoluteUrl('/about'),
      jsonLd: [breadcrumbSchema(items)],
    }),
    body: `
  ${crumbs(items)}
  <h1>${esc(h1)}</h1>
  <p>${esc(tagline)}</p>
  ${paragraphs(intro ?? [])}
  <dl>${aboutHighlights().map((h) => `<dt>${esc(h.label)}</dt><dd>${esc(h.value)}</dd>`).join('')}</dl>
  ${sections.map((s) => `<section>
  <h2 id="${esc(s.id)}">${esc(s.heading)}</h2>
  ${s.cards
    ? s.cards.map((c) => `<h3>${esc(c.title)}</h3><p>${esc(c.body)}</p>`).join('\n  ')
    : paragraphs(s.paragraphs)}
  </section>`).join('\n  ')}
  ${closing.lines.map((line) => `<p>${esc(line)}</p>`).join('\n  ')}
  ${closing.showAddress ? `<address><p><a href="${esc(BUSINESS.mapUrl)}">${aboutAddressLines().map(esc).join('<br />')}</a></p></address>` : ''}
  <h2>Ready to stock ${esc(mark(BUSINESS.brand))}?</h2>
  <p>Join our network of wholesale partners across India. <a href="/catalog">Browse the wholesale catalogue</a> or <a href="/contact">contact us</a>.</p>`,
  };
}

function contactPage() {
  const items = [{ name: 'Home', path: '/' }, { name: 'Contact', path: '/contact' }];
  return {
    head: headTags({
      title: withBrandSuffix(CONTACT_TITLE),
      description: clampDescription(CONTACT_DESCRIPTION),
      canonical: absoluteUrl('/contact'),
      jsonLd: [breadcrumbSchema(items), contactLocalBusinessSchema(SITE_URL)],
    }),
    body: `
  ${crumbs(items)}
  <h1>${esc(CONTACT_HEADING)}</h1>
  <p>${esc(CONTACT_INTRO)}</p>
  <h2>Our Details</h2>
  <address>
  <p><a href="${esc(BUSINESS.mapUrl)}">${[BUSINESS.displayName, ...ADDRESS_LINES].map(esc).join('<br />')}</a></p>
  <p>Phone: <a href="${esc(telHref(BUSINESS.phone))}">${esc(formatPhone(BUSINESS.phone))}</a></p>
  <p>WhatsApp: <a href="${esc(waHref(BUSINESS.whatsapp, WHATSAPP_ENQUIRY))}">${esc(formatPhone(BUSINESS.whatsapp))}</a></p>
  <p>Email: <a href="mailto:${esc(BUSINESS.email)}">${esc(BUSINESS.email)}</a></p>
  </address>
  <h2>Business Hours</h2>
  <p>${esc(BUSINESS.hoursLabel)}</p>
  ${BUSINESS.closedLabel ? `<p>${esc(BUSINESS.closedLabel)}</p>` : ''}
  <h2>Send us a Message</h2>
  <p>The enquiry form on this page asks for your name, email, mobile number, company and
  requirement. To reach the wholesale team directly instead, message us on
  <a href="${esc(waHref(BUSINESS.whatsapp, WHATSAPP_ENQUIRY))}">WhatsApp at ${esc(formatPhone(BUSINESS.whatsapp))}</a>,
  call <a href="${esc(telHref(BUSINESS.phone))}">${esc(formatPhone(BUSINESS.phone))}</a>
  or email <a href="mailto:${esc(BUSINESS.email)}">${esc(BUSINESS.email)}</a>.</p>
  ${sellerDetailsBlock()}`,
  };
}

// The seller's identity and a reachable grievance contact — the disclosure the
// Consumer Protection (E-Commerce) Rules require to be published. Rendered
// from BUSINESS, and the officer's name is only printed when there is one.
function sellerDetailsBlock() {
  const g = grievanceContact();
  return `<h2>Seller Details</h2>
  <address>
  <p>${esc(BUSINESS.legalName)}<br />${ADDRESS_LINES.map(esc).join('<br />')}</p>
  <p><a href="${esc(SITE_URL)}/">${esc(SITE_URL.replace(/^https?:\/\//, ''))}</a></p>
  <p>Customer care: <a href="${esc(telHref(BUSINESS.phone))}">${esc(formatPhone(BUSINESS.phone))}</a>
  · <a href="mailto:${esc(BUSINESS.email)}">${esc(BUSINESS.email)}</a></p>
  <p>${esc(g.heading)}: ${g.name ? `${esc(g.name)}, ` : ''}${esc(g.designation)}<br />
  <a href="mailto:${esc(g.email)}">${esc(g.email)}</a>
  · <a href="${esc(g.phoneHref)}">${esc(g.phoneDisplay)}</a></p>
  </address>`;
}

// ── Legal pages ─────────────────────────────────────────────────────────────
//
// Rendered from the same src/content/legalContent.js objects the React pages
// render, so the clauses a crawler or a payment-gateway reviewer reads are the
// clauses on the page. These four MUST stay server-rendered: a route without a
// rewrite falls through to the bare /app shell, which renders fine in a
// browser and is invisible to both.

const legalPara = (p) => {
  if (typeof p === 'string') return `<p>${esc(p)}</p>`;
  const at = p.text.indexOf(p.linkText);
  if (at < 0) return `<p>${esc(p.text)}</p>`;
  return `<p>${esc(p.text.slice(0, at))}<a href="${esc(p.href)}">${esc(p.linkText)}</a>${esc(p.text.slice(at + p.linkText.length))}</p>`;
};

const legalList = (node) => (node.list
  ? `<${node.listType === 'ol' ? 'ol' : 'ul'}>${node.list.map((i) => `<li>${esc(i)}</li>`).join('')}</${node.listType === 'ol' ? 'ol' : 'ul'}>`
  : '');

const legalContact = (rows) => (rows
  ? `<dl>${rows.map((row) => {
    const v = row.key ? contactValue(row.key, SITE_URL) : { text: row.text };
    const value = v.href ? `<a href="${esc(v.href)}">${esc(v.text)}</a>` : esc(v.text);
    return `<dt>${esc(row.label)}</dt><dd>${value}</dd>`;
  }).join('')}</dl>`
  : '');

const legalBlock = (node) => [
  ...(node.body ?? []).map(legalPara),
  legalList(node),
  legalContact(node.contactRows),
  ...(node.after ?? []).map(legalPara),
].filter(Boolean).join('\n  ');

function legalPageRender(slug) {
  const page = legalPage(slug, SITE_URL);
  if (!page) return null;
  const items = [{ name: 'Home', path: '/' }, { name: page.title, path: `/${page.slug}` }];
  return {
    head: headTags({
      title: withBrandSuffix(page.title),
      description: clampDescription(page.description),
      canonical: absoluteUrl(`/${page.slug}`),
      jsonLd: [breadcrumbSchema(items)],
    }),
    body: `
  ${crumbs(items)}
  <h1>${esc(page.title)}</h1>
  <p>Last updated: ${esc(page.lastUpdated)}</p>
  ${page.intro.map((p) => `<p>${esc(p)}</p>`).join('\n  ')}
  ${page.sections.map((s, i) => `<section>
  <h2 id="${esc(s.id)}">${i + 1}. ${esc(s.heading)}</h2>
  ${legalBlock(s)}
  ${(s.subsections ?? []).map((sub) => `<h3 id="${esc(sub.id)}">${esc(sub.heading)}</h3>
  ${legalBlock(sub)}`).join('\n  ')}
  </section>`).join('\n  ')}
  ${page.closing.map((line) => `<p>${esc(line)}</p>`).join('\n  ')}`,
  };
}

// ── Handler ─────────────────────────────────────────────────────────────────

const PAGES = {
  home: homePage, catalog: catalogPage, category: categoryPage, product: productPage,
  offers: offersPage, offer: offerPage,
  about: aboutPage, contact: contactPage,
  ...Object.fromEntries(LEGAL_SLUGS.map((slug) => [slug, () => legalPageRender(slug)])),
};

export default async function handler(req, res) {
  const proto = req.headers['x-forwarded-proto'] || 'https';
  const host = req.headers['x-forwarded-host'] || req.headers.host;
  const origin = `${proto}://${host}`;
  const { page = 'home', slug = '' } = req.query ?? {};

  let shell;
  try {
    shell = await getShell(origin);
  } catch (err) {
    console.error('[render] no shell:', err);
    return res.status(500).send('Temporarily unavailable');
  }

  res.setHeader('Content-Type', 'text/html; charset=utf-8');

  const render = PAGES[page];
  let result;
  try {
    result = render ? await render(String(slug)) : null;
  } catch (err) {
    // The API is down or slow: serve the plain SPA shell, which still works
    // for people, and do not let the edge cache the degraded copy.
    console.error(`[render] ${page}/${slug} failed:`, err);
    res.setHeader('Cache-Control', 'no-store');
    return res.status(200).send(shell);
  }

  if (!result) {
    // Unknown category or product slug: a real 404 status (not a soft 404),
    // with the SPA still booting so the visitor sees the NotFound page.
    const html = assemble(shell, {
      head: headTags({
        title: withBrandSuffix('Page not found'),
        description: clampDescription(SITE_DESCRIPTION),
        canonical: absoluteUrl(
          page === 'product' ? `/product/${slug}`
            : page === 'offer' ? `/offers/${slug}`
              : `/catalog/${slug}`),
        noindex: true,
      }),
      body: '<h1>Page not found</h1><p><a href="/catalog">Browse the catalogue</a></p>',
    });
    res.setHeader('Cache-Control', 'public, max-age=0, s-maxage=60');
    return res.status(404).send(html);
  }

  const html = assemble(shell, {
    head: `${result.head}
    ${SSR_STYLE}`,
    body: result.body,
    data: result.data,
  });
  // Ten minutes fresh at the edge, then served stale while it refreshes —
  // crawlers and visitors never wait on a cold API.
  res.setHeader('Cache-Control', 'public, max-age=0, s-maxage=600, stale-while-revalidate=86400');
  return res.status(200).send(html);
}
