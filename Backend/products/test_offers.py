"""
Offers: what they cover, when they run, and what the storefront is told.

Two things are worth pinning here, and both are about an offer not being a
list. Membership is resolved from the categories an offer covers, so the
catalogue can move underneath it — a product added to Jeans tomorrow is in the
Jeans offer without anyone touching the offer. And "live" is one test on the
server, applied identically by the offers page, the offer's own page, the
product filter and any hero slide pointing at it, so a finished sale cannot
survive in one of those four places.
"""

from datetime import timedelta
from decimal import Decimal

from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone

from orders.models import Coupon

from .models import Category, HeroSlide, Offer, Product


def _product(name, slug, category=None, is_active=True):
    # A picture is what the storefront requires everywhere else, so the
    # fixtures have one; an image-less product is tested separately.
    return Product.objects.create(
        name=name, slug=slug, category=category, is_active=is_active,
        image='products/x.jpg',
    )


def _coupon(code='SAVE20', **over):
    data = {
        'code': code,
        'discount_type': Coupon.DiscountType.PERCENTAGE,
        'discount_value': Decimal('20'),
        'valid_from': timezone.now() - timedelta(days=1),
        'valid_to': timezone.now() + timedelta(days=30),
    }
    data.update(over)
    return Coupon.objects.create(**data)


class OfferMembershipTests(TestCase):
    """What product_queryset() resolves to."""

    def setUp(self):
        self.jeans  = Category.objects.create(name='Jeans', slug='jeans')
        self.shorts = Category.objects.create(name='Shorts', slug='shorts')
        self.slim   = _product('Slim Fit', 'slim-fit', self.jeans)
        self.wide   = _product('Wide Leg', 'wide-leg', self.jeans)
        self.beach  = _product('Beach Short', 'beach-short', self.shorts)
        self.offer  = Offer.objects.create(title='Winter Sale')

    def test_an_empty_offer_covers_nothing(self):
        # Specifically not "everything": an unfiltered queryset here would put
        # the whole catalogue on sale the moment an offer was created.
        self.assertEqual(list(self.offer.product_queryset()), [])

    def test_a_category_covers_everything_in_it(self):
        self.offer.categories.add(self.jeans)
        self.assertCountEqual(self.offer.product_queryset(), [self.slim, self.wide])

    def test_a_product_added_to_the_category_later_joins_by_itself(self):
        # The reason membership is resolved and not stored.
        self.offer.categories.add(self.jeans)
        new = _product('Straight Cut', 'straight-cut', self.jeans)
        self.assertIn(new, self.offer.product_queryset())

    def test_sub_categories_come_with_their_parent(self):
        sub = Category.objects.create(name='Boxers', slug='boxers', parent=self.jeans)
        filed_under_sub = _product('Boxer A', 'boxer-a', sub)
        self.offer.categories.add(self.jeans)
        self.assertIn(filed_under_sub, self.offer.product_queryset())

    def test_a_product_listed_in_a_sub_category_counts_too(self):
        sub = Category.objects.create(name='Boxers', slug='boxers', parent=self.jeans)
        self.beach.subcategories.add(sub)
        self.offer.categories.add(self.jeans)
        self.assertIn(self.beach, self.offer.product_queryset())

    def test_named_products_are_added_to_the_categories(self):
        self.offer.categories.add(self.jeans)
        self.offer.products.add(self.beach)
        self.assertCountEqual(self.offer.product_queryset(),
                              [self.slim, self.wide, self.beach])

    def test_a_product_in_both_appears_once(self):
        self.offer.categories.add(self.jeans)
        self.offer.products.add(self.slim)
        self.assertEqual(self.offer.product_queryset().filter(id=self.slim.id).count(), 1)

    def test_switched_off_products_are_left_out(self):
        self.wide.is_active = False
        self.wide.save(update_fields=['is_active'])
        self.offer.categories.add(self.jeans)
        self.assertCountEqual(self.offer.product_queryset(), [self.slim])

    def test_products_without_a_picture_are_left_out(self):
        # Matching the catalogue, which will not show them either — an offer
        # that counted them would promise more than its page can display.
        bare = Product.objects.create(name='No Photo', slug='no-photo', category=self.jeans)
        self.offer.categories.add(self.jeans)
        self.assertNotIn(bare, self.offer.product_queryset())

    def test_product_count_matches(self):
        self.offer.categories.add(self.jeans)
        self.assertEqual(self.offer.product_count, 2)


class OfferLifecycleTests(TestCase):
    """is_live, and the status the panel shows."""

    def test_a_new_offer_is_a_draft(self):
        # Off by default, so an offer can be built up before anyone sees it.
        offer = Offer.objects.create(title='Draft')
        self.assertFalse(offer.is_active)
        self.assertFalse(offer.is_live)
        self.assertEqual(offer.status, 'draft')

    def test_switched_on_with_no_dates_is_live(self):
        offer = Offer.objects.create(title='Open ended', is_active=True)
        self.assertTrue(offer.is_live)
        self.assertEqual(offer.status, 'live')

    def test_before_the_start_it_is_scheduled(self):
        offer = Offer.objects.create(
            title='Next week', is_active=True,
            starts_at=timezone.now() + timedelta(days=7))
        self.assertFalse(offer.is_live)
        self.assertEqual(offer.status, 'scheduled')

    def test_after_the_end_it_is_over(self):
        offer = Offer.objects.create(
            title='Last month', is_active=True,
            starts_at=timezone.now() - timedelta(days=30),
            ends_at=timezone.now() - timedelta(days=1))
        self.assertFalse(offer.is_live)
        self.assertEqual(offer.status, 'ended')

    def test_inside_the_window_it_is_live(self):
        offer = Offer.objects.create(
            title='Now', is_active=True,
            starts_at=timezone.now() - timedelta(hours=1),
            ends_at=timezone.now() + timedelta(hours=1))
        self.assertTrue(offer.is_live)


class OfferSlugTests(TestCase):

    def test_the_slug_comes_from_the_title(self):
        self.assertEqual(Offer.objects.create(title='Winter Clearance').slug, 'winter-clearance')

    def test_a_second_offer_of_the_same_name_does_not_clash(self):
        # The panel has no slug field on screen, so a collision would surface
        # as an unexplained save failure.
        first  = Offer.objects.create(title='Winter Clearance')
        second = Offer.objects.create(title='Winter Clearance')
        self.assertNotEqual(first.slug, second.slug)
        self.assertEqual(second.slug, 'winter-clearance-2')

    def test_a_chosen_slug_is_kept(self):
        self.assertEqual(Offer.objects.create(title='Winter', slug='w25').slug, 'w25')


class OfferWordingTests(TestCase):
    """The badge and the code, both derived rather than retyped."""

    def test_a_percentage_coupon_writes_its_own_badge(self):
        offer = Offer.objects.create(title='Sale', coupon=_coupon())
        self.assertEqual(offer.discount_label, '20% OFF')

    def test_a_fixed_coupon_writes_a_rupee_badge(self):
        coupon = _coupon(code='FLAT500', discount_type=Coupon.DiscountType.FIXED_AMOUNT,
                         discount_value=Decimal('500'))
        offer = Offer.objects.create(title='Sale', coupon=coupon)
        self.assertEqual(offer.discount_label, '₹500 OFF')

    def test_the_admins_own_wording_wins(self):
        offer = Offer.objects.create(title='Sale', coupon=_coupon(), badge_text='BUY 3 GET 1')
        self.assertEqual(offer.discount_label, 'BUY 3 GET 1')

    def test_no_coupon_and_no_wording_means_no_badge(self):
        self.assertIsNone(Offer.objects.create(title='Edit').discount_label)

    def test_a_lapsed_coupon_code_is_not_quoted(self):
        # Printing a code checkout will reject is worse than printing none.
        lapsed = _coupon(code='OLD20', valid_to=timezone.now() - timedelta(days=1),
                         valid_from=timezone.now() - timedelta(days=30))
        offer = Offer.objects.create(title='Sale', coupon=lapsed)
        self.assertIsNone(offer.coupon_code)

    def test_a_valid_coupon_code_is_quoted(self):
        offer = Offer.objects.create(title='Sale', coupon=_coupon())
        self.assertEqual(offer.coupon_code, 'SAVE20')


class PublicOfferApiTests(TestCase):
    """/api/products/offers/ — and what it refuses to serve."""

    def setUp(self):
        self.jeans = Category.objects.create(name='Jeans', slug='jeans')
        self.slim  = _product('Slim Fit', 'slim-fit', self.jeans)
        self.offer = Offer.objects.create(title='Winter Sale', is_active=True,
                                          headline='20% off jeans', coupon=_coupon())
        self.offer.categories.add(self.jeans)

    def test_the_list_is_public(self):
        r = self.client.get('/api/products/offers/')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(r.json()), 1)

    def test_the_payload_carries_what_the_page_needs(self):
        row = self.client.get('/api/products/offers/').json()[0]
        self.assertEqual(row['slug'], 'winter-sale')
        self.assertEqual(row['discount_label'], '20% OFF')
        self.assertEqual(row['coupon_code'], 'SAVE20')
        self.assertEqual(row['product_count'], 1)
        self.assertEqual(row['url'], '/offers/winter-sale')
        self.assertEqual(row['coupon_terms']['min_order_value'], '0.00')

    def test_a_draft_is_not_listed(self):
        self.offer.is_active = False
        self.offer.save(update_fields=['is_active'])
        self.assertEqual(self.client.get('/api/products/offers/').json(), [])

    def test_a_finished_offer_is_not_listed(self):
        self.offer.ends_at = timezone.now() - timedelta(minutes=1)
        self.offer.save(update_fields=['ends_at'])
        self.assertEqual(self.client.get('/api/products/offers/').json(), [])

    def test_a_scheduled_offer_is_not_listed_yet(self):
        self.offer.starts_at = timezone.now() + timedelta(days=2)
        self.offer.save(update_fields=['starts_at'])
        self.assertEqual(self.client.get('/api/products/offers/').json(), [])

    def test_the_detail_page_is_served_while_it_runs(self):
        r = self.client.get('/api/products/offers/winter-sale/')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()['title'], 'Winter Sale')

    def test_the_detail_page_404s_once_it_ends(self):
        # A real 404, so the storefront and the crawler both learn the page
        # is gone instead of being shown a finished sale.
        self.offer.ends_at = timezone.now() - timedelta(minutes=1)
        self.offer.save(update_fields=['ends_at'])
        self.assertEqual(self.client.get('/api/products/offers/winter-sale/').status_code, 404)


class OfferCatalogFilterTests(TestCase):
    """/api/products/catalog/?offer=<slug>."""

    def setUp(self):
        # The catalogue list is cache_page'd for 15 minutes and LocMemCache
        # outlives a test, so without this one test reads another's answer for
        # the same URL. (In production that cache is the point: an offer that
        # has just ended 404s on its own page immediately, which is what a
        # buyer sees, while this list goes stale for at most 15 minutes.)
        cache.clear()
        self.jeans  = Category.objects.create(name='Jeans', slug='jeans')
        self.shorts = Category.objects.create(name='Shorts', slug='shorts')
        self.slim   = _product('Slim Fit', 'slim-fit', self.jeans)
        self.beach  = _product('Beach Short', 'beach-short', self.shorts)
        self.offer  = Offer.objects.create(title='Winter Sale', is_active=True)
        self.offer.categories.add(self.jeans)

    def _slugs(self, query):
        rows = self.client.get(query).json()
        rows = rows.get('results', rows) if isinstance(rows, dict) else rows
        return {r['slug'] for r in rows}

    def test_it_returns_only_the_offers_products(self):
        self.assertEqual(self._slugs('/api/products/catalog/?offer=winter-sale'), {'slim-fit'})

    def test_an_unknown_slug_returns_nothing(self):
        # Not the whole catalogue, which is what an ignored filter would do.
        self.assertEqual(self._slugs('/api/products/catalog/?offer=nope'), set())

    def test_a_finished_offer_returns_nothing(self):
        self.offer.ends_at = timezone.now() - timedelta(minutes=1)
        self.offer.save(update_fields=['ends_at'])
        self.assertEqual(self._slugs('/api/products/catalog/?offer=winter-sale'), set())

    def test_without_the_filter_everything_is_still_listed(self):
        self.assertEqual(self._slugs('/api/products/catalog/'), {'slim-fit', 'beach-short'})


class HeroSlideOfferLinkTests(TestCase):
    """A slide pointed at an offer."""

    def setUp(self):
        self.offer = Offer.objects.create(title='Winter Sale', is_active=True)
        self.slide = HeroSlide.objects.create(
            image='hero_slides/a.jpg', caption='Winter', is_active=True,
            link_type=HeroSlide.LinkType.OFFER, link_offer=self.offer)

    def test_it_opens_the_offer_page(self):
        self.assertEqual(self.slide.link_target, '/offers/winter-sale')
        self.assertEqual(self.slide.link_label, 'Shop the offer')

    def test_it_stops_being_clickable_when_the_offer_ends(self):
        # The slide outlives the sale; it must not keep sending buyers to a
        # page that now says the offer has finished.
        self.offer.ends_at = timezone.now() - timedelta(minutes=1)
        self.offer.save(update_fields=['ends_at'])
        self.slide.refresh_from_db()
        self.assertIsNone(self.slide.link_target)
        self.assertTrue(self.slide.link_incomplete)

    def test_a_draft_offer_is_not_linked_to_either(self):
        self.offer.is_active = False
        self.offer.save(update_fields=['is_active'])
        self.slide.refresh_from_db()
        self.assertIsNone(self.slide.link_target)

    def test_a_deleted_offer_leaves_the_slide_unclickable(self):
        self.offer.delete()                        # FK is SET_NULL
        self.slide.refresh_from_db()
        self.assertIsNone(self.slide.link_target)

    def test_switching_away_clears_the_offer(self):
        self.slide.link_type = HeroSlide.LinkType.CATALOG
        self.slide.save()
        self.slide.refresh_from_db()
        self.assertIsNone(self.slide.link_offer_id)

    def test_the_public_payload_carries_the_offer_link(self):
        row = self.client.get('/api/products/hero-slides/').json()[0]
        self.assertEqual(row['link'], '/offers/winter-sale')
        self.assertEqual(row['cta_label'], 'Shop the offer')
