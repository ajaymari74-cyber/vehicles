"""Views for auth, profile, addresses, customers, and staff."""
from django.db.models import Q
from drf_spectacular.utils import extend_schema
from rest_framework import status, viewsets
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.views import TokenRefreshView

from apps.accounts.models import Address, CustomerProfile, User, UserRole
from apps.accounts.serializers import (
    AddressSerializer,
    ChangePasswordSerializer,
    CustomerProfileSerializer,
    LoginSerializer,
    LogoutSerializer,
    RegisterSerializer,
    StaffManageSerializer,
    UserSerializer,
)
from apps.accounts.services import (
    authenticate_user,
    blacklist_refresh_token,
    register_user,
    save_address,
)
from apps.core.permissions import IsShopkeeper, IsShopkeeperOrStaff
from apps.core.throttles import AuthRateThrottle


class RegisterView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [AuthRateThrottle]

    @extend_schema(request=RegisterSerializer, responses={201: UserSerializer}, tags=["Auth"])
    def post(self, request) -> Response:
        serializer = RegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user, tokens = register_user(
            phone=serializer.validated_data["phone"],
            email=serializer.validated_data.get("email") or None,
            name=serializer.validated_data["name"],
            password=serializer.validated_data["password"],
        )
        return Response(
            {
                "user": UserSerializer(user).data,
                "tokens": tokens,
            },
            status=status.HTTP_201_CREATED,
        )


class LoginView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [AuthRateThrottle]

    @extend_schema(request=LoginSerializer, responses={200: UserSerializer}, tags=["Auth"])
    def post(self, request) -> Response:
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user, tokens = authenticate_user(
            identifier=serializer.validated_data["identifier"],
            password=serializer.validated_data["password"],
        )
        return Response(
            {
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


class CustomerViewSet(viewsets.ReadOnlyModelViewSet):
    """Shopkeeper/Staff customer directory with lookup by phone or name."""

    serializer_class = CustomerProfileSerializer
    permission_classes = [IsShopkeeperOrStaff]
    search_fields = ["user__name", "user__phone", "user__email"]
    ordering_fields = ["total_spent", "total_orders", "created_at"]

    def get_queryset(self):
        qs = CustomerProfile.objects.select_related("user").filter(
            user__role=UserRole.CUSTOMER
        )
        phone = self.request.query_params.get("phone")
        if phone:
            qs = qs.filter(Q(user__phone__icontains=phone.strip()))
        return qs


class StaffViewSet(viewsets.ModelViewSet):
    """Shopkeeper-only staff and admin account management."""

    serializer_class = StaffManageSerializer
    permission_classes = [IsShopkeeper]
    queryset = User.objects.filter(role__in=[UserRole.STAFF, UserRole.SHOPKEEPER])
