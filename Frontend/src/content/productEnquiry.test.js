// What the WhatsApp enquiry link is allowed to say.
//
// The message is built in one place and sent from three — the floating button,
// the product page's own button, and the server-rendered HTML — so these
// assert the parts that matter to the shop reading the message and to the
// buyer whose prices must not leak into a public URL.
//
// Run with `npm test` (node --test, no test framework).

import { test } from 'node:test';
import assert from 'node:assert/strict';

import {
  BRAND, BUSINESS, WHATSAPP_ENQUIRY, productEnquiry, waHref, moqLabel,
} from './seoContent.js';

const PRODUCT = {
  name: "D. NO. 1940 | PRO-NOUN® Men's Premium Cotton Cargo Track Pant",
  slug: 'd-no-1940-pro-noun-mens-premium-cotton-cargo-track-pant',
  category_name: 'Cargo Pant',
  moq: 1,
  variations: [
    { pieces: 4, size: 'L TO 3XL', color_name: 'Beige', b2b_price: '740.00', set_price: '2960.00' },
  ],
};

const PAGE_URL = `https://www.pronounjeans.com/product/${PRODUCT.slug}`;

test('the enquiry names the product the buyer was looking at', () => {
  const text = productEnquiry(PRODUCT, { url: PAGE_URL });
  // The design number lives inside the name, and is the one thing the shop
  // needs to identify the style.
  assert.ok(text.includes(PRODUCT.name), 'the full product name must appear');
  assert.ok(text.includes('D. NO. 1940'), 'the design number must survive');
  assert.ok(text.includes(PAGE_URL), 'the page URL lets the shop open the same product');
  assert.ok(text.includes(PRODUCT.category_name));
  assert.ok(text.includes(moqLabel(PRODUCT)), 'the MOQ is stated, not asked for');
  assert.ok(text.startsWith(`Hello ${BRAND}!`));
});

test('the selected colour is carried only when one is selected', () => {
  assert.ok(productEnquiry(PRODUCT, { url: PAGE_URL, colour: 'Beige' }).includes('Colour: Beige'));
  assert.ok(!productEnquiry(PRODUCT, { url: PAGE_URL }).includes('Colour:'));
});

test('no price reaches the message — a wa.me link is a public URL', () => {
  const text = productEnquiry(PRODUCT, { url: PAGE_URL, colour: 'Beige' });
  for (const secret of ['740', '2960', '₹']) {
    assert.ok(!text.includes(secret), `wholesale pricing (${secret}) must not be published in a share link`);
  }
});

test('a missing or nameless product falls back to the generic enquiry', () => {
  assert.equal(productEnquiry(null), WHATSAPP_ENQUIRY);
  assert.equal(productEnquiry(undefined), WHATSAPP_ENQUIRY);
  assert.equal(productEnquiry({ name: '   ' }), WHATSAPP_ENQUIRY);
});

test('a product with no URL produces no blank line where the link would be', () => {
  const text = productEnquiry(PRODUCT);
  assert.ok(!text.includes('\n\n\n'), 'a dropped URL must not leave a double gap');
  assert.ok(!/\n\s*\n$/.test(text), 'the message must not end on an empty line');
});

test('the message survives the round trip into a wa.me link', () => {
  const text = productEnquiry(PRODUCT, { url: PAGE_URL, colour: 'Beige' });
  const href = waHref(BUSINESS.whatsapp, text);
  assert.ok(href.startsWith(`https://wa.me/91${BUSINESS.whatsapp}?text=`));
  // Newlines, ® and the pipe in the name all have to come back out intact:
  // an unencoded one would truncate the message at WhatsApp's end.
  assert.equal(new URL(href).searchParams.get('text'), text);
});
