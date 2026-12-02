from rest_framework import serializers
from .models import (
    Category, Offer, Product, ProductVariation, ProductImage, VariationImage,
    ProductColorImage,
)


class SubCategorySerializer(serializers.ModelSerializer):
    class Meta:
        model  = Category
        fields = ['id', 'name', 'slug']


class CategorySerializer(serializers.ModelSerializer):
    subcategories = SubCategorySerializer(many=True, read_only=True)

    class Meta:
        model  = Category
        fields = ['id', 'name', 'slug', 'image', 'parent', 'subcategories',
                  # description feeds the category page's meta description;
                  # updated_at feeds <lastmod> in the build-time sitemap.
                  'description', 'content', 'faqs', 'updated_at']


class ProductImageSerializer(serializers.ModelSerializer):
    class Meta:
        model  = ProductImage
        fields = ['id', 'image', 'alt_text', 'order']


class VariationImageSerializer(serializers.ModelSerializer):
    class Meta:
        model  = VariationImage
        fields = ['id', 'image', 'alt_text', 'order']


class ProductColorImageSerializer(serializers.ModelSerializer):
    class Meta:
        model  = ProductColorImage
        fields = ['id', 'image', 'alt_text', 'order']


class ProductVariationSerializer(serializers.ModelSerializer):
    set_price         = serializers.DecimalField(source='b2b_price', max_digits=10, decimal_places=2, read_only=True)
    margin_percentage = serializers.SerializerMethodField()
    color_name        = serializers.SerializerMethodField()
    color_hex         = serializers.SerializerMethodField()
    gallery_images    = serializers.SerializerMethodField()
    pieces            = serializers.SerializerMethodField()

    size          = serializers.SerializerMethodField()
    size_display  = serializers.SerializerMethodField()
    set_breakdown = serializers.SerializerMethodField()
    # Per-colour video clips. Legacy gallery columns are ImageFields, so a
    # colourway's video lives only as a media-library attachment on this
    # variation. Empty for variations with no video, which is most of them.
    videos        = serializers.SerializerMethodField()

    class Meta:
        model  = ProductVariation
        fields = [
            'id', 'size', 'size_display', 'color', 'color_name', 'color_hex',
            'sku',
            'set_price',
            'b2b_price',
            'per_piece_price',
            'mrp',
            'mrp_per_piece',
            'pieces',
            'margin_percentage',
            'set_breakdown',
            'stock_quantity', 'is_available', 'image', 'gallery_images', 'videos',
        ]

    def get_videos(self, obj):
        """
        Video attachments on THIS variation (attachable_type 'variation'),
        serialized like the product's library_media so the storefront reads
        them the same way. The view batches these into context to avoid N+1;
        falls back to a direct query for callers that don't set it up (e.g.
        the admin create response, which serializes a handful of variations).
        """
        from medialib.presenters import serialize_attachment
        mapping = self.context.get('videos_by_variation')
        if mapping is not None:
            atts = mapping.get(obj.id, [])
        else:
            from medialib.models import MediaAttachment
            atts = (MediaAttachment.objects
                    .filter(attachable_type='variation', attachable_id=obj.id,
                            media__media_type='video',
                            media__deleted_at__isnull=True)
                    .select_related('media').order_by('sort_order', 'id'))
        return [serialize_attachment(a) for a in atts]

    def get_gallery_images(self, obj):
        """
        Images are shared per product+color, uploaded once via
        ProductColorImage. Falls back to this specific variation's own
        legacy VariationImage gallery for older data that predates that
        model (or if a variation has no color_palette set).
        """
        if obj.color_palette_id:
            # Prefer the parent product's prefetched color_images (catalog list
            # path) so we don't fire one ProductColorImage query per variation.
            # Falls back to a direct query when the product isn't prefetched
            # (e.g. admin create responses that serialize bare variations).
            product = obj._state.fields_cache.get('product')
            if product is not None and 'color_images' in getattr(product, '_prefetched_objects_cache', {}):
                color_images = sorted(
                    (ci for ci in product.color_images.all() if ci.color_id == obj.color_palette_id),
                    key=lambda ci: (ci.order, ci.id),
                )
            else:
                color_images = list(
                    ProductColorImage.objects.filter(
                        product_id=obj.product_id, color_id=obj.color_palette_id
                    ).order_by('order', 'id')
                )
            if color_images:
                return ProductColorImageSerializer(color_images, many=True, context=self.context).data
        return VariationImageSerializer(obj.gallery_images.all(), many=True, context=self.context).data

    def get_pieces(self, obj):
        return obj.pieces

    def get_size(self, obj):
        """Returns the size name string e.g. 'L TO 3XL'. Same as before."""
        return obj.size_set.name if obj.size_set else ''

    def get_size_display(self, obj):
        """Returns the same name — no separate display label needed anymore."""
        return obj.size_set.name if obj.size_set else ''

    def get_set_breakdown(self, obj):
        """Returns the breakdown string e.g. '1xL, 1xXL, 1x2XL, 1x3XL'."""
        return obj.size_breakdown.breakdown_string if obj.size_breakdown else ''

    def get_margin_percentage(self, obj):
        try:
            if obj.per_piece_price and obj.mrp_per_piece and obj.mrp_per_piece > 0:
                margin = ((obj.mrp_per_piece - obj.per_piece_price) / obj.mrp_per_piece) * 100
            elif obj.mrp and obj.mrp > 0:
                margin = ((obj.mrp - obj.b2b_price) / obj.mrp) * 100
            else:
                return 0
            return round(float(margin), 1)
        except Exception:
            return 0

    def get_color_name(self, obj):
        if obj.color_palette:
            return obj.color_palette.name
        return obj.color or ''

    def get_color_hex(self, obj):
        if obj.color_palette:
            return obj.color_palette.hex_code
        return '#CCCCCC'

    def to_representation(self, instance):
        data = super().to_representation(instance)
        request = self.context.get('request')
        user = request.user if request else None
        can_see_prices = (
            user and user.is_authenticated and
            (user.is_verified_b2b or user.is_agent or user.is_staff)
        )
        if not can_see_prices:
            for field in ('set_price', 'b2b_price', 'per_piece_price', 'mrp', 'mrp_per_piece', 'margin_percentage'):
                data[field] = None
        return data


class ProductSerializer(serializers.ModelSerializer):
    variations     = ProductVariationSerializer(many=True, read_only=True)
    category_name  = serializers.CharField(source='category.name', read_only=True)
    gallery_images = ProductImageSerializer(many=True, read_only=True)
    subcategories  = SubCategorySerializer(many=True, read_only=True)
    # Additive: shared media-library images for this product. Empty until the
    # Phase 5 migration runs, so existing clients keep working off `image` /
    # `gallery_images`. The view batches these into context to avoid N+1.
    library_media  = serializers.SerializerMethodField()
    # Fit, fabric, length and so on, grouped and ordered — the spec list above
    # the description on the product page. Empty for a product nobody has
    # tagged yet, which is every product until an admin opens it.
    attributes     = serializers.SerializerMethodField()

    class Meta:
        model  = Product
        fields = [
            'id', 'name', 'slug', 'description', 'fabric_details',
            'category', 'category_name', 'subcategories', 'is_active', 'moq',
            'image', 'created_at', 'variations', 'gallery_images', 'library_media',
            'attributes',
            # SEO overrides — blank means the storefront generates its own.
            # updated_at feeds <lastmod> in the build-time sitemap.
            'updated_at', 'meta_title', 'meta_description', 'og_image',
        ]

    def get_attributes(self, obj):
        return obj.grouped_attributes()

    def get_library_media(self, obj):
        from medialib.presenters import serialize_attachment
        mapping = self.context.get('media_by_product')
        if mapping is not None:
            atts = mapping.get(obj.id, [])
        else:
            from medialib.models import MediaAttachment
            atts = (MediaAttachment.objects
                    .filter(attachable_type='product', attachable_id=obj.id,
                            media__deleted_at__isnull=True)
                    .select_related('media').order_by('sort_order', 'id'))
        return [serialize_attachment(a) for a in atts]

class OfferSerializer(serializers.ModelSerializer):
    """
    What the storefront is told about a promotion.

    Every derived field is computed on the model, so the offers page, the
    offer's own page and a hero slide pointing at it all describe the same
    offer the same way. `coupon_code` comes back only while the coupon would
    actually be accepted — quoting a code that checkout then rejects is worse
    than quoting none.
    """

    discount_label = serializers.ReadOnlyField()
    coupon_code    = serializers.ReadOnlyField()
    # One COUNT per offer. Membership is a union of named products and
    # category branches, so it cannot be grouped into a single query across
    # offers — and the offers list is a handful of rows, not a catalogue.
    product_count  = serializers.ReadOnlyField()
    url            = serializers.CharField(source='get_absolute_url', read_only=True)
    coupon_terms   = serializers.SerializerMethodField()

    class Meta:
        model  = Offer
        fields = ['id', 'slug', 'title', 'headline', 'description', 'image',
                  'discount_label', 'coupon_code', 'coupon_terms',
                  'starts_at', 'ends_at', 'product_count', 'url']

    def get_coupon_terms(self, obj):
        """
        The coupon's own conditions, in the coupon's own numbers.

        Shown next to the code so the buyer meets the minimum order before
        checkout rather than at it. None when there is no usable code.
        """
        if not obj.coupon_code:
            return None
        coupon = obj.coupon
        return {
            'code':            coupon.code,
            'discount_type':   coupon.discount_type,
            'discount_value':  str(coupon.discount_value),
            'min_order_value': str(coupon.min_order_value),
            'valid_to':        coupon.valid_to,
        }
