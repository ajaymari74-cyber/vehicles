"""Custom User, CustomerProfile, and Address models."""
from decimal import Decimal

from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.contrib.auth.models import PermissionsMixin
from django.db import models


class UserRole(models.TextChoices):
    CUSTOMER = "customer", "Customer"
    SHOPKEEPER = "shopkeeper", "Shopkeeper"
    ADMIN = "admin", "Admin"
    STAFF = "staff", "Staff"


class UserManager(BaseUserManager):
    """Custom manager supporting phone as primary identifier and optional email."""

    def create_user(
        self,
        phone: str,
        password: str | None = None,
        email: str | None = None,
        name: str = "",
        role: str = UserRole.CUSTOMER,
        **extra_fields,
    ) -> "User":
        if not phone:
            raise ValueError("Phone number is required.")
        normalized_phone = phone.strip()
        normalized_email = self.normalize_email(email) if email else None
        user = self.model(
            phone=normalized_phone,
            email=normalized_email,
            name=name.strip(),
            role=role,
            **extra_fields,
        )
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(
        self,
        phone: str,
        password: str | None = None,
        email: str | None = None,
        name: str = "Admin",
        **extra_fields,
    ) -> "User":
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("is_active", True)
        return self.create_user(
            phone=phone,
            password=password,
            email=email,
            name=name,
            role=UserRole.SHOPKEEPER,
            **extra_fields,
        )


class User(AbstractBaseUser, PermissionsMixin):
    """Custom User model supporting phone/email/OTP login and RBAC roles."""

    phone = models.CharField(max_length=20, unique=True, db_index=True)
    whatsapp_number = models.CharField(max_length=20, blank=True, default="")
    email = models.EmailField(unique=True, null=True, blank=True, db_index=True)
    name = models.CharField(max_length=120)
    role = models.CharField(
        max_length=20,
        choices=UserRole.choices,
        default=UserRole.CUSTOMER,
        db_index=True,
    )
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    fcm_token = models.CharField(max_length=512, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = UserManager()

    USERNAME_FIELD = "phone"
    REQUIRED_FIELDS = ["name"]

    class Meta:
        ordering = ["-created_at"]

    @property
    def is_admin(self) -> bool:
        return self.role in (UserRole.ADMIN, UserRole.SHOPKEEPER) or self.is_superuser

    @property
    def is_shop_staff(self) -> bool:
        return self.is_admin or self.role == UserRole.STAFF

    def __str__(self) -> str:
        return f"{self.name or self.phone} ({self.role})"


class CustomerProfile(models.Model):
    """Extended profile and spend summary for customers."""

    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name="customer_profile",
    )
    total_orders = models.PositiveIntegerField(default=0)
    total_spent = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal("0.00"),
    )
    gstin = models.CharField(max_length=15, blank=True, default="")
    notes = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self) -> str:
        return f"Profile<{self.user.phone}>"


class Address(models.Model):
    """Saved delivery/billing address for a user."""

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="addresses")
    label = models.CharField(max_length=40, default="Home")
    recipient_name = models.CharField(max_length=120)
    phone = models.CharField(max_length=20)
    line1 = models.CharField(max_length=255)
    line2 = models.CharField(max_length=255, blank=True, default="")
    city = models.CharField(max_length=100)
    state = models.CharField(max_length=100)
    pincode = models.CharField(max_length=12)
    lat = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    lng = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    is_default = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-is_default", "-created_at"]

    def __str__(self) -> str:
        return f"{self.label} - {self.city} ({self.pincode})"


class PhoneOTP(models.Model):
    """Stores short-lived 6-digit SMS verification codes with attempt tracking."""

    phone = models.CharField(max_length=20, db_index=True)
    code = models.CharField(max_length=6)
    attempts = models.PositiveSmallIntegerField(default=0)
    is_verified = models.BooleanField(default=False)
    expires_at = models.DateTimeField(db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"OTP<{self.phone}>"
