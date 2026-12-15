"""Views for auth, profile, addresses, customers, and staff."""
from django.db import transaction
from django.db.models import Q
from drf_spectacular.utils import extend_schema
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.views import TokenRefreshView

from apps.accounts.models import Address, CustomerProfile, User, UserRole
from apps.accounts.serializers import (
    AddressSerializer,
    ChangePasswordSerializer,
    CustomerProfileSerializer,
    CustomerWriteSerializer,
    LoginSerializer,
    LogoutSerializer,
    RegisterSerializer,
    SendOTPSerializer,
    StaffManageSerializer,
    UserSerializer,
    VerifyOTPSerializer,
)
from apps.accounts.services import (
    authenticate_user,
    blacklist_refresh_token,
    register_user,
    save_address,
    send_phone_otp,
    verify_phone_otp,
)
from apps.core.permissions import IsShopkeeper, IsShopkeeperOrStaff
from apps.core.throttles import AuthRateThrottle


class SendOTPView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [AuthRateThrottle]

    @extend_schema(request=SendOTPSerializer, responses={200: dict}, tags=["Auth"])
    def post(self, request) -> Response:
        serializer = SendOTPSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        payload = send_phone_otp(phone=serializer.validated_data["phone"])
        return Response(payload, status=status.HTTP_200_OK)


class VerifyOTPView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [AuthRateThrottle]

    @extend_schema(request=VerifyOTPSerializer, responses={200: dict}, tags=["Auth"])
    def post(self, request) -> Response:
        serializer = VerifyOTPSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        res = verify_phone_otp(
            phone=serializer.validated_data["phone"],
            otp=serializer.validated_data["otp"],
        )
        return Response(
            {
                "is_new_user": res["is_new_user"],
                "phone": res["phone"],
                "user": UserSerializer(res["user"]).data if res["user"] else None,
                "tokens": res["tokens"],
            },
            status=status.HTTP_200_OK,
        )


class RegisterView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [AuthRateThrottle]

    @extend_schema(request=RegisterSerializer, responses={201: UserSerializer}, tags=["Auth"])
    def post(self, request) -> Response:
        serializer = RegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user, tokens = register_user(
            phone=serializer.validated_data["phone"],
            whatsapp_number=serializer.validated_data.get("whatsapp_number") or None,
            whatsapp_same_as_phone=serializer.validated_data.get("whatsapp_same_as_phone", True),
            email=serializer.validated_data.get("email") or None,
            name=serializer.validated_data["name"],
            password=serializer.validated_data.get("password") or None,
            bike_model_id=serializer.validated_data.get("bike_model_id"),
        )
        return Response(
            {
                "user": UserSerializer(user).data,
                "tokens": tokens,
            },
            status=status.HTTP_201_CREATED,
        )


class LoginView(APIView):
    """Unified login supporting Password (Staff/Admin/Customer) and Phone OTP."""

    permission_classes = [AllowAny]
    throttle_classes = [AuthRateThrottle]

    @extend_schema(request=LoginSerializer, responses={200: UserSerializer}, tags=["Auth"])
    def post(self, request) -> Response:
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        otp = (serializer.validated_data.get("otp") or "").strip()
        identifier = serializer.validated_data["identifier"]
        if otp:
            res = verify_phone_otp(phone=identifier, otp=otp)
            return Response(
                {
                    "is_new_user": res["is_new_user"],
                    "phone": res["phone"],
                    "user": UserSerializer(res["user"]).data if res["user"] else None,
                    "tokens": res["tokens"],
                },
                status=status.HTTP_200_OK,
            )

        user, tokens = authenticate_user(
            identifier=identifier,
            password=serializer.validated_data["password"],
        )
        return Response(
            {
                "is_new_user": False,
                "user": UserSerializer(user).data,
                "tokens": tokens,
            },
            status=status.HTTP_200_OK,
        )


class ThrottledTokenRefreshView(TokenRefreshView):
    throttle_classes = [AuthRateThrottle]


class LogoutView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(request=LogoutSerializer, responses={200: dict}, tags=["Auth"])
    def post(self, request) -> Response:
        serializer = LogoutSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        blacklist_refresh_token(serializer.validated_data["refresh"])
        return Response({"detail": "Logged out successfully."}, status=status.HTTP_200_OK)


class MeView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses={200: UserSerializer}, tags=["Auth"])
    def get(self, request) -> Response:
        return Response(UserSerializer(request.user).data)

    @extend_schema(request=UserSerializer, responses={200: UserSerializer}, tags=["Auth"])
    def patch(self, request) -> Response:
        serializer = UserSerializer(request.user, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)

    @extend_schema(request=UserSerializer, responses={200: UserSerializer}, tags=["Auth"])
    def put(self, request) -> Response:
        return self.patch(request)

    @extend_schema(responses={200: dict}, tags=["Auth"])
    def delete(self, request) -> Response:
        user = request.user
        user.is_active = False
        user.save(update_fields=["is_active", "updated_at"])
        return Response({"detail": "Account deactivated."}, status=status.HTTP_200_OK)


class ChangePasswordView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(request=ChangePasswordSerializer, responses={200: dict}, tags=["Auth"])
    def post(self, request) -> Response:
        serializer = ChangePasswordSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = request.user
        if not user.check_password(serializer.validated_data["old_password"]):
            return Response(
                {
                    "success": False,
                    "error": {
                        "code": "invalid_password",
                        "message": "Current password is incorrect.",
                        "details": {"old_password": ["Current password is incorrect."]},
                    },
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        user.set_password(serializer.validated_data["new_password"])
        user.save(update_fields=["password"])
        return Response({"detail": "Password updated successfully."})


class AddressViewSet(viewsets.ModelViewSet):
    serializer_class = AddressSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return Address.objects.filter(user=self.request.user)

    def perform_create(self, serializer) -> None:
        serializer.instance = save_address(
            user=self.request.user,
            validated_data=serializer.validated_data,
        )

    def perform_update(self, serializer) -> None:
        serializer.instance = save_address(
            user=self.request.user,
            validated_data=serializer.validated_data,
            instance=serializer.instance,
        )


class CustomerViewSet(viewsets.ModelViewSet):
    """Showroom customer directory CRUD + purchase history with role RBAC."""

    serializer_class = CustomerProfileSerializer
    search_fields = ["user__name", "user__phone", "user__email"]
    ordering_fields = ["total_spent", "total_orders", "created_at"]

    def get_permissions(self):
        if self.action in ("update", "partial_update", "destroy"):
            return [IsShopkeeper()]
        return [IsShopkeeperOrStaff()]

    def get_queryset(self):
        qs = CustomerProfile.objects.select_related("user").filter(
            user__role=UserRole.CUSTOMER
        )
        phone = self.request.query_params.get("phone")
        if phone:
            qs = qs.filter(Q(user__phone__icontains=phone.strip()))
        return qs

    @transaction.atomic
    def create(self, request, *args, **kwargs) -> Response:
        serializer = CustomerWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        phone = data["phone"].strip()
        if User.objects.filter(phone=phone).exists():
            return Response(
                {
                    "success": False,
                    "error": {
                        "code": "duplicate_phone",
                        "message": "A user with this phone number already exists.",
                        "details": {"phone": ["Phone number already registered."]},
                    },
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        user = User.objects.create_user(
            phone=phone,
            email=data.get("email") or None,
            name=data["name"].strip(),
            password=data.get("password") or "MotoCustomer@2026",
            role=UserRole.CUSTOMER,
        )
        profile, _ = CustomerProfile.objects.get_or_create(user=user)
        profile.gstin = data.get("gstin", "")
        profile.notes = data.get("notes", "")
        profile.save(update_fields=["gstin", "notes"])
        return Response(
            CustomerProfileSerializer(profile).data,
            status=status.HTTP_201_CREATED,
        )

    @transaction.atomic
    def partial_update(self, request, *args, **kwargs) -> Response:
        profile = self.get_object()
        serializer = CustomerWriteSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        user = profile.user
        if "name" in data:
            user.name = data["name"].strip()
        if "phone" in data:
            user.phone = data["phone"].strip()
        if "email" in data:
            user.email = data["email"] or None
        user.save()
        if "gstin" in data:
            profile.gstin = data["gstin"]
        if "notes" in data:
            profile.notes = data["notes"]
        profile.save()
        return Response(CustomerProfileSerializer(profile).data)

    @action(detail=True, methods=["get"], url_path="orders")
    def orders(self, request, pk=None) -> Response:
        from apps.orders.models import Order
        from apps.orders.serializers import OrderSerializer

        profile = self.get_object()
        qs = (
            Order.objects.filter(customer=profile.user)
            .select_related("invoice")
            .prefetch_related("items")
            .order_by("-created_at")
        )
        return Response(OrderSerializer(qs, many=True).data)


class StaffViewSet(viewsets.ModelViewSet):
    """Shopkeeper-only staff and admin account management."""

    serializer_class = StaffManageSerializer
    permission_classes = [IsShopkeeper]
    queryset = User.objects.filter(role__in=[UserRole.STAFF, UserRole.SHOPKEEPER])
