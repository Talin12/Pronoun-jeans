import json

from rest_framework import serializers
from .models import (
    Cart, CartItem, Order, OrderItem, Commission, SampleOrder, Coupon,
    ReturnRequest, ReturnRequestItem, ReturnRequestPhoto,
)
from products.models import ProductVariation
from accounts.serializers import AddressSerializer
from core.utils.videos import MAX_VIDEO_BYTES


class ProductVariationBriefSerializer(serializers.ModelSerializer):
    product_name  = serializers.CharField(source='product.name', read_only=True)
    moq           = serializers.IntegerField(source='product.moq', read_only=True)
    color_name    = serializers.SerializerMethodField()
    color_hex     = serializers.SerializerMethodField()
    display_image = serializers.SerializerMethodField()
    size          = serializers.SerializerMethodField()
    set_breakdown = serializers.SerializerMethodField()

    class Meta:
        model  = ProductVariation
        fields = [
            'id', 'sku', 'size', 'set_breakdown',
            'color', 'color_name', 'color_hex',
            'b2b_price', 'stock_quantity', 'is_available',
            'product_name', 'moq',
            'display_image',
        ]

    def get_size(self, obj):
        return obj.size_set.name if obj.size_set_id and obj.size_set else ''

    def get_set_breakdown(self, obj):
        return obj.size_breakdown.breakdown_string if obj.size_breakdown_id and obj.size_breakdown else ''

    def get_color_name(self, obj):
        if obj.color_palette:
            return obj.color_palette.name
        return obj.color or ''

    def get_color_hex(self, obj):
        if obj.color_palette:
            return obj.color_palette.hex_code
        return '#CCCCCC'

    def get_display_image(self, obj):
        request = self.context.get('request')
        # Prefer variation's own image, fall back to product's main image
        img = obj.image or (obj.product.image if obj.product_id else None)
        if not img:
            return None
        url = img.url
        return request.build_absolute_uri(url) if request else url


class CartItemSerializer(serializers.ModelSerializer):
    variation    = ProductVariationBriefSerializer(read_only=True)
    variation_id = serializers.PrimaryKeyRelatedField(
        queryset=ProductVariation.objects.all(), source='variation', write_only=True
    )
    unavailable = serializers.SerializerMethodField()

    class Meta:
        model  = CartItem
        fields = ['id', 'variation', 'variation_id', 'quantity', 'unavailable']

    def get_unavailable(self, obj):
        return obj.variation_id is None

    def validate(self, data):
        variation = data.get('variation')
        quantity  = data.get('quantity')
        if variation and quantity and quantity > 0 and quantity < variation.product.moq:
            raise serializers.ValidationError(
                f"Quantity must be 0 or >= MOQ ({variation.product.moq}) for this product."
            )
        return data


class CartSerializer(serializers.ModelSerializer):
    items = CartItemSerializer(many=True, read_only=True)
    user  = serializers.StringRelatedField(read_only=True)

    class Meta:
        model  = Cart
        fields = ['id', 'user', 'items', 'created_at', 'updated_at']


class OrderItemSerializer(serializers.ModelSerializer):
    variation = ProductVariationBriefSerializer(read_only=True)

    class Meta:
        model  = OrderItem
        fields = ['id', 'variation', 'quantity', 'price']


class CouponSerializer(serializers.ModelSerializer):
    class Meta:
        model  = Coupon
        fields = ['id', 'code', 'discount_type', 'discount_value', 'min_order_value']


class OrderSerializer(serializers.ModelSerializer):
    items            = OrderItemSerializer(many=True, read_only=True)
    user             = serializers.StringRelatedField(read_only=True)
    shipping_address = AddressSerializer(read_only=True)
    billing_address  = AddressSerializer(read_only=True)
    coupon_code      = serializers.CharField(source='coupon.code', read_only=True, default=None)
    grand_total      = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)

    # Everything the dashboard needs to decide between a "Return or exchange"
    # button, a countdown, a closed-window note and an existing claim's status
    # — without a second request per order.
    can_request_return      = serializers.BooleanField(read_only=True)
    return_window_closes_at = serializers.DateTimeField(read_only=True)
    return_window_open      = serializers.BooleanField(read_only=True)
    return_request          = serializers.SerializerMethodField()

    class Meta:
        model  = Order
        fields = [
            'id', 'user', 'status', 'payment_method', 'payment_status', 'payment_plan',
            'total_amount', 'coupon_code', 'discount_amount', 'upi_discount', 'grand_total',
            'amount_paid', 'balance_due',
            'shipping_address', 'billing_address',
            'courier_name', 'tracking_number', 'tracking_url',
            'items', 'created_at',
            'delivered_at', 'can_request_return', 'return_window_open',
            'return_window_closes_at', 'return_request',
        ]

    def get_return_request(self, obj):
        claim = getattr(obj, 'return_request', None)
        if claim is None:
            return None
        return ReturnRequestBriefSerializer(claim, context=self.context).data


class OrderTrackingUpdateSerializer(serializers.ModelSerializer):
    class Meta:
        model  = Order
        fields = ['courier_name', 'tracking_number', 'tracking_url']


class CommissionSerializer(serializers.ModelSerializer):
    order_id      = serializers.IntegerField(source='order.id', read_only=True)
    order_total   = serializers.DecimalField(source='order.total_amount', max_digits=10, decimal_places=2, read_only=True)
    order_status  = serializers.CharField(source='order.status', read_only=True)
    order_date    = serializers.DateTimeField(source='order.created_at', read_only=True)
    buyer_email   = serializers.EmailField(source='order.user.email', read_only=True)
    buyer_company = serializers.CharField(source='order.user.company_name', read_only=True)
    agent_email   = serializers.EmailField(source='agent.email', read_only=True)

    class Meta:
        model  = Commission
        fields = [
            'id', 'agent_email',
            'order_id', 'order_total', 'order_status', 'order_date',
            'buyer_email', 'buyer_company',
            'commission_percentage', 'amount',
            'status', 'created_at', 'paid_at',
        ]


class SampleOrderSerializer(serializers.ModelSerializer):
    buyer_email   = serializers.EmailField(source='buyer.email', read_only=True)
    buyer_company = serializers.CharField(source='buyer.company_name', read_only=True)
    buyer_name    = serializers.SerializerMethodField()
    agent_email   = serializers.EmailField(source='agent.email', read_only=True)

    class Meta:
        model  = SampleOrder
        fields = [
            'id', 'design_number', 'rate', 'date', 'status',
            'buyer', 'buyer_email', 'buyer_company', 'buyer_name',
            'agent', 'agent_email', 'created_at',
        ]
        extra_kwargs = {
            'buyer': {'write_only': True},
            'agent': {'write_only': True, 'required': False},
        }

    def get_buyer_name(self, obj):
        return f"{obj.buyer.first_name} {obj.buyer.last_name}".strip() or obj.buyer.email


# ── Return / exchange claims ──────────────────────────────────────────────────

class ReturnRequestItemSerializer(serializers.ModelSerializer):
    variation   = ProductVariationBriefSerializer(source='order_item.variation', read_only=True)
    ordered_qty = serializers.IntegerField(source='order_item.quantity', read_only=True)

    class Meta:
        model  = ReturnRequestItem
        fields = ['id', 'order_item', 'variation', 'ordered_qty', 'quantity']


class ReturnRequestPhotoSerializer(serializers.ModelSerializer):
    image = serializers.SerializerMethodField()

    class Meta:
        model  = ReturnRequestPhoto
        fields = ['id', 'image', 'uploaded_at']

    def get_image(self, obj):
        if not obj.image:
            return None
        request = self.context.get('request')
        return request.build_absolute_uri(obj.image.url) if request else obj.image.url


class ReturnRequestBriefSerializer(serializers.ModelSerializer):
    """The slice an order list needs: enough for a status pill and a link."""

    reason_display = serializers.CharField(source='get_reason_display', read_only=True)
    status_display = serializers.CharField(source='get_status_display', read_only=True)

    class Meta:
        model  = ReturnRequest
        fields = [
            'id', 'reason', 'reason_display', 'status', 'status_display',
            'resolution_note', 'created_at', 'updated_at',
        ]


class ReturnRequestSerializer(serializers.ModelSerializer):
    """The whole claim, for the claim page once it has been filed."""

    items          = ReturnRequestItemSerializer(many=True, read_only=True)
    photos         = ReturnRequestPhotoSerializer(many=True, read_only=True)
    reason_display = serializers.CharField(source='get_reason_display', read_only=True)
    status_display = serializers.CharField(source='get_status_display', read_only=True)
    unboxing_video = serializers.SerializerMethodField()

    class Meta:
        model  = ReturnRequest
        fields = [
            'id', 'order', 'reason', 'reason_display', 'details', 'contact_phone',
            'unboxing_video', 'unboxing_video_url',
            'goods_unused_confirmed', 'packaging_kept_confirmed',
            'status', 'status_display', 'resolution_note',
            'items', 'photos',
            'created_at', 'updated_at', 'resolved_at',
        ]

    def get_unboxing_video(self, obj):
        if not obj.unboxing_video:
            return None
        request = self.context.get('request')
        return request.build_absolute_uri(obj.unboxing_video.url) if request else obj.unboxing_video.url


class ReturnRequestCreateSerializer(serializers.ModelSerializer):
    """Writes a claim against the order held in context['order'].

    Multipart, because of the video and the photos — so `items` arrives as a
    JSON string rather than nested form keys, and the photo files are read off
    request.FILES by the view.
    """

    MIN_DETAIL_CHARS = 20

    items = serializers.JSONField(
        write_only=True,
        help_text='[{"order_item": <id>, "quantity": <pieces>}, ...]',
    )

    class Meta:
        model  = ReturnRequest
        fields = [
            'reason', 'details', 'contact_phone',
            'unboxing_video', 'unboxing_video_url',
            'goods_unused_confirmed', 'packaging_kept_confirmed',
            'items',
        ]

    def to_internal_value(self, data):
        # A multipart body carries `items` as text, and a QueryDict returns
        # only the last value for a repeated key — so flatten it and decode
        # the JSON here, letting validate_items report anything malformed.
        if hasattr(data, 'dict'):
            data = data.dict()
        raw = data.get('items')
        if isinstance(raw, str):
            try:
                data = {**data, 'items': json.loads(raw)}
            except (ValueError, TypeError):
                raise serializers.ValidationError({
                    'items': 'Could not read the selected items.',
                })
        return super().to_internal_value(data)

    def validate_details(self, value):
        value = (value or '').strip()
        if len(value) < self.MIN_DETAIL_CHARS:
            raise serializers.ValidationError(
                f'Please describe the problem in at least {self.MIN_DETAIL_CHARS} characters: '
                'what is damaged, or what arrived instead of what you ordered.'
            )
        return value

    def validate_items(self, value):
        order = self.context['order']
        if not isinstance(value, list) or not value:
            raise serializers.ValidationError('Select at least one item from the order.')

        ordered = {item.id: item for item in order.items.all()}
        seen    = set()
        cleaned = []
        for row in value:
            if not isinstance(row, dict):
                raise serializers.ValidationError('Each selected item needs an order line and a quantity.')
            try:
                item_id = int(row.get('order_item'))
                qty     = int(row.get('quantity'))
            except (TypeError, ValueError):
                raise serializers.ValidationError('Each selected item needs an order line and a quantity.')

            order_item = ordered.get(item_id)
            if order_item is None:
                raise serializers.ValidationError(f'Item {item_id} is not part of order #{order.id}.')
            if item_id in seen:
                raise serializers.ValidationError('The same item was selected twice.')
            if qty < 1:
                raise serializers.ValidationError('Claimed quantity must be at least 1.')
            if qty > order_item.quantity:
                raise serializers.ValidationError(
                    f'You ordered {order_item.quantity} of that item, so you cannot claim {qty}.'
                )
            seen.add(item_id)
            cleaned.append({'order_item': order_item, 'quantity': qty})
        return cleaned

    def validate(self, attrs):
        errors = {}

        # The compulsory parcel-opening video: file or link, but one of them.
        if not attrs.get('unboxing_video') and not (attrs.get('unboxing_video_url') or '').strip():
            errors['unboxing_video'] = (
                'A continuous parcel-opening video is compulsory for every claim. '
                f'Upload it (up to {MAX_VIDEO_BYTES // (1024 * 1024)} MB) or paste a link to it.'
            )

        if not attrs.get('goods_unused_confirmed'):
            errors['goods_unused_confirmed'] = (
                'An exchange is only possible for goods that are unused, unwashed and unaltered.'
            )
        if not attrs.get('packaging_kept_confirmed'):
            errors['packaging_kept_confirmed'] = (
                'Please keep the original packaging, labels and invoice until the claim is resolved.'
            )

        if errors:
            raise serializers.ValidationError(errors)
        return attrs

    def create(self, validated_data):
        lines  = validated_data.pop('items')
        photos = self.context.get('photos') or []
        order  = self.context['order']

        claim = ReturnRequest.objects.create(
            order     = order,
            raised_by = self.context['request'].user,
            **validated_data,
        )
        ReturnRequestItem.objects.bulk_create([
            ReturnRequestItem(
                return_request = claim,
                order_item     = line['order_item'],
                quantity       = line['quantity'],
            )
            for line in lines
        ])
        for photo in photos:
            ReturnRequestPhoto.objects.create(return_request=claim, image=photo)
        return claim
