"""Catalog models: vehicle hierarchy, categories, parts, images, and compatibility."""
from decimal import Decimal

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
    logo_url = models.URLField(blank=True, default="")
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]
        unique_together = [("vehicle_type", "name")]

    def save(self, *args, **kwargs) -> None:
        if not self.slug:
            self.slug = slugify(f"{self.vehicle_type.slug}-{self.name}")
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return f"{self.name} ({self.vehicle_type.name})"


class VehicleModel(models.Model):
    brand = models.ForeignKey(Brand, on_delete=models.CASCADE, related_name="models")
    name = models.CharField(max_length=100)
    slug = models.SlugField(max_length=120, blank=True)
    image_url = models.URLField(blank=True, default="")

    class Meta:
        ordering = ["name"]
        unique_together = [("brand", "slug")]

    def save(self, *args, **kwargs) -> None:
        if not self.slug:
            self.slug = slugify(self.name)
        super().save(*args, **kwargs)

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
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["sort_order", "name"]
        verbose_name_plural = "Part categories"

    def save(self, *args, **kwargs) -> None:
        if not self.slug:
            self.slug = slugify(self.name)
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return self.name


class Part(models.Model):
    category = models.ForeignKey(
        PartCategory,
        on_delete=models.PROTECT,
        related_name="parts",
    )
    brand_name = models.CharField(max_length=80, default="OEM Genuine")
    name = models.CharField(max_length=160, db_index=True)
    sku = models.CharField(max_length=64, unique=True, db_index=True)
    oem_number = models.CharField(max_length=64, blank=True, default="", db_index=True)
    barcode = models.CharField(max_length=64, unique=True, null=True, blank=True, db_index=True)
    description = models.TextField(blank=True, default="")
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
    hsn_code = models.CharField(max_length=16, default="8708")
    stock = models.PositiveIntegerField(default=0)
    low_stock_threshold = models.PositiveIntegerField(default=5)
    warranty_months = models.PositiveIntegerField(default=6)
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
