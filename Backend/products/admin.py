from django import forms
from django.contrib import admin, messages
from django.contrib.admin import AdminSite
from django.db.models import Count
from django.http import HttpResponseRedirect
from django.urls import reverse
from django.utils.text import slugify

from core.utils.images import thumbnail_url
from .models import (
    Attribute, AttributeOption,
    Category, Product, ProductImage, ProductVariation, VariationImage,
    Color, HeroSlide, Offer, SizeSet, SizeSetBreakdown, ProductColorImage,
)


def _unique_slug(base_slug):
    slug    = base_slug
    counter = 2
    while Product.objects.filter(slug=slug).exists():
        slug = f"{base_slug}-{counter}"
        counter += 1
    return slug


def _unique_sku(base_sku):
    sku     = base_sku
    counter = 2
    while ProductVariation.objects.filter(sku=sku).exists():
        sku = f"{base_sku}-{counter}"
        counter += 1
    return sku


# ── Offers ────────────────────────────────────────────────────────────────────

@admin.register(Offer)
class OfferAdmin(admin.ModelAdmin):
    list_display  = ['title', 'status_display', 'covers', 'coupon', 'starts_at', 'ends_at', 'order']
    list_editable = ['order']
    list_filter   = ['is_active']
    search_fields = ['title', 'slug', 'headline']
    prepopulated_fields = {'slug': ('title',)}
    filter_horizontal   = ['categories', 'products']
    autocomplete_fields = ['coupon']
    readonly_fields     = ['created_at', 'updated_at']
    fieldsets = (
        (None, {'fields': ('title', 'slug', 'headline', 'description', 'image')}),
        ('What buyers get', {
            'fields': ('coupon', 'badge_text'),
            'description': 'The coupon is what actually discounts the order at '
                           'checkout. Its code and terms are quoted on the offer page.',
        }),
        ('Which products', {
            'fields': ('categories', 'products'),
            'description': 'A category covers everything filed under it, '
                           'sub-categories included — and anything added to it later. '
                           'Use the product list only for one-off additions.',
        }),
        ('When it runs', {'fields': ('is_active', 'starts_at', 'ends_at', 'order')}),
        ('Record', {'fields': ('created_at', 'updated_at'), 'classes': ('collapse',)}),
    )

    def status_display(self, obj):
        return obj.status
    status_display.short_description = 'Status'

    def covers(self, obj):
        """
        How many products this offer actually resolves to.

        Worth a column: the difference between picking a category and picking
        nothing at all is invisible in a list of titles.
        """
        return obj.product_count
    covers.short_description = 'Products'


# ── Hero Slides ───────────────────────────────────────────────────────────────

@admin.register(HeroSlide)
class HeroSlideAdmin(admin.ModelAdmin):
    list_display  = ['__str__', 'order', 'is_active', 'preview', 'goes_to']
    list_editable = ['order', 'is_active']
    ordering      = ['order', 'id']
    list_select_related = ['link_offer', 'link_category', 'link_product']
    autocomplete_fields = ['link_offer', 'link_category', 'link_product']
    fieldsets = (
        (None, {'fields': ('image', 'caption', 'order', 'is_active')}),
        ('Where a click goes', {
            'fields': ('link_type', 'link_offer', 'link_category', 'link_product',
                       'link_url', 'cta_label'),
            'description': 'Only the field matching the chosen link type is kept — '
                           'the others are cleared on save.',
        }),
    )

    def goes_to(self, obj):
        """The resolved destination, so the list says what a click actually does."""
        target = obj.link_target
        if target:
            return target
        if obj.link_type != obj.LinkType.NONE:
            return '⚠ link unfinished'
        return '—'
    goes_to.short_description = 'Links to'

    def preview(self, obj):
        from django.utils.html import format_html
        if obj.image:
            return format_html(
                '<img src="{}" style="height:48px;border-radius:6px;object-fit:cover;" />',
                thumbnail_url(obj.image, 96),
            )
        return '—'
    preview.short_description = 'Preview'


# ── Size Set Admin ────────────────────────────────────────────────────────────

class SizeSetBreakdownInline(admin.TabularInline):
    """
    Without Jazzmin, Django renders inlines directly on the same page —
    no tabs, no separation. This inline appears right below the SizeSet
    fields on the same page, exactly as intended.
    """
    model   = SizeSetBreakdown
    extra   = 1
    fields  = ['label', 'breakdown_string', 'pieces']


@admin.register(SizeSet)
class SizeSetAdmin(admin.ModelAdmin):
    list_display  = ['name', 'is_active', 'order', 'breakdown_count']
    list_editable = ['is_active', 'order']
    ordering      = ['order', 'name']
    inlines       = [SizeSetBreakdownInline]

    def get_queryset(self, request):
        # Count breakdowns in the list query instead of one COUNT per row.
        return super().get_queryset(request).annotate(_breakdowns=Count('breakdowns'))

    def breakdown_count(self, obj):
        n = getattr(obj, '_breakdowns', None)
        return obj.breakdowns.count() if n is None else n
    breakdown_count.short_description = 'Breakdowns'
    breakdown_count.admin_order_field = '_breakdowns'

    class Media:
        js = ('admin/js/set_breakdown_builder.js',)


# ── Variation Form ────────────────────────────────────────────────────────────

class ProductVariationForm(forms.ModelForm):
    class Meta:
        model  = ProductVariation
        fields = '__all__'

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        instance = kwargs.get('instance')
        if instance and instance.size_set_id:
            self.fields['size_breakdown'].queryset = (
                SizeSetBreakdown.objects.filter(size_set_id=instance.size_set_id)
            )
        else:
            self.fields['size_breakdown'].queryset = (
                SizeSetBreakdown.objects.select_related('size_set').all()
            )

        self.fields['size_set'].queryset = SizeSet.objects.filter(is_active=True)
        self.fields['size_set'].widget.attrs.update({'style': 'min-width:140px;'})
        self.fields['size_breakdown'].widget.attrs.update({'style': 'min-width:200px;'})
        # b2b_price has no blank=True on the model (it's the one price
        # field that's always required at the DB level), but it's fine to
        # leave blank on the form when per_piece_price is filled in —
        # ProductVariation.save() auto-fills it from per_piece_price ×
        # pieces in that case. clean() below still requires one or the
        # other to be present.
        self.fields['b2b_price'].required = False

    def clean(self):
        cleaned = super().clean()
        # b2b_price/mrp auto-calculate from the per-piece fields (see
        # ProductVariation.save) but stay directly editable, so the admin
        # can correct the total by hand if the auto-calculated number
        # looks wrong — editing them without also touching per_piece_price
        # in the same save sticks, it won't get silently recalculated back
        # (save() only recomputes when a per-piece input actually changed).
        # At least one of per_piece_price / b2b_price must be given though,
        # since b2b_price is required at the DB level.
        if cleaned.get('per_piece_price') is None and cleaned.get('b2b_price') is None:
            self.add_error(
                'per_piece_price',
                'Enter a per-piece price (the total is calculated automatically) '
                'or fill in the total price directly.',
            )
        return cleaned


# ── Inlines ───────────────────────────────────────────────────────────────────

class ProductImageInline(admin.TabularInline):
    model    = ProductImage
    extra    = 0
    fields   = ['image', 'alt_text', 'order']
    ordering = ['order']


class ProductColorImageInline(admin.TabularInline):
    """
    Upload a color's gallery once here and every variation of that product
    in that color (e.g. a 3-piece set and a 5-piece set both "Beige")
    automatically shows these same images — no need to re-upload per set.
    """
    model    = ProductColorImage
    extra    = 0
    fields   = ['color', 'image', 'alt_text', 'order']
    ordering = ['color__name', 'order']
    verbose_name        = 'Product Color Image'
    verbose_name_plural = 'Product Color Images (shared across all set sizes of that color)'


class ProductVariationInline(admin.TabularInline):
    model  = ProductVariation
    form   = ProductVariationForm
    extra  = 0
    fields = [
        'size_set',
        'color_palette',
        'sku',
        'size_breakdown',
        'per_piece_price',
        'mrp_per_piece',
        'b2b_price',
        'mrp',
        'stock_quantity',
        'image',
        'color',
        'variation_images_widget',
    ]
    # b2b_price/mrp auto-fill from the per-piece fields × pieces in the
    # selected set breakdown, but stay editable — the admin can correct
    # the total by hand if it looks wrong (see ProductVariationForm).
    readonly_fields = ['color', 'variation_images_widget']

    def variation_images_widget(self, obj):
        from django.utils.html import mark_safe
        from django.urls import reverse

        if not obj.pk:
            return mark_safe(
                '<span style="color:#999;font-size:12px;">Save variation first to add images.</span>'
            )

        upload_url = reverse('admin:variation_upload_images', args=[obj.pk])
        images     = obj.gallery_images.all()

        parts = [
            f'<div class="var-img-widget" data-variation-id="{obj.pk}" '
            f'data-upload-url="{upload_url}" '
            f'style="display:flex;flex-wrap:wrap;gap:8px;align-items:center;min-width:180px;">'
            f'<div class="var-thumbs" style="display:flex;flex-wrap:wrap;gap:6px;">'
        ]
        for img in images:
            delete_url = reverse('admin:variation_delete_image', args=[obj.pk, img.pk])
            parts.append(
                f'<div class="var-thumb" data-image-id="{img.pk}" '
                f'style="position:relative;display:inline-block;">'
                f'<img src="{thumbnail_url(img.image, 96)}" '
                f'style="height:48px;width:48px;object-fit:cover;border-radius:4px;">'
                f'<button type="button" class="var-thumb-del" data-url="{delete_url}" '
                f'style="position:absolute;top:-6px;right:-6px;background:#e74c3c;color:#fff;'
                f'border:none;border-radius:50%;width:16px;height:16px;cursor:pointer;'
                f'font-size:10px;line-height:1;padding:0;">&times;</button>'
                f'</div>'
            )
        parts.append(
            '</div>'
            '<label style="cursor:pointer;font-size:12px;white-space:nowrap;color:#417690;">'
            '+ Add images (this variation only)'
            '<input type="file" multiple accept="image/*" class="var-img-picker" style="display:none;">'
            '</label>'
            '<div style="flex-basis:100%;font-size:11px;color:#999;">'
            'Tip: if this color is shared by other set sizes, add images once under '
            '"Product Color Images" below instead of repeating them per variation.'
            '</div>'
            '</div>'
        )
        return mark_safe(''.join(parts))

    variation_images_widget.short_description = 'Images'

    class Media:
        js = ('admin/js/set_breakdown_builder.js', 'admin/js/variation_inline_images.js')


# ── Clone action ──────────────────────────────────────────────────────────────

@admin.action(description='Duplicate selected product(s)')
def clone_products(modeladmin, request, queryset):
    original_pks = list(queryset.values_list('pk', flat=True))
    cloned_ids   = []

    for pk in original_pks:
        try:
            source = Product.objects.prefetch_related(
                'variations__color_palette', 'gallery_images', 'subcategories', 'color_images'
            ).get(pk=pk)
        except Product.DoesNotExist:
            continue

        new_name = f"{source.name} (Copy)"
        new_slug = _unique_slug(slugify(new_name))

        clone                = Product()
        clone.name           = new_name
        clone.slug           = new_slug
        clone.category       = source.category
        clone.description    = source.description
        clone.fabric_details = source.fabric_details
        clone.is_active      = False
        clone.moq            = source.moq
        clone.image          = source.image
        clone.save()
        clone.subcategories.set(source.subcategories.all())

        for v in source.variations.all():
            nv                 = ProductVariation()
            nv.product         = clone
            nv.size_set        = v.size_set
            nv.size_breakdown  = v.size_breakdown
            nv.color           = v.color
            nv.color_palette   = v.color_palette
            nv.sku             = _unique_sku(f"{v.sku}-copy")
            nv.b2b_price       = v.b2b_price
            nv.per_piece_price = v.per_piece_price
            nv.mrp             = v.mrp
            nv.mrp_per_piece   = v.mrp_per_piece
            nv.stock_quantity  = v.stock_quantity
            nv.image           = v.image
            nv.save()

        for img in source.gallery_images.all():
            ni          = ProductImage()
            ni.product  = clone
            ni.image    = img.image
            ni.alt_text = img.alt_text
            ni.order    = img.order
            ni.save()

        for cimg in source.color_images.all():
            nci          = ProductColorImage()
            nci.product  = clone
            nci.color    = cimg.color
            nci.image    = cimg.image
            nci.alt_text = cimg.alt_text
            nci.order    = cimg.order
            nci.save()

        cloned_ids.append(clone.pk)

    count = len(cloned_ids)
    if count == 0:
        modeladmin.message_user(request, 'No products were cloned.', messages.WARNING)
        return
    if count == 1:
        edit_url = reverse('admin:products_product_change', args=[cloned_ids[0]])
        modeladmin.message_user(
            request,
            f'Product cloned (ID: {cloned_ids[0]}). Clone is inactive — review and publish when ready.',
            messages.SUCCESS,
        )
        return HttpResponseRedirect(edit_url)
    modeladmin.message_user(
        request,
        f'{count} products cloned (IDs: {", ".join(str(i) for i in cloned_ids)}). All clones start as inactive.',
        messages.SUCCESS,
    )


# ── Other Admin Registrations ─────────────────────────────────────────────────

@admin.register(Color)
class ColorAdmin(admin.ModelAdmin):
    list_display  = ['name', 'hex_code', 'swatch']
    search_fields = ['name']
    ordering      = ['name']

    def swatch(self, obj):
        from django.utils.html import format_html
        return format_html(
            '<span style="display:inline-block;width:24px;height:24px;'
            'border-radius:50%;background:{};border:1px solid #ccc;"></span>',
            obj.hex_code,
        )
    swatch.short_description = 'Color'


class SubcategoryInline(admin.TabularInline):
    model               = Category
    fk_name             = 'parent'
    extra               = 1
    fields              = ['name', 'slug', 'image']
    prepopulated_fields = {'slug': ('name',)}


class AttributeOptionInline(admin.TabularInline):
    model = AttributeOption
    extra = 1


@admin.register(Attribute)
class AttributeAdmin(admin.ModelAdmin):
    """
    Fit, Fabric, Length — the spec lines products are tagged with.

    Normally managed from the custom panel; this page exists so the values are
    inspectable and fixable without one.
    """
    list_display        = ['name', 'multi_select', 'is_active', 'order', 'option_count']
    list_filter         = ['is_active', 'multi_select']
    search_fields       = ['name', 'options__value']
    prepopulated_fields = {'slug': ('name',)}
    inlines             = [AttributeOptionInline]
    ordering            = ['order', 'name']

    def option_count(self, obj):
        return obj.options.count()
    option_count.short_description = 'Options'


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display        = ['name', 'parent', 'slug']
    list_filter          = ['parent']
    search_fields       = ['name', 'slug']
    prepopulated_fields = {'slug': ('name',)}
    inlines             = [SubcategoryInline]

    def get_inline_instances(self, request, obj=None):
        # Sub-categories can't have their own sub-categories, so only offer
        # the inline on a main category's page, not a sub-category's.
        if obj and obj.parent_id:
            return []
        return super().get_inline_instances(request, obj)

    # ── Deletion guard ────────────────────────────────────────────────────
    #
    # Same rule the admin API enforces: only a completely empty category can be
    # deleted. Product.category is SET_NULL and Product.subcategories is a plain
    # M2M, so a delete would silently unfile every product; and `parent`
    # cascades, so it would take the sub-categories with it too. Guarding only
    # the API would leave this page as a way around both.

    def has_delete_permission(self, request, obj=None):
        if obj is not None and not obj.is_empty():
            return False
        return super().has_delete_permission(request, obj)

    def get_actions(self, request):
        """
        Drop the bulk delete.

        `delete_selected` checks has_delete_permission(request) once, without an
        object, so the per-object guard above cannot see what it is about to
        remove. Removing the action leaves the single-category delete — which is
        guarded — as the only route, rather than a hole the guard silently does
        not cover.
        """
        actions = super().get_actions(request)
        actions.pop('delete_selected', None)
        return actions


@admin.register(ProductImage)
class ProductImageAdmin(admin.ModelAdmin):
    list_display        = ['product', 'alt_text', 'order']
    list_select_related = ['product']
    # RelatedOnly limits the filter dropdown to products that actually have
    # images, instead of loading every product row into the sidebar.
    list_filter         = [('product', admin.RelatedOnlyFieldListFilter)]
    search_fields       = ['product__name', 'alt_text']
    ordering            = ['product', 'order']


class ProductAdminForm(forms.ModelForm):
    class Meta:
        model  = Product
        fields = '__all__'
        widgets = {
            'subcategories': forms.CheckboxSelectMultiple,
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['subcategories'].queryset = (
            Category.objects.filter(parent__isnull=False)
            .select_related('parent')
            .order_by('parent__name', 'name')
        )
        self.fields['subcategories'].label_from_instance = lambda obj: f"{obj.parent.name} → {obj.name}"
        self.fields['subcategories'].required = False

    def clean(self):
        cleaned      = super().clean()
        category     = cleaned.get('category')
        subcategories = cleaned.get('subcategories')
        if category and subcategories:
            mismatched = [sc.name for sc in subcategories if sc.parent_id != category.id]
            if mismatched:
                raise forms.ValidationError(
                    f"These sub-categories don't belong to the selected category: {', '.join(mismatched)}"
                )
        return cleaned


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    form                = ProductAdminForm
    list_display        = ['name', 'category', 'is_active', 'moq', 'created_at']
    list_select_related = ['category']
    list_filter         = ['is_active', 'category']
    search_fields       = ['name', 'slug']
    prepopulated_fields = {'slug': ('name',)}
    ordering            = ['-created_at']
    actions             = [clone_products]
    # Product-level images are managed by the two Media Library pickers below
    # (Cover + Gallery), so the old per-row ProductImage inline is gone — it
    # edited the very same ProductImage rows the Gallery picker now manages,
    # just more clumsily. Per-colour images and variation pricing stay.
    inlines             = [ProductColorImageInline, ProductVariationInline]
    readonly_fields     = ['cover_image_library', 'media_library_gallery']

    fieldsets = (
        ('Product Info', {
            'fields': ('name', 'slug', 'category', 'subcategories', 'description', 'fabric_details', 'is_active', 'moq'),
        }),
        ('Product Images — upload once, choose from the library', {
            'fields': ('cover_image_library', 'media_library_gallery'),
            'description': (
                '<b>How it works:</b> click “Choose from library”, then drag &amp; drop your '
                'photos in the pop-up to upload them once — after that you just click to pick them, '
                'here or on any other product (no re-uploading).<br>'
                '<b>Cover</b> is the main image buyers see first. <b>Gallery</b> is the rest of the '
                'photos; drag them to reorder. Alt text is set once on the image and reused everywhere (an SEO win).'
            ),
        }),
        ('Main image — legacy field (optional)', {
            'classes': ('collapse',),
            'fields': ('image',),
            'description': 'Older single-file main image. You can ignore this — picking a '
                           'Cover above sets the main image automatically.',
        }),
    )

    class Media:
        css = {'all': ('medialib/css/media_picker.css',)}
        js  = ('medialib/js/media_picker.js',)

    def _save_first_hint(self, what):
        from django.utils.safestring import mark_safe
        return mark_safe(
            '<span style="color:#999;">Fill in the name &amp; category above, click '
            '<b>“Save and continue editing”</b> at the bottom, then pick your '
            f'{what} here.</span>'
        )

    def cover_image_library(self, obj):
        from django.utils.html import format_html
        if not obj or not obj.pk:
            return self._save_first_hint('cover image')
        return format_html(
            '<div class="media-picker-field" data-api-base="/admin/medialib/api/" '
            'data-type="product" data-id="{}" data-role="primary" data-single="true" '
            'data-folder="products"></div>',
            obj.pk,
        )
    cover_image_library.short_description = 'Cover image'

    def media_library_gallery(self, obj):
        from django.utils.html import format_html
        if not obj or not obj.pk:
            return self._save_first_hint('gallery images')
        return format_html(
            '<div class="media-picker-field" data-api-base="/admin/medialib/api/" '
            'data-type="product" data-id="{}" data-role="gallery" data-folder="products/gallery"></div>',
            obj.pk,
        )
    media_library_gallery.short_description = 'Gallery images'


class VariationImageInline(admin.TabularInline):
    model    = VariationImage
    extra    = 0
    fields   = ['image', 'alt_text', 'order']
    ordering = ['order']

    class Media:
        js = ('admin/js/variation_image_multi_upload.js',)


@admin.register(ProductVariation)
class ProductVariationAdmin(admin.ModelAdmin):
    form                = ProductVariationForm
    list_display        = ['sku', 'product', 'size_set', 'color', 'b2b_price', 'per_piece_price', 'mrp', 'mrp_per_piece', 'stock_quantity']
    list_select_related = ['product', 'size_set']
    autocomplete_fields = ['product']
    list_filter         = ['product__category', 'size_set']
    search_fields       = ['sku', 'product__name', 'color']
    ordering            = ['product', 'size_set__name']
    inlines             = [VariationImageInline]

    def get_urls(self):
        from django.urls import path
        urls = super().get_urls()
        custom_urls = [
            path(
                '<int:variation_id>/upload-images/',
                self.admin_site.admin_view(self._upload_images),
                name='variation_upload_images',
            ),
            path(
                '<int:variation_id>/delete-image/<int:image_id>/',
                self.admin_site.admin_view(self._delete_image),
                name='variation_delete_image',
            ),
        ]
        return custom_urls + urls

    def _upload_images(self, request, variation_id):
        from django.core.exceptions import ValidationError
        from django.http import JsonResponse

        from core.utils.images import validate_image_upload

        if request.method != 'POST':
            return JsonResponse({'error': 'POST only'}, status=405)
        try:
            variation = ProductVariation.objects.get(pk=variation_id)
        except ProductVariation.DoesNotExist:
            return JsonResponse({'error': 'Not found'}, status=404)
        files   = request.FILES.getlist('images')
        created = []
        errors  = []
        for f in files:
            try:
                validate_image_upload(f)
                img = VariationImage.objects.create(variation=variation, image=f)
            except ValidationError as e:
                errors.append(f'{f.name}: {e.messages[0]}')
            except Exception:
                errors.append(f'{f.name}: upload failed, please try again.')
            else:
                created.append({'id': img.pk, 'url': img.image.url})
        return JsonResponse({'images': created, 'errors': errors})

    def _delete_image(self, request, variation_id, image_id):
        from django.http import JsonResponse
        if request.method != 'POST':
            return JsonResponse({'error': 'POST only'}, status=405)
        try:
            img = VariationImage.objects.get(pk=image_id, variation_id=variation_id)
        except VariationImage.DoesNotExist:
            return JsonResponse({'error': 'Not found'}, status=404)
        img.delete()
        return JsonResponse({'ok': True})