"""Serializers for accounts, authentication, addresses, and customer/staff management."""
from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers

from apps.accounts.models import Address, CustomerProfile, User, UserRole


class UserSerializer(serializers.ModelSerializer):
    """Public/authenticated user representation."""

    is_admin = serializers.BooleanField(read_only=True)
    is_shop_staff = serializers.BooleanField(read_only=True)

    class Meta:
        model = User
        fields = [
            "id",
            "phone",
            "whatsapp_number",
            "email",
            "name",
            "role",
            "is_admin",
            "is_shop_staff",
            "is_active",
            "fcm_token",
            "created_at",
        ]
        read_only_fields = ["id", "role", "is_active", "created_at"]


class RegisterSerializer(serializers.Serializer):
    phone = serializers.CharField(max_length=20)
    whatsapp_number = serializers.CharField(max_length=20, required=False, allow_blank=True)
    whatsapp_same_as_phone = serializers.BooleanField(required=False, default=True)
    email = serializers.EmailField(required=False, allow_blank=True, allow_null=True)
    name = serializers.CharField(max_length=120)
    password = serializers.CharField(write_only=True, min_length=6, required=False, allow_blank=True)
    bike_model_id = serializers.IntegerField(required=False, allow_null=True)

    def validate_password(self, value: str) -> str:
        if value:
            validate_password(value)
        return value


class SendOTPSerializer(serializers.Serializer):
    phone = serializers.CharField(max_length=20)


class VerifyOTPSerializer(serializers.Serializer):
    phone = serializers.CharField(max_length=20)
    otp = serializers.CharField(max_length=8)


class LoginSerializer(serializers.Serializer):
    """Unified login serializer accepting phone/email + password OR phone + otp."""

    identifier = serializers.CharField(
        required=False,
        allow_blank=True,
        help_text="Phone number or email address.",
    )
    phone = serializers.CharField(required=False, allow_blank=True)
    password = serializers.CharField(write_only=True, required=False, allow_blank=True)
    otp = serializers.CharField(write_only=True, required=False, allow_blank=True)

    def validate(self, attrs: dict) -> dict:
        identifier = (attrs.get("identifier") or attrs.get("phone") or "").strip()
        if not identifier:
            raise serializers.ValidationError({"identifier": "Phone number or email is required."})
        if not attrs.get("password") and not attrs.get("otp"):
            raise serializers.ValidationError({"password": "Provide password or OTP."})
        attrs["identifier"] = identifier
        return attrs


class LogoutSerializer(serializers.Serializer):
    refresh = serializers.CharField()


class ChangePasswordSerializer(serializers.Serializer):
    old_password = serializers.CharField(write_only=True)
    new_password = serializers.CharField(write_only=True, min_length=8)

    def validate_new_password(self, value: str) -> str:
        validate_password(value)
        return value


class AddressSerializer(serializers.ModelSerializer):
    class Meta:
        model = Address
        fields = [
            "id",
            "label",
            "recipient_name",
            "phone",
            "line1",
            "line2",
            "city",
            "state",
            "pincode",
            "lat",
            "lng",
            "is_default",
            "created_at",
        ]
        read_only_fields = ["id", "created_at"]


class CustomerProfileSerializer(serializers.ModelSerializer):
    user = UserSerializer(read_only=True)

    class Meta:
        model = CustomerProfile
        fields = ["id", "user", "total_orders", "total_spent", "gstin", "notes", "created_at"]


class CustomerWriteSerializer(serializers.Serializer):
    """Create or update a showroom customer account."""

    name = serializers.CharField(max_length=120)
    phone = serializers.CharField(max_length=20)
    email = serializers.EmailField(required=False, allow_blank=True, allow_null=True)
    gstin = serializers.CharField(max_length=20, required=False, allow_blank=True, default="")
    notes = serializers.CharField(required=False, allow_blank=True, default="")
    password = serializers.CharField(write_only=True, required=False, min_length=8)


class StaffManageSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, required=False, min_length=8)

    class Meta:
        model = User
        fields = ["id", "phone", "email", "name", "role", "is_active", "password", "created_at"]
        read_only_fields = ["id", "created_at"]

    def validate_role(self, value: str) -> str:
        if value not in (UserRole.STAFF, UserRole.SHOPKEEPER, UserRole.ADMIN):
            raise serializers.ValidationError("Role must be 'staff', 'admin', or 'shopkeeper'.")
        return value

    def create(self, validated_data: dict) -> User:
        password = validated_data.pop("password", None)
        if not password:
            raise serializers.ValidationError({"password": "Password is required for new staff."})
        return User.objects.create_user(password=password, **validated_data)

    def update(self, instance: User, validated_data: dict) -> User:
        password = validated_data.pop("password", None)
        for attr, val in validated_data.items():
            setattr(instance, attr, val)
        if password:
            instance.set_password(password)
        instance.save()
        return instance
