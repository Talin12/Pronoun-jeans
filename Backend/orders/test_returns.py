"""
Tests for the two-calendar-day return/exchange claim.

The window is the whole feature: a form that accepts a claim on day five is
worse than no form, because it promises the buyer something the published
policy does not give them. So most of what follows is about the boundary —
when the clock starts, when it stops, and that nothing can be filed outside it
whichever way the request comes in.
"""

import datetime
import json
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from orders import return_window
from orders.models import Order, OrderItem, ReturnRequest
from products.models import (
    Category, Color, Product, ProductVariation, SizeSet, SizeSetBreakdown,
)

IST = datetime.timezone(datetime.timedelta(hours=5, minutes=30))


def _ist(year, month, day, hour=12, minute=0):
    return datetime.datetime(year, month, day, hour, minute, tzinfo=IST)


class ReturnWindowArithmeticTests(TestCase):
    """No DB, no HTTP: just the cut-off maths, which everything else trusts."""

    def test_window_is_counted_in_calendar_days_not_hours(self):
        # Delivered one minute before midnight and at breakfast the next
        # morning are 9 hours apart but land on consecutive dates, so their
        # deadlines must differ by a whole day — not by 9 hours.
        late  = return_window.closes_at(_ist(2026, 12, 1, 23, 59))
        early = return_window.closes_at(_ist(2026, 12, 2, 7, 30))
        self.assertEqual((early - late), datetime.timedelta(days=1))

    def test_deadline_is_the_end_of_the_second_day_after_delivery(self):
        closes = return_window.closes_at(_ist(2026, 12, 14, 9, 0))
        # Delivered Mon 14 Dec -> claimable through Wed 16 Dec, so the cut-off
        # is the first instant of Thu 17 Dec.
        self.assertEqual(timezone.localtime(closes, IST), _ist(2026, 12, 17, 0, 0))

    def test_the_whole_of_the_last_day_is_inside_the_window(self):
        delivered = _ist(2026, 12, 14, 9, 0)
        self.assertTrue(return_window.is_open(delivered, now=_ist(2026, 12, 16, 23, 59)))
        self.assertFalse(return_window.is_open(delivered, now=_ist(2026, 12, 17, 0, 1)))

    def test_undelivered_order_has_no_window(self):
        self.assertIsNone(return_window.closes_at(None))
        self.assertFalse(return_window.is_open(None))
        self.assertEqual(return_window.hours_left(None), 0)

    def test_window_survives_a_month_and_year_boundary(self):
        closes = return_window.closes_at(_ist(2026, 12, 30, 18, 0))
        self.assertEqual(timezone.localtime(closes, IST), _ist(2027, 1, 2, 0, 0))


class UnboxingVideoValidatorTests(TestCase):
    """The size ceiling, tested at the validator.

    Not through the API: the test client re-encodes the multipart body, so a
    forged `.size` on an UploadedFile never survives the round trip and the
    request would sail through to the storage backend. The validator is what
    the model field and the serializer both run, so this is the real gate.
    """

    def test_a_video_over_the_ceiling_is_rejected(self):
        from django.core.exceptions import ValidationError

        from core.utils.videos import MAX_VIDEO_BYTES, validate_unboxing_video

        oversized = SimpleUploadedFile('unboxing.mp4', b'0' * 16, content_type='video/mp4')
        oversized.size = MAX_VIDEO_BYTES + 1
        with self.assertRaises(ValidationError) as caught:
            validate_unboxing_video(oversized)
        # The buyer has to be told what to do about it, not just "invalid".
        self.assertIn('limit', ' '.join(caught.exception.messages).lower())

    def test_a_video_inside_the_ceiling_passes(self):
        from core.utils.videos import MAX_VIDEO_BYTES, validate_unboxing_video

        ok = SimpleUploadedFile('unboxing.mov', b'0' * 16, content_type='video/quicktime')
        ok.size = MAX_VIDEO_BYTES - 1
        validate_unboxing_video(ok)  # must not raise

    def test_a_non_video_extension_is_rejected(self):
        from django.core.exceptions import ValidationError

        from core.utils.videos import validate_unboxing_video

        for name in ('claim.pdf', 'photo.jpg', 'notes.txt', 'archive.zip'):
            with self.subTest(name=name):
                with self.assertRaises(ValidationError):
                    validate_unboxing_video(SimpleUploadedFile(name, b'0' * 16))

    def test_phone_recorded_formats_are_accepted(self):
        from core.utils.videos import validate_unboxing_video

        for name in ('clip.MP4', 'clip.mov', 'clip.3gp', 'clip.webm'):
            with self.subTest(name=name):
                validate_unboxing_video(SimpleUploadedFile(name, b'0' * 16))


class ReturnClaimTestCase(TestCase):
    """Shared fixture: one buyer, one delivered two-line order."""

    def setUp(self):
        User = get_user_model()
        self.buyer = User(email='buyer@test.com', username='buyer', is_active=True)
        self.buyer.set_password('x')
        self.buyer.save()
        self.client = APIClient()
        self.client.force_authenticate(user=self.buyer)

        category  = Category.objects.create(name='Jeans', slug='jeans')
        product   = Product.objects.create(
            name='D. NO 901 STRAIGHT', slug='d-no-901', code='PJ901',
            category=category, moq=1,
        )
        size_set  = SizeSet.objects.create(name='30 TO 36')
        breakdown = SizeSetBreakdown.objects.create(
            size_set=size_set, label='1x30, 1x32, 1x34, 1x36',
            breakdown_string='1x30, 1x32, 1x34, 1x36', pieces=4,
        )
        self.variation = ProductVariation.objects.create(
            product=product, size_set=size_set, size_breakdown=breakdown,
            color_palette=Color.objects.create(name='INDIGO', hex_code='#3F51B5'),
            sku='PJ901_INDIGO_3036',
            per_piece_price=Decimal('700.00'), mrp_per_piece=Decimal('1499.00'),
            stock_quantity=50,
        )
        self.order = Order.objects.create(
            user=self.buyer, status=Order.Status.SHIPPED,
            total_amount=Decimal('14000.00'),
        )
        self.item_a = OrderItem.objects.create(
            order=self.order, variation=self.variation, quantity=10, price=Decimal('700.00'),
        )
        self.item_b = OrderItem.objects.create(
            order=self.order, variation=self.variation, quantity=4, price=Decimal('700.00'),
        )

    def deliver(self, when=None):
        """Mark the order delivered, optionally backdating the stamp."""
        self.order.status = Order.Status.DELIVERED
        self.order.save()
        if when is not None:
            Order.objects.filter(pk=self.order.pk).update(delivered_at=when)
        self.order.refresh_from_db()
        return self.order

    def url(self, order=None):
        return f'/api/orders/orders/{(order or self.order).id}/return/'

    def payload(self, **overrides):
        data = {
            'reason':  ReturnRequest.Reason.DAMAGED,
            'details': 'Four pieces have torn back pockets and one has a bleach stain.',
            'contact_phone': '9876543210',
            'unboxing_video_url': 'https://drive.google.com/file/d/abc123/view',
            'goods_unused_confirmed': True,
            'packaging_kept_confirmed': True,
            'items': json.dumps([{'order_item': self.item_a.id, 'quantity': 4}]),
        }
        data.update(overrides)
        return data


class DeliveredStampTests(ReturnClaimTestCase):

    def test_delivered_at_is_stamped_on_the_first_delivery(self):
        self.assertIsNone(self.order.delivered_at)
        before = timezone.now()
        self.deliver()
        self.assertIsNotNone(self.order.delivered_at)
        self.assertGreaterEqual(self.order.delivered_at, before)

    def test_delivered_at_is_not_re_stamped_by_a_later_save(self):
        self.deliver()
        first = self.order.delivered_at
        self.order.courier_name = 'Bigship'
        self.order.save()
        self.order.refresh_from_db()
        # Re-stamping would hand the buyer a fresh two-day window every time
        # someone edited the order.
        self.assertEqual(self.order.delivered_at, first)

    def test_a_pending_order_has_no_window_and_cannot_be_claimed_on(self):
        self.assertFalse(self.order.return_window_open)
        self.assertFalse(self.order.can_request_return)
        self.assertIsNone(self.order.return_window_closes_at)


class ReturnEligibilityApiTests(ReturnClaimTestCase):

    def test_get_reports_an_open_window_on_a_fresh_delivery(self):
        self.deliver()
        res = self.client.get(self.url())
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.data['can_request_return'])
        self.assertTrue(res.data['return_window_open'])
        self.assertEqual(res.data['return_window_days'], return_window.WINDOW_DAYS)
        self.assertIsNone(res.data['return_request'])
        # Only the two eligible cases are offered; change-of-mind is not.
        self.assertEqual(
            {r['value'] for r in res.data['reasons']},
            {'DAMAGED', 'WRONG_GOODS'},
        )

    def test_get_reports_a_closed_window_once_the_two_days_have_passed(self):
        self.deliver(when=timezone.now() - datetime.timedelta(days=4))
        res = self.client.get(self.url())
        self.assertEqual(res.status_code, 200)
        self.assertFalse(res.data['can_request_return'])
        self.assertFalse(res.data['return_window_open'])

    def test_another_buyers_order_is_not_found(self):
        User   = get_user_model()
        other  = User(email='other@test.com', username='other', is_active=True)
        other.set_password('x')
        other.save()
        client = APIClient()
        client.force_authenticate(user=other)
        self.deliver()
        self.assertEqual(client.get(self.url()).status_code, 404)
        self.assertEqual(client.post(self.url(), self.payload()).status_code, 404)

    def test_anonymous_access_is_refused(self):
        self.deliver()
        self.assertIn(APIClient().get(self.url()).status_code, (401, 403))


@patch('orders.views.send_return_request_emails', lambda claim: None)
class FileClaimTests(ReturnClaimTestCase):

    def test_a_valid_claim_inside_the_window_is_accepted(self):
        self.deliver()
        res = self.client.post(self.url(), self.payload())
        self.assertEqual(res.status_code, 201, res.data)

        claim = ReturnRequest.objects.get(order=self.order)
        self.assertEqual(claim.status, ReturnRequest.Status.SUBMITTED)
        self.assertEqual(claim.raised_by, self.buyer)
        self.assertEqual(claim.items.count(), 1)
        line = claim.items.first()
        self.assertEqual(line.order_item, self.item_a)
        self.assertEqual(line.quantity, 4)

    def test_a_claim_is_refused_after_the_window_closes(self):
        self.deliver(when=timezone.now() - datetime.timedelta(days=3))
        res = self.client.post(self.url(), self.payload())
        self.assertEqual(res.status_code, 400)
        self.assertIn('window', res.data['detail'].lower())
        self.assertFalse(ReturnRequest.objects.exists())

    def test_a_claim_is_refused_on_the_last_day_plus_one_minute(self):
        # Delivered at 10:00, so the window shuts at 00:00 three days later.
        # One minute past that must fail even though "two days" of elapsed
        # time have not quite passed in some readings.
        delivered = timezone.now() - datetime.timedelta(days=2)
        closes    = return_window.closes_at(delivered)
        self.deliver(when=delivered)
        with patch('django.utils.timezone.now', return_value=closes + datetime.timedelta(minutes=1)):
            res = self.client.post(self.url(), self.payload())
        self.assertEqual(res.status_code, 400)

    def test_a_claim_is_refused_before_delivery(self):
        res = self.client.post(self.url(), self.payload())
        self.assertEqual(res.status_code, 400)
        self.assertIn('delivered', res.data['detail'].lower())
        self.assertFalse(ReturnRequest.objects.exists())

    def test_a_cancelled_order_cannot_be_claimed_on(self):
        self.order.status = Order.Status.CANCELLED
        self.order.save()
        res = self.client.post(self.url(), self.payload())
        self.assertEqual(res.status_code, 400)

    def test_only_one_claim_per_order(self):
        self.deliver()
        self.assertEqual(self.client.post(self.url(), self.payload()).status_code, 201)
        second = self.client.post(self.url(), self.payload())
        self.assertEqual(second.status_code, 409)
        self.assertEqual(ReturnRequest.objects.count(), 1)

    def test_the_parcel_opening_video_is_compulsory(self):
        self.deliver()
        res = self.client.post(self.url(), self.payload(unboxing_video_url=''))
        self.assertEqual(res.status_code, 400)
        self.assertIn('unboxing_video', res.data)
        self.assertFalse(ReturnRequest.objects.exists())

    @patch('core.storage.cloudinary.uploader.upload')
    def test_an_uploaded_video_satisfies_the_evidence_rule(self, mock_upload):
        # Cloudinary is mocked out: the point here is that an upload counts as
        # the compulsory evidence on its own, with no link given — and that it
        # is pushed as a video, not as an image the API would refuse.
        mock_upload.return_value = {'public_id': 'return_claims/videos/unboxing'}
        self.deliver()
        video = SimpleUploadedFile(
            'unboxing.mp4', b'\x00\x00\x00\x18ftypmp42', content_type='video/mp4',
        )
        res = self.client.post(
            self.url(),
            self.payload(unboxing_video_url='', unboxing_video=video),
            format='multipart',
        )
        self.assertEqual(res.status_code, 201, res.data)
        claim = ReturnRequest.objects.get(order=self.order)
        self.assertTrue(claim.has_video_evidence)
        self.assertEqual(mock_upload.call_args.kwargs['resource_type'], 'video')

    def test_a_non_video_upload_is_rejected(self):
        self.deliver()
        res = self.client.post(
            self.url(),
            self.payload(unboxing_video_url='', unboxing_video=SimpleUploadedFile(
                'claim.pdf', b'%PDF-1.4', content_type='application/pdf',
            )),
            format='multipart',
        )
        self.assertEqual(res.status_code, 400)
        self.assertIn('unboxing_video', res.data)

    def test_both_undertakings_are_required(self):
        self.deliver()
        for field in ('goods_unused_confirmed', 'packaging_kept_confirmed'):
            with self.subTest(field=field):
                res = self.client.post(self.url(), self.payload(**{field: False}))
                self.assertEqual(res.status_code, 400)
                self.assertIn(field, res.data)
        self.assertFalse(ReturnRequest.objects.exists())

    def test_a_one_word_description_is_refused(self):
        self.deliver()
        res = self.client.post(self.url(), self.payload(details='damaged'))
        self.assertEqual(res.status_code, 400)
        self.assertIn('details', res.data)

    def test_at_least_one_item_must_be_selected(self):
        self.deliver()
        res = self.client.post(self.url(), self.payload(items=json.dumps([])))
        self.assertEqual(res.status_code, 400)
        self.assertIn('items', res.data)

    def test_an_item_from_another_order_cannot_be_claimed(self):
        self.deliver()
        foreign_order = Order.objects.create(
            user=self.buyer, status=Order.Status.DELIVERED, total_amount=Decimal('700.00'),
        )
        foreign_item = OrderItem.objects.create(
            order=foreign_order, variation=self.variation, quantity=1, price=Decimal('700.00'),
        )
        res = self.client.post(self.url(), self.payload(
            items=json.dumps([{'order_item': foreign_item.id, 'quantity': 1}]),
        ))
        self.assertEqual(res.status_code, 400)
        self.assertIn('items', res.data)

    def test_claiming_more_pieces_than_were_ordered_is_refused(self):
        self.deliver()
        res = self.client.post(self.url(), self.payload(
            items=json.dumps([{'order_item': self.item_b.id, 'quantity': self.item_b.quantity + 1}]),
        ))
        self.assertEqual(res.status_code, 400)
        self.assertIn('items', res.data)

    def test_the_same_item_cannot_be_listed_twice(self):
        self.deliver()
        res = self.client.post(self.url(), self.payload(items=json.dumps([
            {'order_item': self.item_a.id, 'quantity': 1},
            {'order_item': self.item_a.id, 'quantity': 2},
        ])))
        self.assertEqual(res.status_code, 400)
        self.assertIn('items', res.data)

    def test_a_malformed_items_payload_is_a_validation_error_not_a_crash(self):
        self.deliver()
        for bad in ('not json', json.dumps(['nope']), json.dumps([{'quantity': 2}])):
            with self.subTest(payload=bad):
                res = self.client.post(self.url(), self.payload(items=bad))
                self.assertEqual(res.status_code, 400)

    def test_an_ineligible_reason_cannot_be_submitted(self):
        self.deliver()
        res = self.client.post(self.url(), self.payload(reason='CHANGED_MIND'))
        self.assertEqual(res.status_code, 400)
        self.assertIn('reason', res.data)

    def test_multiple_lines_are_all_recorded(self):
        self.deliver()
        res = self.client.post(self.url(), self.payload(items=json.dumps([
            {'order_item': self.item_a.id, 'quantity': 3},
            {'order_item': self.item_b.id, 'quantity': 4},
        ])))
        self.assertEqual(res.status_code, 201, res.data)
        claim = ReturnRequest.objects.get(order=self.order)
        self.assertEqual(
            sorted(claim.items.values_list('order_item_id', 'quantity')),
            sorted([(self.item_a.id, 3), (self.item_b.id, 4)]),
        )


@patch('orders.views.send_return_request_emails', lambda claim: None)
class ClaimVisibilityTests(ReturnClaimTestCase):

    def test_order_history_exposes_the_claim_and_the_window(self):
        self.deliver()
        res = self.client.get('/api/orders/history/')
        self.assertEqual(res.status_code, 200)
        row = next(o for o in res.data if o['id'] == self.order.id)
        self.assertTrue(row['can_request_return'])
        self.assertIsNone(row['return_request'])
        self.assertIsNotNone(row['return_window_closes_at'])

        self.client.post(self.url(), self.payload())
        row = next(o for o in self.client.get('/api/orders/history/').data
                   if o['id'] == self.order.id)
        # Once filed, the button must give way to the claim's status.
        self.assertFalse(row['can_request_return'])
        self.assertEqual(row['return_request']['status'], 'SUBMITTED')

    def test_get_returns_the_filed_claim(self):
        self.deliver()
        self.client.post(self.url(), self.payload())
        res = self.client.get(self.url())
        self.assertEqual(res.status_code, 200)
        self.assertFalse(res.data['can_request_return'])
        self.assertEqual(res.data['return_request']['reason'], 'DAMAGED')
        self.assertEqual(len(res.data['return_request']['items']), 1)

    def test_the_buyer_sees_the_resolution_note_but_not_internal_notes(self):
        self.deliver()
        self.client.post(self.url(), self.payload())
        claim = ReturnRequest.objects.get(order=self.order)
        claim.status          = ReturnRequest.Status.APPROVED
        claim.resolution_note = 'Verified. Replacement set dispatched on 18 Dec.'
        claim.admin_notes     = 'Stock check: 6 pieces left in INDIGO.'
        claim.save()

        data = self.client.get(self.url()).data['return_request']
        self.assertEqual(data['resolution_note'], 'Verified. Replacement set dispatched on 18 Dec.')
        self.assertNotIn('admin_notes', data)

    def test_order_history_does_not_query_per_order_for_the_claim(self):
        # Every row asks "is there a claim?" twice — once for the status pill,
        # once for can_request_return. Unprefetched that is two queries an
        # order, so a buyer with a long history would pay for this feature on
        # every page load. Measured as growth rather than an absolute count, so
        # the assertion is about this feature and not about every other query
        # the endpoint happens to make today.
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        self.deliver()
        self.client.post(self.url(), self.payload())

        def count_queries():
            with CaptureQueriesContext(connection) as ctx:
                res = self.client.get('/api/orders/history/')
                self.assertEqual(res.status_code, 200)
            return len(ctx.captured_queries), len(res.data)

        before, rows_before = count_queries()

        for _ in range(5):
            extra = Order.objects.create(
                user=self.buyer, status=Order.Status.DELIVERED,
                total_amount=Decimal('700.00'),
            )
            OrderItem.objects.create(
                order=extra, variation=self.variation, quantity=1, price=Decimal('700.00'),
            )

        after, rows_after = count_queries()
        self.assertEqual(rows_before, 1)
        self.assertEqual(rows_after, 6)
        self.assertEqual(after, before, 'order history gained a query per order')

    def test_resolved_at_is_stamped_when_a_claim_closes(self):
        self.deliver()
        self.client.post(self.url(), self.payload())
        claim = ReturnRequest.objects.get(order=self.order)
        self.assertIsNone(claim.resolved_at)
        claim.status = ReturnRequest.Status.REJECTED
        claim.save()
        self.assertIsNotNone(claim.resolved_at)
