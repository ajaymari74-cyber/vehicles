"""Admin registrations for inventory."""
from django.contrib import admin

from apps.inventory.models import PurchaseOrder, PurchaseOrderItem, StockMovement, Supplier

admin.site.register(Supplier)
admin.site.register(PurchaseOrder)
admin.site.register(PurchaseOrderItem)
admin.site.register(StockMovement)
