from django.db import models
from django.conf import settings
from django.utils import timezone

from core.utils.images import CompressedImageField
from core.utils.videos import validate_unboxing_video
from core.storage import TimeoutVideoCloudinaryStorage
from . import return_window


class Coupon(models.Model):
    class DiscountType(models.TextChoices):
        PERCENTAGE   = 'percentage',   'Percentage'
        FIXED_AMOUNT = 'fixed_amount', 'Fixed Amount'

    code            = models.CharField(max_length=50, unique=True, db_index=True)
    discount_type   = models.CharField(max_length=20, choices=DiscountType.choices, default=DiscountType.PERCENTAGE)
    discount_value  = models.DecimalField(max_digits=10, decimal_places=2)
    min_order_value = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    is_active       = models.BooleanField(default=True)
    valid_from      = models.DateTimeField()
    valid_to        = models.DateTimeField()
    created_at      = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.code} ({self.get_discount_type_display()} — {self.discount_value})"

    def is_valid(self):
        now = timezone.now()
        return self.is_active and self.valid_from <= now <= self.valid_to

    def calculate_discount(self, cart_total):
        from decimal import Decimal
        if self.discount_type == self.DiscountType.PERCENTAGE:
            discount = (Decimal(str(self.discount_value)) / Decimal('100')) * cart_total
        else:
            discount = Decimal(str(self.discount_value))
        return min(discount, cart_total).quantize(Decimal('0.01'))


class Cart(models.Model):
    user       = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='cart')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Cart({self.user.email})"


class CartItem(models.Model):
    cart      = models.ForeignKey(Cart, on_delete=models.CASCADE, related_name='items')
    variation = models.ForeignKey(
        'products.ProductVariation',
        on_delete=models.SET_NULL,
        null=True, blank=True,
    )
    quantity  = models.PositiveIntegerField(default=0)

    class Meta:
        unique_together = ('cart', 'variation')

    def __str__(self):
        sku = self.variation.sku if self.variation_id else '[removed]'
        return f"{sku} x{self.quantity}"


class Order(models.Model):

    class Status(models.TextChoices):
        PENDING_VERIFICATION = 'PENDING_VERIFICATION', 'Pending Verification'
        PENDING              = 'PENDING',   'Pending'
        APPROVED             = 'APPROVED',  'Approved'
        SHIPPED              = 'SHIPPED',   'Shipped'
        DELIVERED            = 'DELIVERED', 'Delivered'
        CANCELLED            = 'CANCELLED', 'Cancelled'

    class PaymentMethod(models.TextChoices):
        RAZORPAY   = 'razorpay',   'Razorpay'
        DIRECT_UPI = 'direct_upi', 'Direct UPI'

    class PaymentStatus(models.TextChoices):
        PENDING = 'pending', 'Pending'
        PAID    = 'paid',    'Paid'
        PARTIAL = 'partial', 'Partial'
        FAILED  = 'failed',  'Failed'

    class PaymentPlan(models.TextChoices):
        ADVANCE = 'advance', '10% Advance'
        FULL    = 'full',    'Full Payment (1% off)'

    class PaymentProofType(models.TextChoices):
        UTR        = 'utr',        'UTR Number'
        SCREENSHOT = 'screenshot', 'Payment Screenshot'
        NONE       = 'none',       'No Proof (Manual Verification)'

    user             = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='orders')
    shipping_address = models.ForeignKey('accounts.Address', null=True, blank=True, on_delete=models.SET_NULL, related_name='shipping_orders')
    billing_address  = models.ForeignKey('accounts.Address', null=True, blank=True, on_delete=models.SET_NULL, related_name='billing_orders')
    status           = models.CharField(max_length=30, choices=Status.choices, default=Status.PENDING)
    payment_method   = models.CharField(max_length=20, choices=PaymentMethod.choices, default=PaymentMethod.DIRECT_UPI)
    payment_status   = models.CharField(max_length=20, choices=PaymentStatus.choices, default=PaymentStatus.PENDING)
    total_amount     = models.DecimalField(max_digits=10, decimal_places=2)

    coupon          = models.ForeignKey(Coupon, null=True, blank=True, on_delete=models.SET_NULL, related_name='orders')
    discount_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)

    payment_plan      = models.CharField(max_length=10, choices=PaymentPlan.choices, null=True, blank=True)
    upi_discount      = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    amount_paid       = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    balance_due       = models.DecimalField(max_digits=10, decimal_places=2, default=0)

    # Payment proof fields
    payment_proof_type  = models.CharField(
        max_length=15,
        choices=PaymentProofType.choices,
        default=PaymentProofType.NONE,
        help_text='What proof of payment the buyer submitted.',
    )
    utr_number          = models.CharField(max_length=50, null=True, blank=True,
                                           help_text='UPI Transaction Reference ID provided by buyer')
    payment_screenshot  = CompressedImageField(
        upload_to='payment_receipts/',
        null=True, blank=True,
        help_text='Screenshot of payment success screen uploaded by buyer',
    )
    payment_verified    = models.BooleanField(default=False,
                                              help_text='Admin toggles this after confirming payment in bank')

    # Razorpay
    razorpay_order_id   = models.CharField(max_length=100, null=True, blank=True)
    razorpay_payment_id = models.CharField(max_length=100, null=True, blank=True)
    razorpay_signature  = models.CharField(max_length=255, null=True, blank=True)

    # Tracking
    courier_name    = models.CharField(max_length=100, null=True, blank=True)
    tracking_number = models.CharField(max_length=100, null=True, blank=True)
    tracking_url    = models.URLField(null=True, blank=True)

    # Stamped the first time the order reaches DELIVERED (see save()). The
    # two-calendar-day return window is counted from this, so it is a stored
    # field and not read off the live courier feed: a buyer's right to claim
    # cannot depend on whether Bigship's API answers today.
    delivered_at    = models.DateTimeField(
        null=True, blank=True,
        help_text='When the order was marked delivered. Starts the return claim window.',
    )

    # OOBO
    placed_by_agent = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True, blank=True,
        on_delete=models.SET_NULL,
        related_name='orders_placed_on_behalf',
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    @property
    def grand_total(self):
        from decimal import Decimal
        subtotal  = max(self.total_amount - Decimal(str(self.discount_amount)), Decimal('0'))
        after_upi = max(subtotal - Decimal(str(self.upi_discount)), Decimal('0'))
        SHIPPING_FEE            = Decimal('300.00')
        FREE_SHIPPING_THRESHOLD = Decimal('15000.00')
        shipping = SHIPPING_FEE if after_upi < FREE_SHIPPING_THRESHOLD else Decimal('0.00')
        return after_upi + shipping

    # ── Return / exchange claim window ──────────────────────────────────────

    @property
    def return_window_closes_at(self):
        """Last instant a claim can be filed, or None if undelivered."""
        return return_window.closes_at(self.delivered_at)

    @property
    def return_window_open(self):
        return (
            self.status == self.Status.DELIVERED
            and return_window.is_open(self.delivered_at)
        )

    @property
    def return_window_hours_left(self):
        if self.status != self.Status.DELIVERED:
            return 0
        return return_window.hours_left(self.delivered_at)

    @property
    def can_request_return(self):
        """True when the buyer may still open a claim on this order."""
        if not self.return_window_open:
            return False
        # OneToOne: one claim per order. A filed claim is followed up by our
        # team, not replaced by a second form submission.
        return not hasattr(self, 'return_request')

    def save(self, *args, **kwargs):
        if self.payment_verified and self.status == self.Status.PENDING_VERIFICATION:
            self.status         = self.Status.APPROVED
            self.payment_status = self.PaymentStatus.PAID if self.balance_due == 0 else self.PaymentStatus.PARTIAL
        # Stamp on the first transition into DELIVERED only. Never re-stamped
        # and never auto-cleared: moving an order back to SHIPPED and forward
        # again must not hand the buyer a fresh window, and a staff member who
        # really needs to reopen one can clear the field in the admin.
        if self.status == self.Status.DELIVERED and self.delivered_at is None:
            self.delivered_at = timezone.now()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"Order#{self.pk} — {self.user.email} [{self.status}]"


class OrderItem(models.Model):
    order     = models.ForeignKey(Order, on_delete=models.CASCADE, related_name='items')
    variation = models.ForeignKey('products.ProductVariation', on_delete=models.SET_NULL, null=True, blank=True)
    quantity  = models.PositiveIntegerField()
    price     = models.DecimalField(max_digits=10, decimal_places=2)

    def __str__(self):
        return f"{self.variation.sku} x{self.quantity} @ {self.price}"


class Commission(models.Model):
    class Status(models.TextChoices):
        PENDING = 'Pending', 'Pending'
        PAID    = 'Paid',    'Paid'

    agent                 = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='commissions',
        limit_choices_to={'is_agent': True},
    )
    order                 = models.OneToOneField(
        Order,
        on_delete=models.CASCADE,
        related_name='commission',
        null=True, blank=True,
    )
    commission_percentage = models.DecimalField(max_digits=5, decimal_places=2)
    amount                = models.DecimalField(max_digits=10, decimal_places=2)
    status                = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    created_at            = models.DateTimeField(auto_now_add=True)
    paid_at               = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        if self.order:
            return f"Commission — {self.agent.email} | Order#{self.order.pk} | ₹{self.amount} [{self.status}]"
        return f"Bonus Commission — {self.agent.email} | ₹{self.amount} [{self.status}]"


class SampleOrder(models.Model):
    class Status(models.TextChoices):
        PENDING    = 'PENDING',    'Pending'
        CONFIRMED  = 'CONFIRMED',  'Confirmed'
        DISPATCHED = 'DISPATCHED', 'Dispatched'
        COMPLETED  = 'COMPLETED',  'Completed'
        CANCELLED  = 'CANCELLED',  'Cancelled'

    design_number = models.CharField(max_length=100)
    rate          = models.DecimalField(max_digits=10, decimal_places=2)
    date          = models.DateField()
    status        = models.CharField(max_length=15, choices=Status.choices, default=Status.PENDING)
    buyer         = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='sample_orders',
    )
    agent         = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='agent_sample_orders',
        limit_choices_to={'is_agent': True},
    )
    created_at    = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-date']

    def __str__(self):
        return f"Sample D.No.{self.design_number} — {self.buyer.email} | ₹{self.rate}"

# ── Return / exchange claims ──────────────────────────────────────────────────

class ReturnRequest(models.Model):
    """A buyer's damaged-goods or wrong-goods claim against one delivered order.

    Mirrors the published Refund, Return, Exchange & Cancellation Policy:
    only the two eligible cases are offerable, the parcel-opening video is
    compulsory, and the remedy is an exchange rather than a cash refund. The
    form is a second channel alongside the email and phone route the policy
    names — not a different policy.
    """

    class Reason(models.TextChoices):
        # Exactly the policy's "Eligible Cases". Change-of-mind, wrong size
        # chosen by the buyer and unsold stock are non-eligible and are
        # deliberately absent rather than offered and then refused.
        DAMAGED     = 'DAMAGED',     'Damaged goods — received in damaged condition'
        WRONG_GOODS = 'WRONG_GOODS', 'Wrong goods — does not match the confirmed order'

    class Status(models.TextChoices):
        SUBMITTED    = 'SUBMITTED',    'Submitted'
        UNDER_REVIEW = 'UNDER_REVIEW', 'Under Review'
        APPROVED     = 'APPROVED',     'Approved — exchange arranged'
        REJECTED     = 'REJECTED',     'Rejected'
        RESOLVED     = 'RESOLVED',     'Resolved — exchange completed'

    OPEN_STATUSES = (Status.SUBMITTED, Status.UNDER_REVIEW, Status.APPROVED)

    order        = models.OneToOneField(
        Order,
        on_delete=models.CASCADE,
        related_name='return_request',
    )
    raised_by    = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True, blank=True,
        on_delete=models.SET_NULL,
        related_name='return_requests',
        help_text='Who filed it — the buyer, or the agent acting for them.',
    )
    reason       = models.CharField(max_length=20, choices=Reason.choices)
    details      = models.TextField(
        help_text="The buyer's description of the damage or the discrepancy.",
    )
    contact_phone = models.CharField(
        max_length=20, blank=True,
        help_text='Number to reach the buyer on about this claim.',
    )

    # Evidence. The policy makes a continuous parcel-opening video compulsory,
    # so one of these two must be filled — enforced in clean() and in the
    # serializer, since a 64 MB cap (core.utils.videos) cannot hold every
    # buyer's clip and a share link has to remain acceptable.
    unboxing_video     = models.FileField(
        upload_to='return_claims/videos/',
        storage=TimeoutVideoCloudinaryStorage,
        validators=[validate_unboxing_video],
        null=True, blank=True,
        help_text='Continuous parcel-opening video, max 64 MB.',
    )
    unboxing_video_url = models.URLField(
        blank=True,
        help_text='Link to the parcel-opening video (Drive, WeTransfer, YouTube) '
                  'when the file is too large to upload.',
    )

    # The two undertakings the Exchange-Only Policy conditions an exchange on.
    goods_unused_confirmed   = models.BooleanField(
        default=False,
        help_text='Buyer confirmed the goods are unused, unwashed and unaltered.',
    )
    packaging_kept_confirmed = models.BooleanField(
        default=False,
        help_text='Buyer confirmed the original packaging, labels and invoice are kept.',
    )

    status      = models.CharField(max_length=15, choices=Status.choices, default=Status.SUBMITTED)
    admin_notes = models.TextField(
        blank=True,
        help_text='Internal — verification notes, stock check, courier instructions.',
    )
    resolution_note = models.TextField(
        blank=True,
        help_text='Shown to the buyer alongside the claim status.',
    )

    created_at  = models.DateTimeField(auto_now_add=True)
    updated_at  = models.DateTimeField(auto_now=True)
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering            = ['-created_at']
        verbose_name        = 'Return / exchange claim'
        verbose_name_plural = 'Return / exchange claims'

    def __str__(self):
        return f"Claim on Order#{self.order_id} — {self.get_reason_display()} [{self.status}]"

    @property
    def has_video_evidence(self):
        return bool(self.unboxing_video) or bool(self.unboxing_video_url)

    @property
    def is_open(self):
        return self.status in self.OPEN_STATUSES

    def clean(self):
        from django.core.exceptions import ValidationError
        if not self.has_video_evidence:
            raise ValidationError({
                'unboxing_video': 'A parcel-opening video is compulsory — upload the '
                                  'file or give a link to it.',
            })

    def save(self, *args, **kwargs):
        if self.status in (self.Status.REJECTED, self.Status.RESOLVED) and self.resolved_at is None:
            self.resolved_at = timezone.now()
        super().save(*args, **kwargs)


class ReturnRequestItem(models.Model):
    """Which lines of the order the claim is about, and how many pieces."""

    return_request = models.ForeignKey(
        ReturnRequest,
        on_delete=models.CASCADE,
        related_name='items',
    )
    order_item     = models.ForeignKey(
        OrderItem,
        on_delete=models.CASCADE,
        related_name='return_claim_lines',
    )
    quantity       = models.PositiveIntegerField(
        help_text='Pieces affected — at most the quantity ordered on this line.',
    )

    class Meta:
        unique_together = ('return_request', 'order_item')

    def __str__(self):
        sku = self.order_item.variation.sku if self.order_item.variation_id else '[removed]'
        return f"{sku} ×{self.quantity}"


class ReturnRequestPhoto(models.Model):
    """Supporting stills. The policy warns photos alone may not suffice, so
    these supplement the video rather than stand in for it."""

    return_request = models.ForeignKey(
        ReturnRequest,
        on_delete=models.CASCADE,
        related_name='photos',
    )
    image          = CompressedImageField(upload_to='return_claims/photos/')
    uploaded_at    = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Photo for claim on Order#{self.return_request.order_id}"
