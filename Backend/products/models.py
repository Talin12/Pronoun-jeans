from decimal import Decimal, ROUND_HALF_UP
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone
from django.utils.text import slugify

from core.utils.images import CompressedImageField

# Field lengths that mirror what search engines actually render, so the admin
# panel's character counters and the database agree on the limit.
META_TITLE_MAX = 70
META_DESCRIPTION_MAX = 160
ALT_TEXT_MAX = 255


def default_alt_text(product):
    """
    The alt text an image gets when nobody typed one.

    "<Product name> — <Category>" is not inspired, but it is accurate, and it
    beats the alternative: a gallery of images with alt="" that screen readers
    skip silently and search engines cannot read at all.
    """
    category = product.category.name if product.category_id else None
    text = f'{product.name} — {category}' if category else product.name
    return text[:ALT_TEXT_MAX]


class Category(models.Model):
    name   = models.CharField(max_length=255)
    slug   = models.SlugField(unique=True, max_length=255)
    image  = CompressedImageField(upload_to='categories/', null=True, blank=True)
    parent = models.ForeignKey(
        'self', on_delete=models.CASCADE, null=True, blank=True,
        related_name='subcategories',
        help_text='Leave blank for a main category. Set this to nest it as a sub-category.',
    )
    description = models.TextField(
        blank=True,
        help_text='Used as the meta description on the category page. '
                  'Left blank, one is generated from the category name.',
    )
    # The long-form copy and FAQs shown under the product grid on
    # /catalog/:slug (and in the server-rendered HTML crawlers read). Blank
    # means "use the default copy for this slug" in
    # Frontend/src/content/seoContent.js — never an empty section.
    content = models.TextField(
        blank=True,
        help_text='Category page copy, 150–300 words. Separate paragraphs with a blank line. '
                  'Blank uses the default copy.',
    )
    faqs = models.JSONField(
        default=list, blank=True,
        help_text='List of {"q": "...", "a": "..."}. Empty uses the default FAQs.',
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name_plural = "Categories"

    def __str__(self):
        return f"{self.parent.name} → {self.name}" if self.parent_id else self.name

    def clean(self):
        if self.parent_id:
            if self.pk and self.parent_id == self.pk:
                raise ValidationError({'parent': 'A category cannot be its own parent.'})
            if self.parent.parent_id:
                raise ValidationError({'parent': 'Only one level of sub-categories is supported.'})

    # ── Deletion safety ───────────────────────────────────────────────────
    #
    # Nothing in the schema stops a category from being deleted out from under
    # its products: Product.category is SET_NULL and Product.subcategories is a
    # plain M2M, so a delete silently unfiles everything instead of failing.
    # These let the API refuse it and say how many products are in the way.

    def branch_ids(self):
        """
        This category plus its sub-categories.

        The children belong in the count because `parent` cascades — deleting
        "Men" takes "Men → Boxers" with it, and every product filed under
        Boxers loses that filing without the delete ever mentioning it.
        """
        if self.parent_id:
            return [self.pk]                     # a sub-category has no children
        return [self.pk, *self.subcategories.values_list('pk', flat=True)]

    def is_empty(self):
        """
        True when deleting this category would take nothing with it.

        Empty means no sub-categories AND no products, and both halves matter
        for the same reason: `parent` cascades, so deleting a main category
        takes its sub-categories with it, and anything filed under one of those
        is unfiled without the delete ever mentioning it. Requiring the branch
        to be dismantled from the bottom up means every step is one an admin
        can actually see.
        """
        return not self.subcategories.exists() and not self.linked_products().exists()

    def linked_products(self):
        """
        Products this category cannot be deleted out from under — filed here as
        their main category or listed among their sub-categories, anywhere in
        this branch. Distinct, since a product can be both.
        """
        from django.db.models import Q
        ids = self.branch_ids()
        return Product.objects.filter(
            Q(category_id__in=ids) | Q(subcategories__id__in=ids)
        ).distinct()


class Offer(models.Model):
    """
    A promotion, and the products it covers.

    The point of this model is that nobody should have to tag products one by
    one. An offer is defined two ways at once:

      * `categories` - everything filed under them, sub-categories included.
        "20% off all jeans" is one pick, and a product added to Jeans next week
        joins the offer by itself.
      * `products` - named additions for the odd styles that do not share a
        category.

    The two are a union, resolved on read (`product_queryset`), so an offer is
    never a list that has to be kept in step with the catalogue.

    What it does NOT do is change a price. Discounts on this site are applied
    at checkout by a Coupon, and a second, parallel discount living on the
    catalogue could disagree with what the cart actually charges. So an offer
    carries the coupon that honours it and quotes that coupon's own terms;
    the page tells the buyer the code, and the cart does the arithmetic.
    """

    title       = models.CharField(
        max_length=120, help_text='Shown as the offer\'s heading, e.g. "Winter Clearance".')
    slug        = models.SlugField(
        max_length=140, unique=True,
        help_text='The web address: /offers/<slug>. Generated from the title if left blank.')
    headline    = models.CharField(
        max_length=160, blank=True,
        help_text='One line under the title, e.g. "Flat 20% off every jeans set".')
    description = models.TextField(
        blank=True, help_text='The terms, in full. Shown on the offer page under the heading.')

    image = CompressedImageField(
        upload_to='offers/', null=True, blank=True,
        help_text='Banner for the offer card and the top of the offer page.')

    # The label on the badge over each product card. Blank derives one from the
    # coupon, so the usual case needs nothing typed.
    badge_text = models.CharField(
        max_length=24, blank=True,
        help_text='Short badge on each product card, e.g. "20% OFF". Blank uses '
                  'the coupon\'s own discount.')

    # What the buyer actually gets. Nullable: an offer can be a curated edit
    # ("New season picks") with no discount at all.
    coupon = models.ForeignKey(
        'orders.Coupon', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='offers',
        help_text='The code buyers enter at checkout. Its discount and dates '
                  'are quoted on the offer page, so they cannot drift apart.')

    # Membership
    categories = models.ManyToManyField(
        Category, blank=True, related_name='offers',
        help_text='Every product in these categories is in the offer, '
                  'sub-categories included - and so is anything added to them later.')
    products = models.ManyToManyField(
        'Product', blank=True, related_name='offers',
        help_text='Individual products to include on top of the categories above.')

    starts_at = models.DateTimeField(
        null=True, blank=True, help_text='Blank means it is on as soon as it is switched on.')
    ends_at   = models.DateTimeField(
        null=True, blank=True, help_text='Blank means it runs until switched off.')

    is_active  = models.BooleanField(
        default=False,
        help_text='Off by default, so an offer can be built up before anyone sees it.')
    order      = models.PositiveSmallIntegerField(
        default=0, help_text='Display order on the offers page. Lowest first.')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['order', '-created_at']

    def __str__(self):
        return self.title

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = self._unique_slug()
        super().save(*args, **kwargs)

    def _unique_slug(self):
        """
        A slug the admin never has to think about - and never a clash, which
        would otherwise surface as a save error on a screen that has no field
        to point at.
        """
        base = slugify(self.title)[:120] or 'offer'
        slug, n = base, 2
        while Offer.objects.filter(slug=slug).exclude(pk=self.pk).exists():
            suffix = f'-{n}'
            slug = f'{base[:140 - len(suffix)]}{suffix}'
            n += 1
        return slug

    def clean(self):
        if self.starts_at and self.ends_at and self.ends_at <= self.starts_at:
            raise ValidationError({'ends_at': 'The end has to come after the start.'})

    # -- When it runs ------------------------------------------------------

    @property
    def has_started(self):
        return self.starts_at is None or self.starts_at <= timezone.now()

    @property
    def has_ended(self):
        return self.ends_at is not None and self.ends_at <= timezone.now()

    @property
    def is_live(self):
        """
        On the storefront right now.

        Switched on and inside its window. Everything public reads this one
        property, so an offer cannot be listed on /offers while its own page
        or its hero slide considers it finished.
        """
        return self.is_active and self.has_started and not self.has_ended

    @property
    def status(self):
        """For the panel: why an offer is or is not live, in one word."""
        if not self.is_active:
            return 'draft'
        if not self.has_started:
            return 'scheduled'
        if self.has_ended:
            return 'ended'
        return 'live'

    # -- What is in it -----------------------------------------------------

    def product_queryset(self):
        """
        The products this offer covers: everything in the chosen categories,
        plus the individually chosen ones.

        Resolved on every read rather than stored, so the offer follows the
        catalogue. Only active products with a picture, matching what the
        storefront is willing to show anywhere else.
        """
        from django.db.models import Q

        category_ids = list(self.categories.values_list('id', flat=True))
        # A main category stands for its sub-categories too: picking "Jeans"
        # must not quietly leave out "Jeans -> Boxers", which is where half
        # the products in that branch actually sit.
        if category_ids:
            child_ids = list(Category.objects
                             .filter(parent_id__in=category_ids)
                             .values_list('id', flat=True))
            category_ids.extend(child_ids)

        condition = Q(offers=self)                      # named individually
        if category_ids:
            condition |= Q(category_id__in=category_ids) | Q(subcategories__id__in=category_ids)

        return (Product.objects
                .filter(condition, is_active=True)
                .exclude(image__isnull=True).exclude(image__exact='')
                .distinct())

    @property
    def product_count(self):
        return self.product_queryset().count()

    # -- What it says ------------------------------------------------------

    @property
    def discount_label(self):
        """
        The badge, e.g. "20% OFF" - the admin's wording, or the coupon's own
        discount when they did not write one. None when the offer is a
        curated edit with no discount behind it.
        """
        if self.badge_text.strip():
            return self.badge_text.strip()
        if not self.coupon_id:
            return None
        coupon = self.coupon
        if coupon.discount_type == coupon.DiscountType.PERCENTAGE:
            value = coupon.discount_value.normalize()
            return f'{value:f}% OFF'
        return f'\u20b9{coupon.discount_value:,.0f} OFF'

    @property
    def coupon_code(self):
        """Only quoted while the coupon itself would be accepted."""
        if self.coupon_id and self.coupon.is_valid():
            return self.coupon.code
        return None

    def get_absolute_url(self):
        return f'/offers/{self.slug}'


def validate_hero_link_url(value):
    """
    A hand-typed slide link: a path on this site, or a full http(s) address.

    Narrow on purpose. The value is rendered straight into an href on the home
    page, so "javascript:", "data:" and friends are refused here rather than
    relied upon to be harmless further down. Protocol-relative "//host/path" is
    refused too: it reads like a path and silently leaves the site.
    """
    value = (value or '').strip()
    if not value:
        return
    if value.startswith('//'):
        raise ValidationError('Write an off-site link in full, starting with https://')
    if value.startswith('/'):
        return
    if value.lower().startswith(('http://', 'https://')):
        return
    raise ValidationError(
        'Enter a path on this site such as /catalog, or a full address '
        'starting with https://'
    )


class HeroSlide(models.Model):
    """
    One picture in the home-page carousel - and, optionally, where a click on
    it goes.

    The destination is picked, not typed, wherever the thing being linked to
    already exists as a row: an offer slide for the jeans range points at the
    *category*, and the URL is derived from its slug. A banner therefore cannot
    outlive a rename, and the one case a dropdown cannot cover - a landing page
    elsewhere - is the one case that takes a typed URL.

    An incomplete link is a legal row, not an error, for the same reason a
    slide with no image yet is: the panel creates the slide before it has
    anything to attach, and a half-filled link simply makes the slide
    unclickable (and is flagged in the panel) rather than blocking the save or
    shipping a dead href.
    """

    class LinkType(models.TextChoices):
        NONE     = 'NONE',     'Not clickable'
        OFFER    = 'OFFER',    'An offer'
        CATALOG  = 'CATALOG',  'The whole catalogue'
        CATEGORY = 'CATEGORY', 'A category'
        PRODUCT  = 'PRODUCT',  'A single product'
        URL      = 'URL',      'A link I type'

    # The label on the call-to-action chip when the admin has not written one.
    DEFAULT_CTA = {
        LinkType.OFFER:    'Shop the offer',
        LinkType.CATALOG:  'Browse the catalogue',
        LinkType.CATEGORY: 'Shop the range',
        LinkType.PRODUCT:  'View this product',
        LinkType.URL:      'Find out more',
    }

    image     = CompressedImageField(upload_to='hero_slides/')
    caption   = models.CharField(max_length=255, blank=True)
    order     = models.PositiveSmallIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    # -- Where a click goes ------------------------------------------------
    link_type = models.CharField(
        max_length=10, choices=LinkType.choices, default=LinkType.NONE,
        help_text='What a click on this slide opens. Leave as "Not clickable" '
                  'for a picture that is only a picture.',
    )
    link_offer = models.ForeignKey(
        'Offer', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='hero_slides',
        help_text='Used when the link type is "An offer".',
    )
    link_category = models.ForeignKey(
        'Category', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='hero_slides',
        help_text='Used when the link type is "A category".',
    )
    link_product = models.ForeignKey(
        'Product', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='hero_slides',
        help_text='Used when the link type is "A single product".',
    )
    link_url = models.CharField(
        max_length=500, blank=True, validators=[validate_hero_link_url],
        help_text='Used when the link type is "A link I type" - a path on this '
                  'site such as /catalog, or a full https:// address.',
    )
    cta_label = models.CharField(
        max_length=40, blank=True,
        help_text='Wording on the button over the slide. Blank uses a sensible '
                  'default for the link type.',
    )

    class Meta:
        ordering            = ['order', 'id']
        verbose_name        = 'Hero Slide'
        verbose_name_plural = 'Hero Slides'

    def __str__(self):
        return self.caption or f"Slide #{self.pk}"

    def save(self, *args, **kwargs):
        """
        Keep only the link field the chosen type actually uses.

        Switching a slide from a category to a typed URL otherwise leaves the
        old category attached, invisible in the panel and ready to resurface
        the moment someone switches the type back - a link nobody chose.
        """
        if self.link_type != self.LinkType.OFFER:
            self.link_offer = None
        if self.link_type != self.LinkType.CATEGORY:
            self.link_category = None
        if self.link_type != self.LinkType.PRODUCT:
            self.link_product = None
        if self.link_type != self.LinkType.URL:
            self.link_url = ''
        if self.link_type == self.LinkType.NONE:
            self.cta_label = ''
        super().save(*args, **kwargs)

    # -- Resolution --------------------------------------------------------
    #
    # One property, read by the storefront endpoint and by both admins, so a
    # slide can never be described in the panel as going somewhere other than
    # where it goes.

    @property
    def link_target(self):
        """
        Where a click goes, or None when this slide is not clickable.

        None covers every way a link can be incomplete or stale - no type
        chosen, a category deleted out from under it (the FK is SET_NULL), a
        product since switched off, a URL left blank. The storefront renders a
        plain picture in all of them; nothing ships an href to a 404.
        """
        kind = self.link_type
        if kind == self.LinkType.OFFER:
            offer = self.link_offer if self.link_offer_id else None
            # A slide outlives the sale it was made for. Pointing the home
            # page at an offer that has ended, or is still a draft, would open
            # a page saying the offer is over — so the slide simply stops
            # being clickable when the offer stops being live.
            return offer.get_absolute_url() if offer and offer.is_live else None
        if kind == self.LinkType.CATALOG:
            return '/catalog'
        if kind == self.LinkType.CATEGORY:
            return f'/catalog/{self.link_category.slug}' if self.link_category_id else None
        if kind == self.LinkType.PRODUCT:
            product = self.link_product if self.link_product_id else None
            # An inactive product's page is not shown to buyers, so pointing
            # the home page at it would be advertising a dead end.
            return f'/product/{product.slug}' if product and product.is_active else None
        if kind == self.LinkType.URL:
            return self.link_url.strip() or None
        return None

    @property
    def link_is_external(self):
        """True when the target leaves the site, so the href gets target=_blank."""
        target = self.link_target
        return bool(target) and target.lower().startswith(('http://', 'https://'))

    @property
    def link_label(self):
        """The CTA wording, or None when there is nothing to click."""
        if not self.link_target:
            return None
        return self.cta_label.strip() or self.DEFAULT_CTA.get(self.link_type, 'Find out more')

    @property
    def link_incomplete(self):
        """
        A type was chosen but the slide still has nowhere to go.

        The panel shows this as a warning on the row - the same way it flags a
        slide with no picture - rather than the save being refused.
        """
        return self.link_type != self.LinkType.NONE and self.link_target is None


class Attribute(models.Model):
    """
    A spec line that most products fill in — Fit, Fabric, Length, Wash, Style.

    These used to be typed into the description as prose ("Fabric: Oxford
    Lycra"), which meant retyping them on every product and no two spellings
    agreeing. As rows they are picked from a list instead, so the same fabric is
    the same string everywhere — and, unlike prose, they can later be filtered
    on and published as structured data.

    The set is admin-managed rather than hardcoded: a new attribute is a row
    here, not a deploy.
    """

    name         = models.CharField(max_length=50, unique=True,
                                    help_text='e.g. "Fit", "Fabric", "Length"')
    slug         = models.SlugField(max_length=60, unique=True)

    # Fit is one value; Length is often several (a style cut in 38, 39 and 40).
    # Enforced at the write boundary, where a helpful message can be attached —
    # see adminapi.serializers.ProductDetailSerializer.
    multi_select = models.BooleanField(
        default=False,
        help_text='Allow more than one option on a product (e.g. Length).',
    )

    is_active    = models.BooleanField(
        default=True,
        help_text='Inactive attributes are hidden from the product editor. '
                  'Deactivate rather than delete — deleting takes the values '
                  'off every product that used them.',
    )
    order        = models.PositiveSmallIntegerField(
        default=0, help_text='Display order, in the editor and on the product page.')

    class Meta:
        ordering = ['order', 'name']

    def __str__(self):
        return self.name


class AttributeOption(models.Model):
    """One pickable value: "Slim Fit", "Cotton Lycra", "40"."""

    attribute = models.ForeignKey(Attribute, on_delete=models.CASCADE, related_name='options')
    value     = models.CharField(max_length=100)
    order     = models.PositiveSmallIntegerField(default=0)

    class Meta:
        unique_together = ('attribute', 'value')
        ordering        = ['order', 'value']

    def __str__(self):
        return f'{self.attribute.name}: {self.value}'


class Product(models.Model):
    category       = models.ForeignKey(Category, on_delete=models.SET_NULL, null=True, related_name="products")
    subcategories  = models.ManyToManyField(
        Category, blank=True, related_name='products_in_subcategory',
        limit_choices_to={'parent__isnull': False},
        help_text='Sub-categories (within the selected category) this product should also appear under.',
    )
    name           = models.CharField(max_length=255)
    # Short human-assigned code (e.g. "PJ100"). Used as the SKU prefix when
    # building variants, which is otherwise derived from the slug and comes out
    # long and unreadable. Optional, but unique when set — NULL rather than ''
    # for the blanks, so any number of products can be left without one.
    code           = models.CharField(
        max_length=32, unique=True, null=True, blank=True,
        help_text='Short code used as the SKU prefix, e.g. "PJ100". '
                  'Letters, digits and hyphens.',
    )
    slug           = models.SlugField(unique=True, max_length=255)
    description    = models.TextField(blank=True)
    fabric_details = models.TextField(blank=True, null=True)
    is_active      = models.BooleanField(default=True)

    # The spec lines shown above the description on the product page. Options
    # rather than free text so "Cotton Lycra" is one value everywhere instead of
    # a spelling per product — see Attribute.
    attribute_options = models.ManyToManyField(
        AttributeOption, blank=True, related_name='products',
        help_text='Fit, fabric, length and so on. Picked, not typed.',
    )
    # 1, not 10: most products are sold by the set, so a "minimum" of ten sets
    # was a floor nobody had chosen — it came from the field's original default
    # rather than from any product's actual terms. A product that really does
    # have a minimum sets it explicitly.
    moq            = models.PositiveIntegerField(default=1)
    image          = CompressedImageField(upload_to='products/', blank=True, null=True)
    created_at     = models.DateTimeField(auto_now_add=True)
    # Drives <lastmod> in the sitemap. auto_now, so it cannot drift from
    # reality the way a hand-maintained date would.
    updated_at     = models.DateTimeField(auto_now=True)

    # ── SEO overrides ─────────────────────────────────────────────────────
    # All optional. The storefront generates perfectly serviceable metadata
    # from the name, category, fabric and MOQ; these exist for the products
    # worth writing by hand. Blank means "use the generated one" — never an
    # empty tag.
    meta_title = models.CharField(
        max_length=META_TITLE_MAX, blank=True,
        help_text=f'Overrides the search-result title. Up to {META_TITLE_MAX} characters. '
                  'Blank uses the generated one.',
    )
    meta_description = models.CharField(
        max_length=META_DESCRIPTION_MAX, blank=True,
        help_text=f'Overrides the search-result description. Up to {META_DESCRIPTION_MAX} '
                  'characters. Blank uses the generated one.',
    )
    og_image = CompressedImageField(
        upload_to='products/og/', blank=True, null=True,
        help_text='Image used when the product is shared on WhatsApp or social. '
                  'Blank falls back to the cover image, then the site card.',
    )

    # ── Google Merchant Center ────────────────────────────────────────────
    #
    # Until now the client typed every product into Merchant Center by hand,
    # a second time, from the same details already entered here. These fields
    # drive products.merchant, which pushes the listing over the Merchant API
    # so the product is entered once.
    #
    # The retail price (ProductVariation.mrp) and the wholesale price
    # (b2b_price) are what get published, mirroring the hand-built listings
    # that are already live. Both are gated from anonymous callers in
    # products.serializers; the push runs server-side off the model, so the
    # storefront's gating is unaffected by any of this.
    list_on_merchant = models.BooleanField(
        default=False,
        verbose_name='List on Google Merchant',
        help_text='Publish this product to Google Merchant Center. '
                  'Turning it off removes the listing from Google.',
    )

    # Assigned once, on the first successful push, and never recomputed.
    # Merchant Center keys a listing on its offer ID, so deriving this from
    # the slug or code on every sync would orphan the old listing and create
    # a duplicate the moment either one was edited.
    merchant_offer_id = models.CharField(
        max_length=50, unique=True, null=True, blank=True, editable=False,
        help_text='Offer ID this product occupies in Merchant Center.',
    )

    merchant_synced_at = models.DateTimeField(
        null=True, blank=True, editable=False,
        help_text='When this product last reached Merchant Center.',
    )

    # Empty string means the last attempt succeeded. The failure is kept on
    # the row rather than only logged, because the person who needs to see it
    # is the admin who flipped the toggle, and they are looking at the
    # product editor, not at the server logs.
    merchant_sync_error = models.TextField(
        blank=True, default='', editable=False,
        help_text='Why the last push failed. Blank when the last push worked.',
    )

    def __str__(self):
        return self.name

    def grouped_attributes(self):
        """
        The spec lines for this product, grouped by attribute and in display
        order: [{'name': 'Fit', 'slug': 'fit', 'values': ['Slim Fit']}, ...].

        Grouped here rather than in each serializer so the storefront, the admin
        API and the structured data cannot disagree about the order or the
        shape. Reads whatever is already loaded, so a caller that prefetched
        `attribute_options__attribute` pays one query for a whole page.
        """
        grouped = {}
        for option in self.attribute_options.all():
            attribute = option.attribute
            row = grouped.setdefault(attribute.id, {
                'name': attribute.name, 'slug': attribute.slug,
                'order': attribute.order, 'values': [],
            })
            row['values'].append(option.value)

        rows = sorted(grouped.values(), key=lambda r: (r['order'], r['name']))
        for row in rows:
            row.pop('order')
            row['values'].sort()
        return rows


class ProductImage(models.Model):
    product  = models.ForeignKey(Product, on_delete=models.CASCADE, related_name='gallery_images')
    image    = CompressedImageField(upload_to='products/gallery/')
    alt_text = models.CharField(max_length=255, blank=True)
    order    = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ['order', 'id']

    def save(self, *args, **kwargs):
        if not self.alt_text:
            self.alt_text = default_alt_text(self.product)
        super().save(*args, **kwargs)

    def __str__(self):
        return f"Gallery image for {self.product.name} (#{self.pk})"


class Color(models.Model):
    name     = models.CharField(max_length=100, unique=True)
    hex_code = models.CharField(max_length=7, default='#CCCCCC')

    class Meta:
        ordering = ['name']

    def __str__(self):
        return f"{self.name} ({self.hex_code})"


class ProductColorImage(models.Model):
    """
    Gallery image for one color of a product, uploaded once and shared by
    every variation of that product+color (e.g. a 3-piece and a 5-piece
    "Beige" set both show the same images instead of needing separate
    per-variation uploads).
    """
    product  = models.ForeignKey(Product, on_delete=models.CASCADE, related_name='color_images')
    color    = models.ForeignKey(Color, on_delete=models.CASCADE, related_name='product_images')
    image    = CompressedImageField(upload_to='products/colors/')
    alt_text = models.CharField(max_length=255, blank=True)
    order    = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering            = ['product', 'color', 'order', 'id']
        verbose_name        = 'Product Color Image'
        verbose_name_plural = 'Product Color Images'

    def save(self, *args, **kwargs):
        if not self.alt_text:
            # Colour-specific, since these images differ only by colour and
            # identical alt text across a gallery is barely better than none.
            self.alt_text = f'{default_alt_text(self.product)} — {self.color.name}'[:ALT_TEXT_MAX]
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.product.name} — {self.color.name} (#{self.pk})"


# ── Size Sets ─────────────────────────────────────────────────────────────────

class SizeSet(models.Model):
    """
    A named size set the admin creates, e.g. 'L TO 3XL', 'M TO 4XL'.
    This replaces the hardcoded SIZE_CHOICES on ProductVariation.
    The name becomes the value shown in the Size dropdown on the variation
    inline and is what the API returns as the 'size' string.
    """
    name      = models.CharField(max_length=50, unique=True,
                                 help_text='e.g. "L TO 3XL" or "M TO 4XL"')
    is_active = models.BooleanField(default=True,
                                    help_text='Inactive sets are hidden from the variation dropdown.')
    order     = models.PositiveSmallIntegerField(default=0,
                                                 help_text='Controls display order in the dropdown.')

    class Meta:
        ordering     = ['order', 'name']
        verbose_name = 'Size Set'
        verbose_name_plural = 'Size Sets'

    def __str__(self):
        return self.name


class SizeSetBreakdown(models.Model):
    """
    A reusable breakdown option for a SizeSet.
    e.g. for 'L TO 3XL':
        label            = '1xL, 1xXL, 1x2XL, 1x3XL'
        breakdown_string = '1xL, 1xXL, 1x2XL, 1x3XL'
    Multiple breakdowns can exist per SizeSet so the admin can pick
    the right distribution for each product variation.
    """
    size_set         = models.ForeignKey(SizeSet, on_delete=models.CASCADE,
                                         related_name='breakdowns')
    label            = models.CharField(max_length=255,
                                        help_text='Human-readable label shown in the dropdown, '
                                                  'e.g. "1xL, 2xXL, 1x2XL, 1x3XL"')
    breakdown_string = models.CharField(max_length=255,
                                        help_text='Exact string stored on the variation and '
                                                  'shown to buyers in the tooltip. '
                                                  'Usually the same as the label.')
    pieces           = models.PositiveIntegerField(
        default=1,
        validators=[MinValueValidator(1)],
        help_text='Total garment pieces in this breakdown, e.g. "1xL, 1xXL, 1x2XL, 1x3XL" = 4. '
                  'Used to auto-calculate a variation\'s total MRP/price from its per-piece price.',
    )

    class Meta:
        unique_together     = ('size_set', 'breakdown_string')
        ordering            = ['size_set__name', 'label']
        verbose_name        = 'Size Set Breakdown'
        verbose_name_plural = 'Size Set Breakdowns'

    def __str__(self):
        return f"{self.size_set.name} — {self.label}"


# ── Product Variation ─────────────────────────────────────────────────────────

class ProductVariation(models.Model):

    product       = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="variations")

    # size is now a FK to SizeSet — the admin picks from dynamically created sets.
    # SET_NULL so deleting a SizeSet doesn't cascade-delete variations;
    # the admin should deactivate sets instead.
    size_set      = models.ForeignKey(
        SizeSet, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='variations',
        verbose_name='Size',
    )

    # set_breakdown is now a FK to SizeSetBreakdown — nullable because
    # not every variation needs a breakdown (e.g. if only one breakdown exists).
    size_breakdown = models.ForeignKey(
        SizeSetBreakdown, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='variations',
        verbose_name='Set Breakdown',
    )

    color         = models.CharField(max_length=100, blank=True, null=True)
    color_palette = models.ForeignKey(
        Color, on_delete=models.SET_NULL, null=True, blank=True, related_name='variations'
    )
    sku           = models.CharField(max_length=100, unique=True)

    b2b_price       = models.DecimalField(max_digits=10, decimal_places=2)
    per_piece_price = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    mrp             = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    mrp_per_piece   = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)

    stock_quantity  = models.PositiveIntegerField(default=0)

    # The counter above tracks what the warehouse shipped against online
    # orders. It does not know about the shop: a colourway can sell out over
    # the counter on a Saturday while the column still reads 40. This switch
    # is how that gets said -- the admin turns the row off and buyers stop
    # being able to order it, without the count being falsified to zero and
    # without the variant being deleted, which would take its SKU, its
    # photos and its order history with it. Turning it back on restores the
    # row exactly as it was.
    is_available    = models.BooleanField(
        default=True,
        verbose_name='Available to order',
        help_text='Turn off when this colour or size is finished, including '
                  'when it sold out in the shop. The row stays on the product '
                  'page marked out of stock and the stock count is untouched.',
    )

    image           = CompressedImageField(upload_to='variations/', null=True, blank=True)

    class Meta:
        # unique_together now uses size_set instead of size string
        unique_together = ("product", "size_set", "color")
        verbose_name    = "Product Variation"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Snapshot of the pricing inputs as loaded from the DB (or as
        # initially constructed, for a brand-new instance). save() compares
        # against these to tell whether the admin actually changed a
        # pricing input this time, vs. is just saving an unrelated field
        # (e.g. stock_quantity) on a row that already has a price — see
        # the dirty-check in save() below.
        self._original_per_piece_price   = self.per_piece_price
        self._original_mrp_per_piece     = self.mrp_per_piece
        self._original_size_breakdown_id = self.size_breakdown_id

    def save(self, *args, **kwargs):
        for field in ('b2b_price', 'per_piece_price', 'mrp', 'mrp_per_piece'):
            val = getattr(self, field)
            if val is not None and not isinstance(val, Decimal):
                setattr(self, field,
                        Decimal(str(val)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))

        # Auto-calculate the set totals from the per-piece prices, e.g. a
        # "Set of 3 PCS" breakdown multiplies per-piece price/MRP by 3 —
        # but only when a pricing input actually changed (or this is a
        # brand-new row). Without this guard, saving *any* field (e.g.
        # stock_quantity) would silently recompute and overwrite a
        # b2b_price/mrp that may have been deliberately set to something
        # other than the formula result (a negotiated/rounded price) —
        # and since these fields are readonly in the admin, that overwrite
        # would happen with no visibility at all.
        pricing_inputs_changed = (
            self.pk is None
            or self.per_piece_price != self._original_per_piece_price
            or self.mrp_per_piece != self._original_mrp_per_piece
            or self.size_breakdown_id != self._original_size_breakdown_id
        )
        if pricing_inputs_changed:
            pieces = self.pieces
            if self.per_piece_price is not None:
                self.b2b_price = (self.per_piece_price * pieces).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
            if self.mrp_per_piece is not None:
                self.mrp = (self.mrp_per_piece * pieces).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)

        if self.color_palette_id:
            palette = self.__dict__.get('color_palette')
            if palette is not None:
                self.color = palette.name
            else:
                color_name = Color.objects.filter(
                    pk=self.color_palette_id
                ).values_list('name', flat=True).first()
                if color_name:
                    self.color = color_name

        super().save(*args, **kwargs)

        self._original_per_piece_price   = self.per_piece_price
        self._original_mrp_per_piece     = self.mrp_per_piece
        self._original_size_breakdown_id = self.size_breakdown_id

    # ── Convenience properties used by serializer ─────────────────────────────

    @property
    def sellable(self):
        """
        Orderable right now: switched on and with stock recorded against it.

        Everything that gates a purchase asks this rather than reading
        stock_quantity, so switching a variant off and running it down to
        zero behave identically everywhere.
        """
        return self.is_available and self.stock_quantity > 0

    @property
    def size(self):
        """Returns the size name string, e.g. 'L TO 3XL'. API-compatible."""
        return self.size_set.name if self.size_set else ''

    @property
    def set_breakdown(self):
        """Returns the breakdown string, e.g. '1xL, 1xXL, 1x2XL, 1x3XL'."""
        return self.size_breakdown.breakdown_string if self.size_breakdown else ''

    @property
    def pieces(self):
        """Number of garment pieces in this variation's set breakdown (1 if none)."""
        return self.size_breakdown.pieces if self.size_breakdown else 1

    def __str__(self):
        product_name = (
            self.__dict__['product'].name
            if 'product' in self.__dict__
            else f"SKU {self.sku}"
        )

        return f"{product_name} | {self.size} | {self.color or '—'}"


class VariationImage(models.Model):
    variation = models.ForeignKey(ProductVariation, on_delete=models.CASCADE, related_name='gallery_images')
    image     = CompressedImageField(upload_to='variations/gallery/')
    alt_text  = models.CharField(max_length=255, blank=True)
    order     = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ['order', 'id']

    def __str__(self):
        return f"Image for {self.variation} (#{self.pk})"