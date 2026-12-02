from django.contrib import admin
from django.utils import timezone
from django.utils.html import format_html, format_html_join
from .models import (
    Cart, CartItem, Order, OrderItem, Commission, SampleOrder, Coupon,
    ReturnRequest, ReturnRequestItem, ReturnRequestPhoto,
)


class CartItemInline(admin.TabularInline):
    model               = CartItem
    extra               = 0
    fields              = ['variation', 'quantity']
    # type-to-search instead of a <select> of every variation per row
    autocomplete_fields = ['variation']


class OrderItemInline(admin.TabularInline):
    model               = OrderItem
    extra               = 0
    fields              = ['variation', 'quantity', 'price']
    readonly_fields     = ['price']
    autocomplete_fields = ['variation']

    def get_queryset(self, request):
        return super().get_queryset(request).select_related('variation__product')


@admin.register(Coupon)
class CouponAdmin(admin.ModelAdmin):
    list_display  = ['code', 'discount_type', 'discount_value', 'min_order_value', 'is_active', 'valid_from', 'valid_to']
    list_filter   = ['is_active', 'discount_type']
    search_fields = ['code']
    ordering      = ['-valid_to']
    list_editable = ['is_active']
    fieldsets = (
        ('Coupon Details', {
            'fields': ('code', 'discount_type', 'discount_value', 'min_order_value', 'is_active'),
        }),
        ('Validity', {
            'fields': ('valid_from', 'valid_to'),
        }),
    )


@admin.register(Cart)
class CartAdmin(admin.ModelAdmin):
    list_display        = ['user', 'created_at', 'updated_at']
    list_select_related = ['user']
    inlines             = [CartItemInline]


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display        = ['id', 'user', 'placed_by_agent', 'status', 'total_amount', 'discount_amount', 'coupon', 'courier_name', 'tracking_number', 'created_at']
    list_select_related = ['user', 'placed_by_agent', 'coupon']
    autocomplete_fields = ['user', 'placed_by_agent', 'coupon', 'shipping_address', 'billing_address']
    list_filter         = ['status', 'payment_method', 'payment_status']
    search_fields       = ['user__email', 'tracking_number', 'courier_name']
    readonly_fields     = ['total_amount', 'discount_amount', 'created_at', 'updated_at',
                           'return_window_closes']
    inlines             = [OrderItemInline]

    @admin.display(description='Claim window closes')
    def return_window_closes(self, obj):
        closes = obj.return_window_closes_at
        if closes is None:
            return 'Not delivered yet'
        return f"{timezone.localtime(closes):%d %b %Y, %H:%M} " + (
            '(open)' if obj.return_window_open else '(closed)'
        )

    fieldsets = (
        ('Order Info', {
            'fields': ('user', 'placed_by_agent', 'status', 'payment_method', 'payment_status', 'total_amount'),
        }),
        ('Discount', {
            'fields': ('coupon', 'discount_amount'),
        }),
        ('Addresses', {
            'fields': ('shipping_address', 'billing_address'),
        }),
        ('Tracking Information', {
            'fields': ('courier_name', 'tracking_number', 'tracking_url'),
            'description': 'Fill these in once the order has been dispatched.',
        }),
        ('Delivery & return window', {
            'fields': ('delivered_at', 'return_window_closes',),
            'description': 'delivered_at is stamped automatically the first time the status '
                           'becomes Delivered, and it starts the buyer’s claim window. '
                           'Clear it only to deliberately reopen that window.',
        }),
        ('Timestamps', {
            'fields': ('created_at', 'updated_at'),
            'classes': ('collapse',),
        }),
    )


@admin.action(description='Mark selected commissions as Paid')
def mark_as_paid(modeladmin, request, queryset):
    queryset.update(status=Commission.Status.PAID, paid_at=timezone.now())


@admin.register(Commission)
class CommissionAdmin(admin.ModelAdmin):
    list_display        = ['id', 'agent', 'order', 'is_bonus', 'buyer', 'amount', 'commission_percentage', 'status', 'created_at', 'paid_at']
    # order__user powers the buyer() column without a per-row lookup
    list_select_related = ['agent', 'order', 'order__user']
    autocomplete_fields = ['agent', 'order']
    list_filter         = ['status', 'agent']
    search_fields       = ['agent__email', 'order__id', 'order__user__email']
    readonly_fields     = ['created_at', 'amount', 'commission_percentage']
    actions             = [mark_as_paid]
    ordering            = ['-created_at']

    def buyer(self, obj):
        return obj.order.user.email if obj.order else '—'
    buyer.short_description = 'Buyer'
    buyer.admin_order_field = 'order__user__email'

    def is_bonus(self, obj):
        return obj.order is None
    is_bonus.boolean = True
    is_bonus.short_description = 'Bonus?'


@admin.register(SampleOrder)
class SampleOrderAdmin(admin.ModelAdmin):
    list_display        = ['design_number', 'buyer', 'agent', 'rate', 'date', 'status', 'created_at']
    list_select_related = ['buyer', 'agent']
    autocomplete_fields = ['buyer', 'agent']
    list_filter         = ['status', 'agent', 'date']
    list_editable       = ['status']
    search_fields       = ['design_number', 'buyer__email', 'agent__email']
    ordering            = ['-date']


class ReturnRequestItemInline(admin.TabularInline):
    model           = ReturnRequestItem
    extra           = 0
    fields          = ['order_item', 'quantity']
    readonly_fields = ['order_item', 'quantity']
    can_delete      = False

    def has_add_permission(self, request, obj):
        return False

    def get_queryset(self, request):
        return super().get_queryset(request).select_related('order_item__variation__product')


class ReturnRequestPhotoInline(admin.TabularInline):
    model           = ReturnRequestPhoto
    extra           = 0
    fields          = ['image', 'preview', 'uploaded_at']
    readonly_fields = ['image', 'preview', 'uploaded_at']
    can_delete      = False

    def has_add_permission(self, request, obj):
        return False

    @admin.display(description='Preview')
    def preview(self, obj):
        if not obj.image:
            return '—'
        return format_html(
            '<a href="{0}" target="_blank" rel="noopener">'
            '<img src="{0}" style="max-height:90px;border-radius:4px;"></a>',
            obj.image.url,
        )


@admin.register(ReturnRequest)
class ReturnRequestAdmin(admin.ModelAdmin):
    list_display        = ['id', 'order', 'buyer', 'reason', 'status', 'video_ok', 'filed_within_window', 'created_at']
    list_select_related = ['order', 'order__user', 'raised_by']
    autocomplete_fields = ['order', 'raised_by']
    list_filter         = ['status', 'reason', 'created_at']
    search_fields       = ['order__id', 'order__user__email', 'details', 'contact_phone']
    readonly_fields     = [
        'order', 'raised_by', 'reason', 'details', 'contact_phone',
        'unboxing_video', 'unboxing_video_url', 'video_links',
        'goods_unused_confirmed', 'packaging_kept_confirmed',
        'created_at', 'updated_at', 'resolved_at', 'filed_within_window',
    ]
    inlines  = [ReturnRequestItemInline, ReturnRequestPhotoInline]
    ordering = ['-created_at']

    fieldsets = (
        ('Claim', {
            'fields': ('order', 'raised_by', 'reason', 'details', 'contact_phone', 'filed_within_window'),
            'description': 'Everything here is the buyer’s submission and is kept read-only: '
                           'a claim is evidence, so edit the status and notes below instead.',
        }),
        ('Evidence', {
            'fields': ('video_links', 'unboxing_video', 'unboxing_video_url',
                       'goods_unused_confirmed', 'packaging_kept_confirmed'),
            'description': 'The parcel-opening video is compulsory under the Refund Policy. '
                           'Verify it before approving an exchange.',
        }),
        ('Decision', {
            'fields': ('status', 'resolution_note', 'admin_notes'),
            'description': 'The buyer sees the status and the resolution note. '
                           'Internal notes stay here.',
        }),
        ('Timestamps', {
            'fields': ('created_at', 'updated_at', 'resolved_at'),
            'classes': ('collapse',),
        }),
    )

    @admin.display(description='Buyer', ordering='order__user__email')
    def buyer(self, obj):
        return obj.order.user.email if obj.order.user_id else '—'

    @admin.display(description='Video', boolean=True)
    def video_ok(self, obj):
        return obj.has_video_evidence

    @admin.display(description='Within window', boolean=True)
    def filed_within_window(self, obj):
        """Was the claim filed inside the policy window? A claim can only be
        created inside it via the API, so a False here means it was entered by
        hand — worth seeing before approving an exchange on it."""
        closes = obj.order.return_window_closes_at
        if closes is None:
            return False
        return obj.created_at < closes

    @admin.display(description='Open the video')
    def video_links(self, obj):
        parts = []
        if obj.unboxing_video:
            parts.append(
                format_html('<a href="{}" target="_blank" rel="noopener">Uploaded video</a>', obj.unboxing_video.url)
            )
        if obj.unboxing_video_url:
            parts.append(
                format_html('<a href="{}" target="_blank" rel="noopener">Buyer’s link</a>', obj.unboxing_video_url)
            )
        if not parts:
            return format_html('<span style="color:#c62828;">No video supplied</span>')
        return format_html_join(format_html(' &nbsp;&bull;&nbsp; '), '{}', ((p,) for p in parts))

    def has_add_permission(self, request):
        # Claims are filed by buyers through the dashboard form, which is what
        # enforces the delivered-status and two-day checks. Adding one here
        # would bypass both silently.
        return False
