"""Business logic for user authentication, registration, and address management."""
from datetime import timedelta
import secrets

from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import AuthenticationFailed, ValidationError
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.models import Address, CustomerProfile, PhoneOTP, User, UserRole


def normalize_phone_number(phone: str) -> str:
    digits = "".join(ch for ch in phone.strip() if ch.isdigit() or ch == "+")
    if digits.startswith("+"):
        return digits
    if len(digits) == 10:
        return f"+91{digits}"
    if digits.startswith("91") and len(digits) == 12:
        return f"+{digits}"
    return digits


def send_phone_otp(*, phone: str) -> dict:
    """Create a 6-digit OTP expiring in 5 minutes (uses DEV_OTP in dev mode)."""
    normalized = normalize_phone_number(phone)
    if len(normalized) < 10:
        raise ValidationError({"phone": "Enter a valid 10-digit mobile number."})
    allow_dev = getattr(settings, "ALLOW_DEV_OTP", getattr(settings, "DEBUG", False))
    dev_code = getattr(settings, "DEV_OTP", "123456")
    code = dev_code if allow_dev else f"{secrets.randbelow(900000) + 100000}"
    expires_at = timezone.now() + timedelta(minutes=5)
    PhoneOTP.objects.create(phone=normalized, code=code, expires_at=expires_at)
    return {
        "phone": normalized,
        "expires_in_seconds": 300,
        "dev_otp": code if allow_dev else None,
    }


def verify_phone_otp(*, phone: str, otp: str) -> dict:
    """Verify OTP (max 5 attempts, 5-min expiry) and log in existing user."""
    normalized = normalize_phone_number(phone)
    record = (
        PhoneOTP.objects.filter(phone=normalized, is_verified=False)
        .order_by("-created_at")
        .first()
    )
    if record is None:
        raise ValidationError({"otp": "Please request a fresh OTP first."})
    if record.expires_at < timezone.now():
        raise ValidationError({"otp": "OTP has expired. Please request a new code."})
    if record.attempts >= 5:
        raise ValidationError({"otp": "Maximum verification attempts exceeded. Request a new OTP."})

    if record.code != otp.strip():
        record.attempts += 1
        record.save(update_fields=["attempts"])
        raise ValidationError({"otp": "Incorrect verification code."})

    record.is_verified = True
    record.save(update_fields=["is_verified"])

    user = User.objects.filter(phone=normalized).first()
    if user is None:
        return {
            "is_new_user": True,
            "phone": normalized,
            "user": None,
            "tokens": None,
        }
    if not user.is_active:
        raise AuthenticationFailed("This account is disabled.")
    return {
        "is_new_user": False,
        "phone": normalized,
        "user": user,
        "tokens": issue_tokens_for_user(user),
    }


def register_user(
    *,
    phone: str,
    password: str | None = None,
    name: str,
    whatsapp_number: str | None = None,
    whatsapp_same_as_phone: bool = True,
    email: str | None = None,
    bike_model_id: int | None = None,
    role: str = UserRole.CUSTOMER,
) -> tuple[User, dict[str, str]]:
    """Create a new user account, customer profile, optional default bike, and return JWT tokens."""
    if role != UserRole.CUSTOMER:
        raise ValidationError({"role": "Public registration only supports customer accounts."})

    normalized_phone = normalize_phone_number(phone)
    normalized_wa = (
        normalized_phone
        if whatsapp_same_as_phone or not (whatsapp_number and whatsapp_number.strip())
        else normalize_phone_number(whatsapp_number)
    )
    normalized_email = email.strip().lower() if email else None
    raw_password = password if password else secrets.token_urlsafe(16)

    if User.objects.filter(phone=normalized_phone).exists():
        raise ValidationError({"phone": "An account with this phone number already exists."})
    if normalized_email and User.objects.filter(email=normalized_email).exists():
        raise ValidationError({"email": "An account with this email already exists."})

    with transaction.atomic():
        user = User.objects.create_user(
            phone=normalized_phone,
            whatsapp_number=normalized_wa,
            email=normalized_email,
            password=raw_password,
            name=name,
            role=role,
        )
        CustomerProfile.objects.get_or_create(user=user)
        if bike_model_id:
            from apps.catalog.models import VehicleVariant
            from apps.orders.models import GarageVehicle

            variant = VehicleVariant.objects.filter(model_id=bike_model_id).first()
            if variant is not None:
                GarageVehicle.objects.get_or_create(
                    user=user,
                    variant=variant,
                    defaults={"is_primary": True},
                )

    tokens = issue_tokens_for_user(user)
    return user, tokens


def authenticate_user(*, identifier: str, password: str) -> tuple[User, dict[str, str]]:
    """Authenticate by phone or email and return user + JWT tokens."""
    cleaned = identifier.strip()
    normalized = normalize_phone_number(cleaned) if "@" not in cleaned else cleaned
    user = User.objects.filter(
        Q(phone=cleaned) | Q(phone=normalized) | Q(email__iexact=cleaned)
    ).first()
    if user is None or not user.check_password(password):
        raise AuthenticationFailed("Invalid phone/email or password.")
    if not user.is_active:
        raise AuthenticationFailed("This account is disabled.")

    tokens = issue_tokens_for_user(user)
    return user, tokens


def issue_tokens_for_user(user: User) -> dict[str, str]:
    """Generate access and refresh JWT strings for a user."""
    refresh = RefreshToken.for_user(user)
    refresh["role"] = user.role
    refresh["name"] = user.name
    return {
        "access": str(refresh.access_token),
        "refresh": str(refresh),
    }


def blacklist_refresh_token(refresh_token: str) -> None:
    """Blacklist a refresh token on logout."""
    try:
        token = RefreshToken(refresh_token)
        token.blacklist()
    except Exception as exc:
        raise ValidationError({"refresh": "Invalid or expired refresh token."}) from exc


def save_address(*, user: User, validated_data: dict, instance: Address | None = None) -> Address:
    """Create or update an address, ensuring single default address per user."""
    with transaction.atomic():
        is_default = validated_data.get("is_default", False)
        if is_default:
            Address.objects.filter(user=user, is_default=True).update(is_default=False)
        elif instance is None and not Address.objects.filter(user=user).exists():
            validated_data["is_default"] = True

        if instance is None:
            return Address.objects.create(user=user, **validated_data)

        for field, value in validated_data.items():
            setattr(instance, field, value)
        instance.save()
        return instance
