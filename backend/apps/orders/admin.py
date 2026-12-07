"""Admin registrations for orders."""
from django.contrib import admin

from apps.orders.models import Cart, CartItem, GarageVehicle, Order, OrderItem, WishlistItem

admin.site.register(GarageVehicle)
admin.site.register(WishlistItem)
admin.site.register(Cart)
admin.site.register(CartItem)
admin.site.register(Order)
admin.site.register(OrderItem)
