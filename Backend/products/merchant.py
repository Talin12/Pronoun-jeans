"""
Publish products to Google Merchant Center.

Until now the client entered every product twice: once here, and once by hand
in the Merchant Center UI. The 22 listings that are live today were all typed
in that way ("Added in Merchant Center", source "one by one"), which is why
the catalogue and the listings drift apart the moment a price or a stock level
changes here. This module closes that: flip `Product.list_on_merchant` and the
product is pushed from the same row the storefront reads.

Two things worth knowing before changing anything here.

**This is the Merchant API, not the Content API.** The Content API for Shopping
was sunset on 18 August 2026 and has been returning progressive errors since
1 September. The account still shows a stale "Content API" data source holding
three products from that era; it is dead and this does not use it. The current
surface is merchantapi.googleapis.com, which keys a listing on
(contentLanguage, feedLabel, offerId) and upserts on insert.

**The landing page is the homepage, deliberately.** Every hand-built listing
points at https://www.pronounjeans.com/ rather than the product's own page,
and that is what makes the listings approvable: wholesale prices are gated
behind B2B verification (products.serializers), so a product page carries no
price, and a crawler that found one would see a feed price with nothing to
match it against. Pointing at the homepage means Google never crawls a
contradicting page. It is also against Merchant Center's landing-page rules,
which is a risk the client has accepted to keep the listings as they are.
MERCHANT_LANDING_URL exists so this can be switched to real product URLs
later without touching code.

Nothing happens unless MERCHANT_ACCOUNT_ID, MERCHANT_DATA_SOURCE_ID and
MERCHANT_SERVICE_ACCOUNT_JSON are all set, so local development, tests and
any environment that has not opted in stay entirely offline.
"""

import json
import logging
import threading
from decimal import Decimal

from django.conf import settings
from django.core.cache import cache
from django.db import transaction
from django.utils import timezone

logger = logging.getLogger(__name__)

API_ROOT = 'https://merchantapi.googleapis.com/products/v1'
SCOPE = 'https://www.googleapis.com/auth/content'
REQUEST_TIMEOUT_SECONDS = 30

# Access tokens are good for an hour; refreshing a little early costs one
# extra round trip a day and removes the race against expiry mid-push.
TOKEN_CACHE_KEY = 'merchant-api:access-token'
TOKEN_CACHE_SECONDS = 3000

# Merchant Center stores money in micros: 1,000,000 == one rupee.
MICROS = 1_000_000

# Offer IDs may not contain '/', '%' or '~' without base64url encoding the
# whole resource name. Restricting the alphabet sidesteps that entirely.
OFFER_ID_MAX = 50


# ── Configuration ────────────────────────────────────────────────────────────

def _setting(name, default=''):
    return getattr(settings, name, default)


def enabled():
    """True when this environment is configured to talk to Merchant Center."""
    return bool(
        _setting('MERCHANT_ACCOUNT_ID')
        and _setting('MERCHANT_DATA_SOURCE_ID')
        and _setting('MERCHANT_SERVICE_ACCOUNT_JSON')
    )


def _account_path():
    return f"accounts/{_setting('MERCHANT_ACCOUNT_ID')}"


def _data_source_path():
    return f"{_account_path()}/dataSources/{_setting('MERCHANT_DATA_SOURCE_ID')}"


def _feed_label():
    return _setting('MERCHANT_FEED_LABEL', 'IN')


def _language():
    return _setting('MERCHANT_CONTENT_LANGUAGE', 'en')


def _currency():
    return _setting('MERCHANT_CURRENCY', 'INR')


# ── Auth ─────────────────────────────────────────────────────────────────────

def _access_token():
    """
    A bearer token for the service account, cached between pushes.

    MERCHANT_SERVICE_ACCOUNT_JSON holds either the service-account key JSON
    itself or a path to it, because Render supplies secrets as environment
    strings while a developer is likelier to have the file on disk.
    """
    token = cache.get(TOKEN_CACHE_KEY)
    if token:
        return token

    raw = _setting('MERCHANT_SERVICE_ACCOUNT_JSON').strip()
    if not raw:
        raise RuntimeError('MERCHANT_SERVICE_ACCOUNT_JSON is not set.')

    if raw.startswith('{'):
        info = json.loads(raw)
    else:
        with open(raw, 'r', encoding='utf-8') as handle:
            info = json.load(handle)

    # Imported here rather than at module scope so an environment without
    # google-auth installed can still import products.models.
    from google.auth.transport.requests import Request
    from google.oauth2 import service_account

    credentials = service_account.Credentials.from_service_account_info(info, scopes=[SCOPE])
    credentials.refresh(Request())

    cache.set(TOKEN_CACHE_KEY, credentials.token, TOKEN_CACHE_SECONDS)
    return credentials.token


def _headers():
    return {
        'Authorization': f'Bearer {_access_token()}',
        'Content-Type': 'application/json',
    }


def _key_info():
    """The parsed service-account key, or None when it is unset or unreadable."""
    raw = _setting('MERCHANT_SERVICE_ACCOUNT_JSON').strip()
    if not raw:
        return None
    try:
        if raw.startswith('{'):
            return json.loads(raw)
        with open(raw, 'r', encoding='utf-8') as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return None


def service_account_identity():
    """
    (email, project) of the configured key, either part None when unknown.

    Google identifies the caller by this email and nothing else, so every
    access problem is fixed by granting *this* address something. It is not a
    secret -- the private key in the same file is, and is never read here --
    so it is safe to show in the admin panel, which is the whole point: the
    person who has to add it to Merchant Center can read it off the screen
    instead of opening a shell on the server.
    """
    info = _key_info() or {}
    return info.get('client_email'), info.get('project_id')


# ── Payload ──────────────────────────────────────────────────────────────────

def offer_id_for(product):
    """
    The offer ID this product occupies, assigning one on first use.

    Derived from the product code when there is one ("PJ100"), since that is
    what the client recognises in the Merchant Center UI, and from the slug
    otherwise. Persisted on the row immediately: Merchant Center keys the
    listing on this string, so recomputing it after a rename would strand the
    old listing and publish a duplicate alongside it.
    """
    if product.merchant_offer_id:
        return product.merchant_offer_id

    base = (product.code or product.slug or f'product-{product.pk}')
    cleaned = ''.join(c if c.isalnum() or c in '-_' else '-' for c in str(base)).strip('-')
    cleaned = (cleaned or f'product-{product.pk}')[:OFFER_ID_MAX]

    # A code and a slug can collide after cleaning; the pk never does.
    from products.models import Product
    if Product.objects.filter(merchant_offer_id=cleaned).exclude(pk=product.pk).exists():
        suffix = f'-{product.pk}'
        cleaned = cleaned[:OFFER_ID_MAX - len(suffix)] + suffix

    Product.objects.filter(pk=product.pk).update(merchant_offer_id=cleaned)
    product.merchant_offer_id = cleaned
    return cleaned


def _money(amount):
    if amount is None:
        return None
    return {
        'amountMicros': str(int(Decimal(str(amount)) * MICROS)),
        'currencyCode': _currency(),
    }


def _absolute(url):
    """Cloudinary already returns absolute URLs; a local MEDIA_URL does not."""
    if not url:
        return None
    if url.startswith('http://') or url.startswith('https://'):
        return url
    base = _setting('INDEXNOW_SITE_URL', 'https://www.pronounjeans.com').rstrip('/')
    return f"{base}{url if url.startswith('/') else '/' + url}"


def _image_url(field):
    try:
        return _absolute(field.url) if field else None
    except ValueError:
        # FieldFile.url raises when the field has no file associated.
        return None


def _representative_variation(product):
    """
    The variation whose price and attributes represent the product.

    The hand-built listings are one item per product carrying a single colour
    and size, not one item per variant, so this mirrors that. Prefers a
    variation that is actually priced and sellable, because an item published
    as out of stock earns nothing -- and `sellable` rather than the stock
    count, so a colourway switched off after selling out in the shop is not
    the one that represents the product.
    """
    variations = list(product.variations.all())
    if not variations:
        return None

    def rank(v):
        return (
            0 if v.sellable else 1,
            0 if (v.mrp_per_piece or v.mrp) else 1,
            v.pk,
        )

    return sorted(variations, key=rank)[0]


def _prices(variation):
    """
    (price, sale_price) for the listing.

    MRP is the advertised price and the wholesale rate is the sale price,
    which reproduces the ₹1,299-struck-through-to-₹645 shape of the listings
    already live. That pair is the sales pitch, not a markdown: the trade
    buyer pays the wholesale rate and can retail the piece at the MRP, so the
    gap between the two numbers is the margin on offer. Publishing the
    wholesale rate is therefore deliberate -- it is the point of the listing,
    not a leak, so do not "fix" it by hiding it or substituting a consumer
    price.

    MERCHANT_PRICE_BASIS picks whether those come from the per-piece columns
    or the set totals. Per-piece is the default and the correct one: an MRP
    is what a single piece retails at, which is what the live listings show. Either column falls back to the other
    when it is blank, so a product priced only one way still publishes.
    """
    if _setting('MERCHANT_PRICE_BASIS', 'per_piece') == 'set':
        price = variation.mrp or variation.mrp_per_piece
        sale = variation.b2b_price or variation.per_piece_price
    else:
        price = variation.mrp_per_piece or variation.mrp
        sale = variation.per_piece_price or variation.b2b_price

    # Google rejects a sale price that is not below the price. A product
    # whose wholesale rate exceeds its MRP is a data error here, not
    # something to publish as a non-discount.
    if price and sale and Decimal(str(sale)) >= Decimal(str(price)):
        sale = None

    return price, sale


def _attribute_value(product, *names):
    """First value of the first matching attribute row, e.g. Fabric."""
    wanted = {n.lower() for n in names}
    for row in product.grouped_attributes():
        if row['name'].lower() in wanted and row['values']:
            return row['values'][0]
    return None


def _gender(product):
    """
    Derived from the category, falling back to MERCHANT_DEFAULT_GENDER.

    The categories are cuts and fabrics -- Shorts, Travel Wear Pant, Cotton
    Trousers -- so in practice none of them names a gender and the fallback is
    what every listing gets. That fallback is MALE because the catalogue is
    menswear throughout; see settings.py. "women" is tested first because it
    contains "men".
    """
    name = ((product.category.name if product.category_id else '') or '').lower()
    if 'women' in name or 'ladies' in name:
        return 'FEMALE'
    if 'men' in name or 'boys' in name:
        return 'MALE'
    return _setting('MERCHANT_DEFAULT_GENDER', 'MALE')


def _description(product):
    """Same precedence the structured data uses: real copy beats the meta tag."""
    text = ' '.join(
        part for part in (product.description, product.fabric_details) if part
    ).split()
    joined = ' '.join(text)
    return joined or (product.meta_description or product.name)


# -- Readiness ----------------------------------------------------------------

# Half the catalogue carries this as an MRP. It is a placeholder someone typed
# to get past a required field, not a retail price, and publishing it would
# advertise a struck-through number that was never real.
PLACEHOLDER_MRP = Decimal('5000')

# Short enough that Google has nothing to index and a shopper learns nothing.
MIN_DESCRIPTION = 60


# Where in the editor each finding gets fixed. The editor is a four-step
# wizard and these fields sit at known places in it, so a finding can carry
# its own destination rather than leaving the admin to hunt for the field:
# `step` is the wizard step, `field` the data-fix target inside it, and
# `variation` the row whose panel has to be opened first when the field
# belongs to a variant rather than to the product.
STEP_LABELS = {
    'base': 'Base Details',
    'images': 'Images',
    'variants': 'Variants & Pricing',
}


def _fix(step, target, variation=None):
    label = STEP_LABELS[step]
    if variation is not None:
        label = f"{label} / {variation.sku or 'variant'}"
    return {
        'step': step,
        'field': target,
        'variation': variation.pk if variation is not None else None,
        'label': label,
    }


# How a gender reads in a sentence the admin has to act on.
GENDER_WORDS = {'MALE': "men's", 'FEMALE': "women's", 'UNISEX': 'unisex'}


def _check(level, field, label, detail='', fix=None):
    return {'level': level, 'field': field, 'label': label,
            'detail': detail, 'fix': fix}


def readiness(product):
    """
    What is still missing before this product makes a good Merchant listing.

    Two kinds of finding, and the difference matters to whoever is looking at
    the panel. A **blocker** means the push cannot even be built -- the same
    conditions build_payload() raises on -- so the toggle will fail outright.
    A **warning** means Google will accept the listing but it will be a poor
    or risky one: a placeholder price, no identifier, out of stock. Warnings
    are not pedantry here; a wrong struck-through price is a Merchant Center
    pricing-policy matter, not a cosmetic one.

    Everything is phrased as the thing still to do, because the person reading
    it is the person who has to go and do it -- and every finding carries the
    `fix` that says where that is done, so the panel can take them straight
    there instead of naming a field and leaving them to find it.
    """
    checks = []
    variations = list(product.variations.all())

    if not variations:
        checks.append(_check(
            'blocker', 'variations', 'Add a variation',
            'The price, colour and size all come from a variation. '
            'There are none on this product.',
            _fix('variants', 'add-variant'),
        ))

    variation = _representative_variation(product)
    price = sale = None
    if variation is not None:
        price, sale = _prices(variation)

        if not price:
            checks.append(_check(
                'blocker', 'mrp', 'Set an MRP',
                'Google needs a price. Fill in the MRP on at least one '
                'variation.',
                _fix('variants', 'mrp_per_piece', variation),
            ))
        elif Decimal(str(price)) == PLACEHOLDER_MRP:
            checks.append(_check(
                'warning', 'mrp', 'Replace the placeholder MRP',
                f'The MRP is exactly {_rupees(price)}, which is the filler '
                'value used across the catalogue rather than a real retail '
                'price. Publishing it advertises a saving that does not exist.',
                _fix('variants', 'mrp_per_piece', variation),
            ))

        raw_sale = _raw_wholesale(variation)
        if price and not raw_sale:
            checks.append(_check(
                'warning', 'b2b_price', 'Add the wholesale price',
                'Without it the listing shows a single price and none of the '
                'margin the buyer is being offered.',
                _fix('variants', 'per_piece_price', variation),
            ))
        elif price and raw_sale and Decimal(str(raw_sale)) >= Decimal(str(price)):
            checks.append(_check(
                'warning', 'b2b_price', 'Wholesale price is not below the MRP',
                f'Wholesale {_rupees(raw_sale)} is not under the MRP '
                f'{_rupees(price)}, so the listing publishes at the MRP with '
                'no saving shown. One of the two numbers is wrong.',
                _fix('variants', 'per_piece_price', variation),
            ))

        if (_basis() != 'set' and not variation.mrp_per_piece
                and not variation.per_piece_price):
            checks.append(_check(
                'warning', 'per_piece_price', 'Fill in the per-piece prices',
                'Both per-piece columns are blank, so the set total is '
                'published instead. Other products publish a per-piece price, '
                'so this one will look far more expensive beside them.',
                _fix('variants', 'per_piece_price', variation),
            ))

        if not variation.sku:
            checks.append(_check(
                'warning', 'sku', 'Add a SKU',
                'The SKU is sent as the manufacturer part number. Without one '
                'Google is told the product has no identifier, which limits '
                'where it can appear.',
                _fix('variants', 'sku', variation),
            ))
        if not variation.color:
            checks.append(_check(
                'warning', 'color', 'Set the colour',
                'Colour is a required attribute for apparel in Google '
                'Shopping.',
                _fix('variants', 'color_palette', variation),
            ))
        if not variation.size:
            checks.append(_check(
                'warning', 'size', 'Set the size',
                'Size is a required attribute for apparel in Google Shopping.',
                _fix('variants', 'size_set', variation),
            ))

    if variations and not any(v.sellable for v in variations):
        # Two ways to end up here, and they are fixed by different actions, so
        # the panel should not tell someone to add stock to a row they
        # deliberately switched off.
        if not any(v.is_available for v in variations):
            checks.append(_check(
                'warning', 'stock_quantity', 'Switch a variant back on',
                'Every variant is switched off, so this publishes as out of '
                'stock and will not be shown to shoppers. Switch one back on '
                'when that colour or size is available again.',
                _fix('variants', 'is_available', variation),
            ))
        else:
            # Point at a row that is switched on and empty. The representative
            # variation may well be one that was deliberately switched off,
            # and typing a quantity into that one changes nothing.
            target = next((v for v in variations if v.is_available), variation)
            checks.append(_check(
                'warning', 'stock_quantity', 'Add stock',
                'Every variant is switched off or at zero, so this publishes '
                'as out of stock and will not be shown to shoppers. This '
                'opens the first row still on sale; set the quantity on '
                'whichever colours you actually hold.',
                _fix('variants', 'stock_quantity', target),
            ))

    images = [_image_url(product.image)]
    images += [_image_url(g.image) for g in product.gallery_images.all()]
    if not [u for u in images if u]:
        checks.append(_check(
            'blocker', 'image', 'Add an image',
            'Google requires at least one image and will not accept the '
            'product without it.',
            _fix('images', 'cover-image'),
        ))

    description = _description(product)
    if len(description) < MIN_DESCRIPTION:
        checks.append(_check(
            'warning', 'description', 'Write a longer description',
            f'{len(description)} characters is too thin for Google to index. '
            'Describe the fabric, fit and what is in the set.',
            _fix('base', 'description'),
        ))

    published = _gender(product)
    named = _name_gender(product)
    if named and named != published:
        checks.append(_check(
            'warning', 'category', 'Check the category',
            f'The name reads as {GENDER_WORDS[named]} wear but this publishes '
            f'as {GENDER_WORDS[published]}. Google is being told the wrong '
            'audience, so it will be shown against the wrong filters. Gender '
            'comes from the category name, so a category that says '
            f'{GENDER_WORDS[named]} is what fixes it.',
            _fix('base', 'category'),
        ))

    blockers = [c for c in checks if c['level'] == 'blocker']
    return {
        'ready': not blockers,
        'checks': checks,
        'blockers': len(blockers),
        'warnings': len(checks) - len(blockers),
    }


def _basis():
    return _setting('MERCHANT_PRICE_BASIS', 'per_piece')


def _raw_wholesale(variation):
    """The wholesale figure before _prices() drops it for being too high."""
    if _basis() == 'set':
        return variation.b2b_price or variation.per_piece_price
    return variation.per_piece_price or variation.b2b_price


def _rupees(amount):
    return f'Rs {Decimal(str(amount)):,.0f}'


# Gender according to the product's own name, or None when it does not say.
# "women" is tested first because every women's spelling contains "men".
NAME_GENDER = (
    ('FEMALE', ("women's", 'womens ', 'ladies', "girl's", 'girls ')),
    ('MALE', ("men's", 'mens ', 'men ', 'boys')),
)


def _name_gender(product):
    name = (product.name or '').lower()
    for gender, words in NAME_GENDER:
        if any(word in name for word in words):
            return gender
    return None


def build_payload(product):
    """The ProductInput body for this product, or None if it cannot be listed."""
    variation = _representative_variation(product)
    if variation is None:
        raise ValueError('Product has no variations, so it has no price to publish.')

    price, sale_price = _prices(variation)
    if not price:
        raise ValueError(
            'Product has no MRP. Set an MRP on at least one variation before '
            'listing it on Google Merchant.'
        )

    in_stock = any(v.sellable for v in product.variations.all())

    images = [_image_url(product.image)]
    images += [_image_url(g.image) for g in product.gallery_images.all()]
    images = [u for u in images if u]
    if not images:
        raise ValueError('Product has no images. Google requires at least one.')

    attributes = {
        'title': product.name[:150],
        'description': _description(product)[:5000],
        'link': _setting('MERCHANT_LANDING_URL', 'https://www.pronounjeans.com/'),
        'imageLink': images[0],
        'availability': 'IN_STOCK' if in_stock else 'OUT_OF_STOCK',
        'condition': 'NEW',
        'price': _money(price),
        'brand': _setting('MERCHANT_BRAND', 'PRO-NOUN'),
        'gender': _gender(product),
        'ageGroup': _setting('MERCHANT_DEFAULT_AGE_GROUP', 'ADULT'),
    }

    # Google allows at most 10 additional images.
    if len(images) > 1:
        attributes['additionalImageLinks'] = images[1:11]

    if sale_price:
        attributes['salePrice'] = _money(sale_price)

    if variation.color:
        attributes['color'] = variation.color
    if variation.size:
        attributes['size'] = variation.size

    material = _attribute_value(product, 'Fabric', 'Material')
    if material:
        attributes['material'] = material
    pattern = _attribute_value(product, 'Pattern')
    if pattern:
        attributes['pattern'] = pattern

    # The SKU is a real manufacturer part number and, paired with the brand,
    # satisfies Google's identifier requirement without inventing a GTIN.
    if variation.sku:
        attributes['mpn'] = variation.sku
    else:
        attributes['identifierExists'] = False

    return {
        'offerId': offer_id_for(product),
        'contentLanguage': _language(),
        'feedLabel': _feed_label(),
        'productAttributes': attributes,
    }


# ── Transport ────────────────────────────────────────────────────────────────

def _resource_name(offer_id):
    return f'{_account_path()}/productInputs/{_language()}~{_feed_label()}~{offer_id}'


def _error_text(response):
    """A message an admin can act on, not a wall of JSON."""
    try:
        payload = response.json()
        message = payload.get('error', {}).get('message')
        if message:
            return f'HTTP {response.status_code}: {message}'
    except Exception:
        pass
    return f'HTTP {response.status_code}: {response.text[:500]}'


# Google answers an access problem with the account number and nothing else,
# which tells whoever is looking at the panel neither who was refused nor what
# to grant. These turn the three that are actually reachable from the admin
# panel into the action that clears them. Matching is on the stable part of
# each message, not the whole string.
def _explain(error):
    """The same error with the remedy appended, when we recognise it."""
    if not error:
        return error

    email, project = service_account_identity()
    who = email or 'the service account in MERCHANT_SERVICE_ACCOUNT_JSON'
    account = _setting('MERCHANT_ACCOUNT_ID')
    parent = _setting('MERCHANT_PARENT_ACCOUNT_ID')

    lowered = error.lower()

    if 'does not have access to the account' in lowered:
        remedy = (
            f'{who} is not a user on Merchant Center account {account}. '
            f'Add it there: Merchant Center (account {account}) > Settings > '
            f'People and access > Add person > paste that address > Admin. '
            'It is a service account, so no invitation email is sent and '
            'there is nothing to accept -- access is live immediately.'
        )
        named_parent = f'the parent account {parent}' if parent else 'the parent account'
        remedy += (
            f' Access on {named_parent} does not reach this sub-account on '
            'its own, so being a user there already is not enough.'
        )
        return f'{error}\n\n{remedy}'

    if 'gcp_' in lowered or 'developer registration' in lowered:
        return (
            f'{error}\n\n'
            f'The Google Cloud project behind {who}'
            + (f' (project {project})' if project else '')
            + ' is not registered for the Merchant API. That registration is '
            'done once, against the PARENT account'
            + (f' {parent}' if parent else '')
            + ', with a verified human user holding the API_DEVELOPER right. '
            'It cannot be fixed by changing anything on this server.'
        )

    if 'data source' in lowered or 'datasource' in lowered:
        return (
            f'{error}\n\n'
            f'MERCHANT_DATA_SOURCE_ID is {_setting("MERCHANT_DATA_SOURCE_ID") or "unset"}. '
            'It has to be the numeric id of an API-type data source on account '
            f'{account} (Products > Data sources > Add product source > API). '
            'The hand-built "Merchant Center" source and the old "Content API" '
            'one cannot be written to.'
        )

    return error


def push(product):
    """
    Upsert this product in Merchant Center. Returns '' on success, else why not.

    Insert is an upsert: an existing input with the same language, feed label
    and offer ID is replaced, so this is safe to call repeatedly.
    """
    import requests

    payload = build_payload(product)
    response = requests.post(
        f'{API_ROOT}/{_account_path()}/productInputs:insert',
        params={'dataSource': _data_source_path()},
        headers=_headers(),
        json=payload,
        timeout=REQUEST_TIMEOUT_SECONDS,
    )
    if response.status_code >= 400:
        return _error_text(response)
    return ''


def remove(product):
    """
    Delete this product's listing. Returns '' on success, else why not.

    A listing that was never pushed has no offer ID and nothing to delete,
    and a 404 means Google agrees it is gone — neither is a failure.
    """
    import requests

    if not product.merchant_offer_id:
        return ''

    response = requests.delete(
        f'{API_ROOT}/{_resource_name(product.merchant_offer_id)}',
        params={'dataSource': _data_source_path()},
        headers=_headers(),
        timeout=REQUEST_TIMEOUT_SECONDS,
    )
    if response.status_code == 404:
        return ''
    if response.status_code >= 400:
        return _error_text(response)
    return ''


# ── Diagnosis ────────────────────────────────────────────────────────────────

# A failed push says only that Google refused it. These four questions
# separate the possible reasons, cheapest first, and each one is asked only
# when the one before it passed -- there is nothing to learn from a data
# source lookup once the account itself is unreachable.

def _probe(ok, title, detail=''):
    return {'ok': ok, 'title': title, 'detail': detail}


def diagnose():
    """
    Why Merchant Center is refusing us, as a list of checks with verdicts.

    Read-only: it fetches a token and does GETs, and publishes nothing. Safe
    to run against production, which is the only place the credentials exist.
    """
    import requests

    email, project = service_account_identity()
    account = _setting('MERCHANT_ACCOUNT_ID')
    parent = _setting('MERCHANT_PARENT_ACCOUNT_ID')
    source = _setting('MERCHANT_DATA_SOURCE_ID')
    results = []

    missing = [
        name for name in
        ('MERCHANT_ACCOUNT_ID', 'MERCHANT_DATA_SOURCE_ID', 'MERCHANT_SERVICE_ACCOUNT_JSON')
        if not _setting(name)
    ]
    if missing:
        results.append(_probe(
            False, 'Configuration',
            'Not set on this server: ' + ', '.join(missing) +
            '. Nothing is sent to Google until all three are set.',
        ))
        return results
    results.append(_probe(True, 'Configuration', f'account {account}, data source {source}'))

    if not email:
        results.append(_probe(
            False, 'Service-account key',
            'MERCHANT_SERVICE_ACCOUNT_JSON is set but is not readable JSON with '
            'a client_email, so there is no identity to authenticate as.',
        ))
        return results
    results.append(_probe(True, 'Service-account key', f'{email} (project {project})'))

    try:
        headers = _headers()
    except Exception as exc:
        results.append(_probe(
            False, 'Access token',
            f'{type(exc).__name__}: {exc}. The key itself was rejected, so it is '
            'disabled, deleted, or from a project that no longer exists.',
        ))
        return results
    results.append(_probe(True, 'Access token', 'the key authenticates'))

    def _get(url):
        try:
            return requests.get(url, headers=headers, timeout=REQUEST_TIMEOUT_SECONDS), None
        except Exception as exc:
            return None, f'{type(exc).__name__}: {exc}'

    accounts_root = 'https://merchantapi.googleapis.com/accounts/v1'

    response, failure = _get(f'{accounts_root}/accounts/{account}')
    if failure:
        results.append(_probe(False, f'Access to account {account}', failure))
        return results
    if response.status_code < 400:
        results.append(_probe(
            True, f'Access to account {account}',
            f'{email} can read it, so the push failure is not account access.',
        ))
    else:
        results.append(_probe(
            False, f'Access to account {account}', _explain(_error_text(response)),
        ))
        if parent:
            upstream, _ = _get(f'{accounts_root}/accounts/{parent}')
            if upstream is not None:
                reachable = upstream.status_code < 400
                results.append(_probe(
                    reachable, f'Access to parent account {parent}',
                    'reachable, so the key and its Cloud project registration are '
                    'fine and only the sub-account grant is missing'
                    if reachable else _error_text(upstream),
                ))
        return results

    response, failure = _get(f'{accounts_root}/accounts/{account}/dataSources/{source}')
    if failure:
        results.append(_probe(False, f'Data source {source}', failure))
        return results
    if response.status_code >= 400:
        results.append(_probe(False, f'Data source {source}', _explain(_error_text(response))))
        return results

    body = response.json()
    # 'input' is API, FILE, UI or AUTOFEED; only API can be written to.
    kind = body.get('input')
    name = body.get('displayName', source)
    if kind and kind != 'API':
        results.append(_probe(
            False, f'Data source {source}',
            f'"{name}" accepts input of type {kind}, not API. The Merchant API '
            'can only write to an API data source; create one under Products > '
            'Data sources > Add product source > API and use its id.',
        ))
    else:
        results.append(_probe(True, f'Data source {source}', f'"{name}", writable by the API'))

    return results


# ── Sync ─────────────────────────────────────────────────────────────────────

def _record(product, error):
    """
    Write the outcome back without re-entering the save path.

    queryset.update() rather than instance.save(), so recording a sync result
    cannot fire the post_save that asked for the sync in the first place.
    """
    from products.models import Product

    Product.objects.filter(pk=product.pk).update(
        merchant_sync_error=error,
        merchant_synced_at=None if error else timezone.now(),
    )
    product.merchant_sync_error = error
    product.merchant_synced_at = None if error else timezone.now()


def sync(product):
    """
    Bring Merchant Center in line with this product. Returns '' or the error.

    Publishes when the toggle is on and the product is active; withdraws it
    otherwise. An inactive product staying listed would send shoppers to a
    garment that is no longer sold.
    """
    if not enabled():
        return ''

    try:
        should_list = product.list_on_merchant and product.is_active
        error = push(product) if should_list else remove(product)
    except ValueError as exc:
        # A product that cannot be described well enough to list — no price,
        # no images. The admin can fix this; it is not a transport failure.
        error = str(exc)
    except Exception as exc:
        logger.exception('Merchant Center sync failed for product %s', product.pk)
        error = f'{type(exc).__name__}: {exc}'

    error = _explain(error)
    _record(product, error)
    return error


def sync_async(product, reason=''):
    """
    Sync after the current transaction commits, off the request thread.

    The admin saving a product should not wait on Google, and a rolled-back
    save must not publish anything. Failures land in merchant_sync_error,
    which the product editor shows.
    """
    if not enabled():
        return

    logger.info('Merchant Center sync queued for product %s (%s)', product.pk, reason)
    transaction.on_commit(
        lambda: threading.Thread(target=sync, args=(product,), daemon=True).start()
    )
