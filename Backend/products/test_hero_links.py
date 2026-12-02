"""
Where a hero slide goes when it is clicked.

A banner that links somewhere is a promise to a buyer, and the ways it can
quietly stop being true are all structural: the category it pointed at is
renamed or deleted, the product is switched off, the link was never finished.
So the tests here are mostly about the *absence* of a link — that each of those
resolves to a plain picture rather than to an href that 404s.

The resolution itself lives on the model and is read by the storefront
endpoint, the Django admin and the React panel alike, which is why it is pinned
in one place.
"""

from django.core.exceptions import ValidationError
from django.test import TestCase

from .models import Category, HeroSlide, Product, validate_hero_link_url


def _slide(**over):
    """A slide with a picture — the public endpoint skips image-less rows."""
    data = {'image': 'hero_slides/banner.jpg', 'caption': 'Winter offer', 'is_active': True}
    data.update(over)
    return HeroSlide.objects.create(**data)


class LinkTargetTests(TestCase):
    """The resolved path, per link type."""

    def setUp(self):
        self.category = Category.objects.create(name='Jeans', slug='jeans')
        self.product  = Product.objects.create(
            name='Blue Slim Fit', slug='blue-slim-fit', category=self.category,
        )

    def test_a_new_slide_is_not_clickable(self):
        # The default has to be "no link": every slide that existed before this
        # feature keeps behaving exactly as it did.
        slide = _slide()
        self.assertEqual(slide.link_type, HeroSlide.LinkType.NONE)
        self.assertIsNone(slide.link_target)
        self.assertIsNone(slide.link_label)
        self.assertFalse(slide.link_incomplete)

    def test_catalogue(self):
        slide = _slide(link_type=HeroSlide.LinkType.CATALOG)
        self.assertEqual(slide.link_target, '/catalog')

    def test_category_path_comes_from_the_slug(self):
        slide = _slide(link_type=HeroSlide.LinkType.CATEGORY, link_category=self.category)
        self.assertEqual(slide.link_target, '/catalog/jeans')

    def test_a_renamed_category_takes_the_slide_with_it(self):
        # The whole reason the destination is a foreign key and not a typed
        # URL: the slug moves and the banner follows, with nobody editing it.
        slide = _slide(link_type=HeroSlide.LinkType.CATEGORY, link_category=self.category)
        self.category.slug = 'mens-jeans'
        self.category.save(update_fields=['slug'])
        slide.refresh_from_db()
        self.assertEqual(slide.link_target, '/catalog/mens-jeans')

    def test_a_deleted_category_leaves_the_slide_unclickable(self):
        slide = _slide(link_type=HeroSlide.LinkType.CATEGORY, link_category=self.category)
        self.category.delete()                  # FK is SET_NULL
        slide.refresh_from_db()
        self.assertIsNone(slide.link_target)
        self.assertTrue(slide.link_incomplete)

    def test_product_path_comes_from_the_slug(self):
        slide = _slide(link_type=HeroSlide.LinkType.PRODUCT, link_product=self.product)
        self.assertEqual(slide.link_target, '/product/blue-slim-fit')

    def test_an_inactive_product_is_not_linked_to(self):
        # Its page is not shown to buyers, so the home page would be sending
        # them to a dead end.
        slide = _slide(link_type=HeroSlide.LinkType.PRODUCT, link_product=self.product)
        self.product.is_active = False
        self.product.save(update_fields=['is_active'])
        slide.refresh_from_db()
        self.assertIsNone(slide.link_target)
        self.assertTrue(slide.link_incomplete)

    def test_typed_path(self):
        slide = _slide(link_type=HeroSlide.LinkType.URL, link_url='/catalog?sort=new')
        self.assertEqual(slide.link_target, '/catalog?sort=new')
        self.assertFalse(slide.link_is_external)

    def test_typed_external_url_is_marked_external(self):
        slide = _slide(link_type=HeroSlide.LinkType.URL,
                       link_url='https://example.com/lookbook')
        self.assertEqual(slide.link_target, 'https://example.com/lookbook')
        self.assertTrue(slide.link_is_external)

    def test_a_type_chosen_without_a_destination_is_incomplete_not_invalid(self):
        # The panel picks the type first and the destination second, so this
        # state has to be saveable — it just must not be clickable.
        slide = _slide(link_type=HeroSlide.LinkType.CATEGORY)
        self.assertIsNone(slide.link_target)
        self.assertTrue(slide.link_incomplete)


class LinkLabelTests(TestCase):

    def test_blank_label_falls_back_to_one_per_type(self):
        slide = _slide(link_type=HeroSlide.LinkType.CATALOG)
        self.assertEqual(slide.link_label, 'Browse the catalogue')

    def test_an_admins_wording_wins(self):
        slide = _slide(link_type=HeroSlide.LinkType.CATALOG, cta_label='Shop the sale')
        self.assertEqual(slide.link_label, 'Shop the sale')

    def test_no_label_without_a_destination(self):
        # Otherwise the storefront would paint a button over a slide that does
        # nothing when it is pressed.
        slide = _slide(link_type=HeroSlide.LinkType.CATEGORY, cta_label='Shop the sale')
        self.assertIsNone(slide.link_label)


class LinkNormalisationTests(TestCase):
    """save() keeps only the field the chosen type uses."""

    def setUp(self):
        self.category = Category.objects.create(name='Jeans', slug='jeans')

    def test_switching_type_clears_the_old_destination(self):
        slide = _slide(link_type=HeroSlide.LinkType.CATEGORY, link_category=self.category)
        slide.link_type = HeroSlide.LinkType.URL
        slide.link_url  = '/catalog'
        slide.save()
        slide.refresh_from_db()
        self.assertIsNone(slide.link_category_id)
        self.assertEqual(slide.link_url, '/catalog')

    def test_going_back_to_not_clickable_clears_everything(self):
        slide = _slide(link_type=HeroSlide.LinkType.URL, link_url='/catalog',
                       cta_label='Shop now')
        slide.link_type = HeroSlide.LinkType.NONE
        slide.save()
        slide.refresh_from_db()
        self.assertEqual(slide.link_url, '')
        self.assertEqual(slide.cta_label, '')

    def test_a_reorder_does_not_disturb_the_link(self):
        # Reordering saves with update_fields=['order']; the normalisation in
        # save() must not write anything behind that.
        slide = _slide(link_type=HeroSlide.LinkType.CATEGORY, link_category=self.category)
        slide.order = 3
        slide.save(update_fields=['order'])
        slide.refresh_from_db()
        self.assertEqual(slide.link_target, '/catalog/jeans')


class LinkUrlValidatorTests(TestCase):
    """
    The typed URL is rendered straight into an href, so the scheme is policed
    at the field rather than hoped about downstream.
    """

    def test_accepts_a_site_path(self):
        validate_hero_link_url('/catalog/jeans')

    def test_accepts_https(self):
        validate_hero_link_url('https://example.com/offer')

    def test_accepts_blank(self):
        validate_hero_link_url('')

    def test_rejects_javascript(self):
        with self.assertRaises(ValidationError):
            validate_hero_link_url('javascript:alert(1)')

    def test_rejects_data_url(self):
        with self.assertRaises(ValidationError):
            validate_hero_link_url('data:text/html,<script>alert(1)</script>')

    def test_rejects_protocol_relative(self):
        # Reads like a path, leaves the site.
        with self.assertRaises(ValidationError):
            validate_hero_link_url('//evil.example/offer')

    def test_rejects_a_bare_hostname(self):
        with self.assertRaises(ValidationError):
            validate_hero_link_url('example.com/offer')


class PublicHeroSlideApiTests(TestCase):
    """
    GET /api/products/hero-slides/ — what the home page is handed.

    The client is given a resolved `link` and nothing to interpret: no link
    type, no slug, no branching. One field to test for, so a slide whose target
    has gone away is rendered as a plain picture without the home page having
    to know why.
    """

    URL = '/api/products/hero-slides/'

    def setUp(self):
        self.category = Category.objects.create(name='Jeans', slug='jeans')

    def test_a_linked_slide_carries_its_path_and_label(self):
        _slide(link_type=HeroSlide.LinkType.CATEGORY, link_category=self.category,
               cta_label='Shop the offer')
        body = self.client.get(self.URL).json()
        self.assertEqual(len(body), 1)
        self.assertEqual(body[0]['link'], '/catalog/jeans')
        self.assertEqual(body[0]['cta_label'], 'Shop the offer')
        self.assertFalse(body[0]['link_is_external'])

    def test_an_unlinked_slide_sends_nulls(self):
        _slide()
        row = self.client.get(self.URL).json()[0]
        self.assertIsNone(row['link'])
        self.assertIsNone(row['cta_label'])
        self.assertFalse(row['link_is_external'])

    def test_an_unfinished_link_sends_nulls_too(self):
        _slide(link_type=HeroSlide.LinkType.PRODUCT)
        row = self.client.get(self.URL).json()[0]
        self.assertIsNone(row['link'])
        self.assertIsNone(row['cta_label'])

    def test_the_endpoint_is_public(self):
        _slide()
        self.assertEqual(self.client.get(self.URL).status_code, 200)

    def test_inactive_slides_are_not_served(self):
        _slide(is_active=False)
        self.assertEqual(self.client.get(self.URL).json(), [])

    def test_the_payload_does_not_grow_a_query_per_slide(self):
        # link_category/link_product are joined, not fetched per row.
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        for i in range(2):
            _slide(order=i, link_type=HeroSlide.LinkType.CATEGORY,
                   link_category=self.category)
        with CaptureQueriesContext(connection) as few:
            self.client.get(self.URL)

        for i in range(2, 8):
            _slide(order=i, link_type=HeroSlide.LinkType.CATEGORY,
                   link_category=self.category)
        with CaptureQueriesContext(connection) as many:
            self.client.get(self.URL)

        self.assertEqual(len(many), len(few),
                         'the hero endpoint gained a query per slide')
