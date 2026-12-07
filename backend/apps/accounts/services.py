"""Business logic for user authentication, registration, and address management."""
from django.db import transaction
from django.db.models import Q
from rest_framework.exceptions import AuthenticationFailed, ValidationError
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.models import Address, CustomerProfile, User, UserRole


def register_user(
    *,
    phone: str,
    password: str,
    name: str,
    email: str | None = None,
    role: str = UserRole.CUSTOMER,
) -> tuple[User, dict[str, str]]:
    """Create a new user account, customer profile, and return JWT tokens."""
    if role != UserRole.CUSTOMER:
        raise ValidationError({"role": "Public registration only supports customer accounts."})

    normalized_phone = phone.strip()
    normalized_email = email.strip().lower() if email else None

    if User.objects.filter(phone=normalized_phone).exists():
        raise ValidationError({"phone": "An account with this phone number already exists."})
    if normalized_email and User.objects.filter(email=normalized_email).exists():
        raise ValidationError({"email": "An account with this email already exists."})

    with transaction.atomic():
        user = User.objects.create_user(
            phone=normalized_phone,
            email=normalized_email,
            password=password,
            name=name,
            role=role,
        )
        CustomerProfile.objects.get_or_create(user=user)

    tokens = issue_tokens_for_user(user)
    return user, tokens


def authenticate_user(*, identifier: str, password: str) -> tuple[User, dict[str, str]]:
    """Authenticate by phone or email and return user + JWT tokens."""
    cleaned = identifier.strip()
    user = User.objects.filter(Q(phone=cleaned) | Q(email__iexact=cleaned)).first()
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
