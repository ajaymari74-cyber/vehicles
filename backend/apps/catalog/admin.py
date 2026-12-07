"""Admin registrations for catalog."""
from django.contrib import admin

from apps.catalog.models import (
    Brand,
    Part,
    PartCategory,
    PartCompatibility,
    PartImage,
    VehicleModel,
    VehicleType,
    VehicleVariant,
)

admin.site.register(VehicleType)
admin.site.register(Brand)
admin.site.register(VehicleModel)
admin.site.register(VehicleVariant)
admin.site.register(PartCategory)
admin.site.register(Part)
admin.site.register(PartImage)
admin.site.register(PartCompatibility)
