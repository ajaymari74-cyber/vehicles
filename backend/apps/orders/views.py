"""Views for Garage, Wishlist, Cart, Checkout, POS, and Order management."""
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.permissions import IsCustomerOnly, IsShopkeeper, IsShopkeeperOrStaff
from apps.orders.models import CartItem, GarageVehicle, Order, OrderStatus, WishlistItem
from apps.orders.serializers import (
    CartAddSerializer,
    CartSerializer,
    CheckoutSerializer,
    CouponValidateSerializer,
    GarageVehicleSerializer,
    OrderSerializer,
    OrderStatusUpdateSerializer,
    POSBillSerializer,
    WishlistItemSerializer,
)
from apps.orders.services import (
    add_or_update_cart_item,
    checkout_from_cart,
    compute_delivery_fee,
    create_pos_bill,
    get_or_create_cart,
    reorder_to_cart,
    set_primary_garage_vehicle,
    update_order_status,
    validate_coupon_for_amount,
)


class GarageVehicleViewSet(viewsets.ModelViewSet):
    serializer_class = GarageVehicleSerializer
    permission_classes = [IsAuthenticated]
    pagination_class = None

    def get_queryset(self):
        return GarageVehicle.objects.select_related(
            "variant",
            "variant__model",
            "variant__model__brand",
            "variant__model__brand__vehicle_type",
        ).filter(user=self.request.user)

    def perform_create(self, serializer) -> None:
        is_primary = serializer.validated_data.get("is_primary", False) or (
            not self.get_queryset().exists()
        )
        instance = serializer.save(user=self.request.user, is_primary=is_primary)
        if is_primary:
            set_primary_garage_vehicle(user=self.request.user, garage_vehicle=instance)

    @action(detail=True, methods=["post"], url_path="set-primary")
    def set_primary(self, request, pk=None) -> Response:
        vehicle = self.get_object()
        updated = set_primary_garage_vehicle(user=request.user, garage_vehicle=vehicle)
        return Response(GarageVehicleSerializer(updated).data)


class WishlistViewSet(viewsets.ModelViewSet):
    serializer_class = WishlistItemSerializer
    permission_classes = [IsAuthenticated]
    pagination_class = None

    def get_queryset(self):
        return WishlistItem.objects.select_related("part", "part__category").prefetch_related(
            "part__images",
            "part__variants",
            "part__upcoming_stocks",
            "part__compatible_models__brand",
            "part__compatible_variants__model__brand",
        ).filter(user=self.request.user)

    def perform_create(self, serializer) -> None:
        part = serializer.validated_data["part"]
        item, _ = WishlistItem.objects.get_or_create(user=self.request.user, part=part)
        serializer.instance = item


class CartView(APIView):
    permission_classes = [IsAuthenticated, IsCustomerOnly]

    @extend_schema(responses={200: CartSerializer}, tags=["Cart"])
    def get(self, request) -> Response:
        cart = get_or_create_cart(request.user)
        return Response(CartSerializer(cart).data)

    @extend_schema(responses={200: CartSerializer}, tags=["Cart"])
    def delete(self, request) -> Response:
        cart = get_or_create_cart(request.user)
        cart.items.all().delete()
        return Response(CartSerializer(cart).data)


class CartItemsView(APIView):
    permission_classes = [IsAuthenticated, IsCustomerOnly]

    @extend_schema(request=CartAddSerializer, responses={200: CartSerializer}, tags=["Cart"])
    def post(self, request) -> Response:
        serializer = CartAddSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        cart = add_or_update_cart_item(
            user=request.user,
            part_id=serializer.validated_data["part_id"],
            quantity=serializer.validated_data["quantity"],
        )
        return Response(CartSerializer(cart).data)


class CartItemDetailView(APIView):
    permission_classes = [IsAuthenticated, IsCustomerOnly]

    def patch(self, request, pk: int) -> Response:
        cart = get_or_create_cart(request.user)
        item = get_object_or_404(CartItem, pk=pk, cart=cart)
        qty = int(request.data.get("quantity", item.quantity))
        updated_cart = add_or_update_cart_item(
            user=request.user,
            part_id=item.part_id,
            quantity=qty,
        )
        return Response(CartSerializer(updated_cart).data)

    def delete(self, request, pk: int) -> Response:
        cart = get_or_create_cart(request.user)
        item = get_object_or_404(CartItem, pk=pk, cart=cart)
        item.delete()
        return Response(CartSerializer(cart).data)


class CouponValidateView(APIView):
    permission_classes = [IsAuthenticated, IsCustomerOnly]

    @extend_schema(request=CouponValidateSerializer, tags=["Cart"])
    def post(self, request) -> Response:
        serializer = CouponValidateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        coupon, discount = validate_coupon_for_amount(
            code=serializer.validated_data["code"],
            gross_amount=serializer.validated_data["amount"],
        )
        delivery = compute_delivery_fee(
            fulfillment_type=str(request.data.get("fulfillment_type", "delivery")),
            gross_amount=serializer.validated_data["amount"],
        )
        return Response(
            {
                "valid": True,
                "code": coupon.code,
                "discount_type": coupon.discount_type,
                "value": str(coupon.value),
                "discount_amount": str(discount),
                "delivery_fee": str(delivery),
                "message": f"Coupon {coupon.code} applied! Saved Rs.{discount}.",
            }
        )


class CheckoutView(APIView):
    permission_classes = [IsAuthenticated, IsCustomerOnly]

    @extend_schema(request=CheckoutSerializer, responses={201: OrderSerializer}, tags=["Orders"])
    def post(self, request) -> Response:
        serializer = CheckoutSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        order = checkout_from_cart(
            user=request.user,
            address_id=serializer.validated_data.get("address_id"),
            fulfillment_type=serializer.validated_data["fulfillment_type"],
            payment_method=serializer.validated_data["payment_method"],
            coupon_code=serializer.validated_data.get("coupon_code", ""),
            whatsapp_number=serializer.validated_data.get("whatsapp_number", ""),
            notes=serializer.validated_data.get("notes", ""),
        )
        return Response(
            OrderSerializer(order, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )


class POSBillView(APIView):
    permission_classes = [IsShopkeeperOrStaff]

    @extend_schema(request=POSBillSerializer, responses={201: OrderSerializer}, tags=["POS"])
    def post(self, request) -> Response:
        serializer = POSBillSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        order = create_pos_bill(
            staff_user=request.user,
            items=serializer.validated_data["items"],
            customer_phone=serializer.validated_data.get("customer_phone", ""),
            customer_name=serializer.validated_data.get("customer_name", "Walk-in Customer"),
            discount_amount=serializer.validated_data["discount_amount"],
            payment_method=serializer.validated_data["payment_method"],
            idempotency_key=serializer.validated_data.get("idempotency_key", ""),
            notes=serializer.validated_data.get("notes", ""),
        )
        return Response(
            OrderSerializer(order, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )


class OrderViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = OrderSerializer
    permission_classes = [IsAuthenticated]
    filterset_fields = ["status", "source", "payment_status"]
    search_fields = ["order_number", "customer_name", "customer_phone"]

    def get_queryset(self):
        qs = Order.objects.select_related("invoice", "customer").prefetch_related("items")
        if self.request.user.role in ("shopkeeper", "staff") or self.request.user.is_superuser:
            return qs
        return qs.filter(customer=self.request.user)

    @extend_schema(request=OrderStatusUpdateSerializer, responses={200: OrderSerializer})
    @action(
        detail=True,
        methods=["patch"],
        permission_classes=[IsShopkeeperOrStaff],
        url_path="status",
    )
    def change_status(self, request, pk=None) -> Response:
        order = self.get_object()
        serializer = OrderStatusUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        updated = update_order_status(
            order=order,
            new_status=serializer.validated_data["status"],
            actor=request.user,
        )
        return Response(OrderSerializer(updated, context={"request": request}).data)

    @action(detail=True, methods=["post"], url_path="cancel")
    def cancel(self, request, pk=None) -> Response:
        order = self.get_object()
        if order.customer != request.user and request.user.role not in ("shopkeeper", "staff"):
            return Response(status=status.HTTP_403_FORBIDDEN)
        updated = update_order_status(
            order=order,
            new_status=OrderStatus.CANCELLED,
            actor=request.user,
        )
        return Response(OrderSerializer(updated, context={"request": request}).data)

    @action(
        detail=True,
        methods=["post"],
        permission_classes=[IsShopkeeper],
        url_path="return",
    )
    def return_order(self, request, pk=None) -> Response:
        order = self.get_object()
        updated = update_order_status(
            order=order,
            new_status=OrderStatus.RETURNED,
            actor=request.user,
        )
        return Response(OrderSerializer(updated, context={"request": request}).data)

    @action(detail=True, methods=["post"], url_path="reorder")
    def reorder(self, request, pk=None) -> Response:
        order = self.get_object()
        cart = reorder_to_cart(user=request.user, order=order)
        return Response(CartSerializer(cart).data)
