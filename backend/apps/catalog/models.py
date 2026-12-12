"""Catalog models: vehicle hierarchy, categories, parts, images, and compatibility."""
from decimal import Decimal

from django.conf import settings
from django.db import models
from django.utils.text import slugify


class FuelType(models.TextChoices):
    PETROL = "petrol", "Petrol"
    DIESEL = "diesel", "Diesel"
    EV = "ev", "Electric (EV)"
    CNG = "cng", "CNG"
    HYBRID = "hybrid", "Hybrid"


class VehicleType(models.Model):
    name = models.CharField(max_length=60, unique=True)
    slug = models.SlugField(max_length=70, unique=True, blank=True)
    icon = models.CharField(max_length=60, default="directions_car")
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["sort_order", "name"]

    def save(self, *args, **kwargs) -> None:
        if not self.slug:
            self.slug = slugify(self.name)
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return self.name


class Brand(models.Model):
    vehicle_type = models.ForeignKey(
        VehicleType,
        on_delete=models.CASCADE,
        related_name="brands",
    )
    name = models.CharField(max_length=80)
    slug = models.SlugField(max_length=100, unique=True, blank=True)
    logo = models.ImageField(upload_to="brands/", null=True, blank=True)
    logo_url = models.CharField(max_length=300, blank=True, default="")
    sort_order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["sort_order", "name"]
        unique_together = [("vehicle_type", "name")]

    def save(self, *args, **kwargs) -> None:
        if not self.slug:
            self.slug = slugify(f"{self.vehicle_type.slug}-{self.name}")
        super().save(*args, **kwargs)

    @property
    def resolved_logo_url(self) -> str:
        if self.logo_url:
            return self.logo_url
        if self.logo:
            try:
                return self.logo.url
            except Exception:
                return ""
        return ""

    def __str__(self) -> str:
        return f"{self.name} ({self.vehicle_type.name})"


class VehicleModel(models.Model):
    brand = models.ForeignKey(Brand, on_delete=models.CASCADE, related_name="models")
    name = models.CharField(max_length=100)
    slug = models.SlugField(max_length=120, blank=True)
    engine_cc = models.CharField(max_length=40, blank=True, default="")
    year_from = models.PositiveIntegerField(default=2015)
    year_to = models.PositiveIntegerField(default=2026)
    image = models.ImageField(upload_to="vehicles/", null=True, blank=True)
    image_url = models.CharField(max_length=300, blank=True, default="")
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]
        unique_together = [("brand", "slug")]

    def save(self, *args, **kwargs) -> None:
        if not self.slug:
            self.slug = slugify(self.name)
        super().save(*args, **kwargs)

    @property
    def resolved_image_url(self) -> str:
        if self.image_url:
            return self.image_url
        if self.image:
            try:
                return self.image.url
            except Exception:
                return ""
        return ""

    def __str__(self) -> str:
        return f"{self.brand.name} {self.name}"


class VehicleVariant(models.Model):
    model = models.ForeignKey(
        VehicleModel,
        on_delete=models.CASCADE,
        related_name="variants",
    )
    name = models.CharField(max_length=100)
    year_from = models.PositiveIntegerField()
    year_to = models.PositiveIntegerField()
    fuel_type = models.CharField(
        max_length=20,
        choices=FuelType.choices,
        default=FuelType.PETROL,
    )
    engine_cc = models.CharField(max_length=40, blank=True, default="")

    class Meta:
        ordering = ["model__brand__name", "model__name", "-year_from"]

    def __str__(self) -> str:
        return f"{self.model} {self.name} ({self.year_from}-{self.year_to}, {self.fuel_type})"


class PartCategory(models.Model):
    parent = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="subcategories",
    )
    name = models.CharField(max_length=80)
    slug = models.SlugField(max_length=100, unique=True, blank=True)
    icon = models.CharField(max_length=60, default="build")
    image_url = models.CharField(max_length=300, blank=True, default="")
    sort_order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["sort_order", "name"]
        verbose_name_plural = "Part categories"

    def save(self, *args, **kwargs) -> None:
        if not self.slug:
            self.slug = slugify(self.name)
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return self.name


class PartAvailability(models.TextChoices):
    IN_STOCK = "in_stock", "In Stock"
    OUT_OF_STOCK = "out_of_stock", "Out of Stock"
    HIDDEN = "hidden", "Hidden"


class Part(models.Model):
    category = models.ForeignKey(
        PartCategory,
        on_delete=models.PROTECT,
        related_name="parts",
    )
    brand_name = models.CharField(max_length=80, default="OEM Genuine")
    name = models.CharField(max_length=160, db_index=True)
    sku = models.CharField(max_length=64, unique=True, db_index=True)
    part_number = models.CharField(max_length=64, blank=True, default="", db_index=True)
    oem_number = models.CharField(max_length=64, blank=True, default="", db_index=True)
    barcode = models.CharField(max_length=64, unique=True, null=True, blank=True, db_index=True)
    description = models.TextField(blank=True, default="")
    specs = models.JSONField(default=dict, blank=True)
    price = models.DecimalField(max_digits=12, decimal_places=2)
    mrp = models.DecimalField(max_digits=12, decimal_places=2)
    cost_price = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal("0.00"),
    )
    gst_rate = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal("18.00"),
    )
    hsn_code = models.CharField(max_length=16, default="8714")
    stock = models.PositiveIntegerField(default=0)
    low_stock_threshold = models.PositiveIntegerField(default=5)
    warranty_months = models.PositiveIntegerField(default=6)
    availability = models.CharField(
        max_length=20,
        choices=PartAvailability.choices,
        default=PartAvailability.IN_STOCK,
        db_index=True,
    )
    # Shopkeeper / Warehouse exact location (hidden from Customer responses)
    shelf_no = models.CharField(max_length=32, blank=True, default="", db_index=True)
    rack_no = models.CharField(max_length=32, blank=True, default="", db_index=True)
    bin_no = models.CharField(max_length=32, blank=True, default="")
    warehouse_notes = models.CharField(max_length=180, blank=True, default="")
    is_featured = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True, db_index=True)
    compatible_variants = models.ManyToManyField(
        VehicleVariant,
        through="PartCompatibility",
        related_name="compatible_parts",
        blank=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def save(self, *args, **kwargs) -> None:
        if not self.part_number:
            self.part_number = self.oem_number or self.sku
        update_fields = set(kwargs.get("update_fields") or ())
        if "availability" not in update_fields and self.availability != PartAvailability.HIDDEN:
            if self.stock == 0:
                self.availability = PartAvailability.OUT_OF_STOCK
            elif self._state.adding or ("stock" in update_fields and self.stock > 0):
                self.availability = PartAvailability.IN_STOCK
        super().save(*args, **kwargs)

    @property
    def is_low_stock(self) -> bool:
        return self.stock <= self.low_stock_threshold

    def __str__(self) -> str:
        return f"{self.name} [{self.sku}]"


class PartImage(models.Model):
    part = models.ForeignKey(Part, on_delete=models.CASCADE, related_name="images")
    image = models.ImageField(upload_to="parts/", null=True, blank=True)
    image_url = models.URLField(blank=True, default="")
    sort_order = models.PositiveIntegerField(default=0)
    is_primary = models.BooleanField(default=False)

    class Meta:
        ordering = ["sort_order", "id"]

    @property
    def resolved_url(self) -> str:
        if self.image_url:
            return self.image_url
        if self.image:
            try:
                return self.image.url
            except Exception:
                return ""
        return ""

    def __str__(self) -> str:
        return f"Image<{self.part.sku}>"


class PartCompatibility(models.Model):
    part = models.ForeignKey(Part, on_delete=models.CASCADE, related_name="compatibilities")
    variant = models.ForeignKey(
        VehicleVariant,
        on_delete=models.CASCADE,
        related_name="part_compatibilities",
    )
    notes = models.CharField(max_length=140, blank=True, default="")

    class Meta:
        unique_together = [("part", "variant")]

    def __str__(self) -> str:
        return f"{self.part.sku} -> {self.variant}"


class PartVariant(models.Model):
    part = models.ForeignKey(Part, on_delete=models.CASCADE, related_name="variants")
    label = models.CharField(max_length=80)
    sku = models.CharField(max_length=64, unique=True)
    price = models.DecimalField(max_digits=12, decimal_places=2)
    stock = models.PositiveIntegerField(default=0)
    image_url = models.CharField(max_length=300, blank=True, default="")

    class Meta:
        ordering = ["price", "id"]

    def __str__(self) -> str:
        return f"{self.part.name} - {self.label}"


class UpcomingStockStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    RECEIVED = "received", "Received"
    CANCELLED = "cancelled", "Cancelled"


class UpcomingStock(models.Model):
    part = models.ForeignKey(Part, on_delete=models.CASCADE, related_name="upcoming_stocks")
    expected_qty = models.PositiveIntegerField(default=10)
    expected_date = models.DateField()
    supplier_name = models.CharField(max_length=120, blank=True, default="")
    status = models.CharField(
        max_length=20,
        choices=UpcomingStockStatus.choices,
        default=UpcomingStockStatus.PENDING,
        db_index=True,
    )
    notes = models.CharField(max_length=200, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["expected_date", "-id"]

    def __str__(self) -> str:
        return f"{self.part.sku} (+{self.expected_qty} on {self.expected_date})"


class NotifyMe(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="notify_requests",
    )
    part = models.ForeignKey(Part, on_delete=models.CASCADE, related_name="notify_requests")
    notified_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = [("user", "part")]


class Review(models.Model):
    part = models.ForeignKey(Part, on_delete=models.CASCADE, related_name="reviews")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="part_reviews",
    )
    rating = models.PositiveSmallIntegerField(default=5)
    comment = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        unique_together = [("part", "user")]


class Banner(models.Model):
    title = models.CharField(max_length=140)
    subtitle = models.CharField(max_length=200, blank=True, default="")
    image_url = models.CharField(max_length=300, blank=True, default="")
    link_type = models.CharField(max_length=32, default="category")
    link_value = models.CharField(max_length=120, blank=True, default="")
    sort_order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["sort_order", "id"]


class CouponType(models.TextChoices):
    PERCENT = "percent", "Percentage"
    FLAT = "flat", "Flat Amount"


class Coupon(models.Model):
    code = models.CharField(max_length=32, unique=True, db_index=True)
    discount_type = models.CharField(
        max_length=12,
        choices=CouponType.choices,
        default=CouponType.PERCENT,
    )
    value = models.DecimalField(max_digits=10, decimal_places=2)
    min_amount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    max_discount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("500.00"))
    expires_at = models.DateTimeField(null=True, blank=True)
    usage_limit = models.PositiveIntegerField(default=100)
    used_count = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["-id"]


class CMSPage(models.Model):
    slug = models.SlugField(max_length=40, unique=True)
    title = models.CharField(max_length=140)
    content = models.TextField()
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["slug"]


class ShopSettings(models.Model):
    name = models.CharField(max_length=140, default="Arul Jothi")
    tagline = models.CharField(max_length=160, default="Genuine Parts. Every Ride.")
    address = models.TextField(default="124 Anna Salai, Chennai, Tamil Nadu 600002")
    phone = models.CharField(max_length=20, default="+919876543210")
    whatsapp = models.CharField(max_length=20, default="+919876543210")
    email = models.EmailField(default="support@aruljothi.in")
    gstin = models.CharField(max_length=20, default="33AABCA8812R1Z5")
    hours = models.CharField(max_length=120, default="Mon - Sat: 9:00 AM - 8:30 PM")
    delivery_fee = models.DecimalField(max_digits=8, decimal_places=2, default=Decimal("49.00"))
    free_delivery_above = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("999.00"),
    )
    logo_url = models.CharField(max_length=300, blank=True, default="")
    social_links = models.JSONField(default=dict, blank=True)
    updated_at = models.DateTimeField(auto_now=True)
