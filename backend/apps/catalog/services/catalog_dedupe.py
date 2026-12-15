"""Catalog duplicate auditing, normalization, and non-destructive FK-safe merging."""
from __future__ import annotations

from collections import defaultdict

from django.db import transaction
from django.db.models import Count

from apps.catalog.models import (
    Banner,
    Brand,
    Part,
    PartCategory,
    PartCompatibility,
    VehicleModel,
    VehicleVariant,
)
from apps.catalog.normalization import (
    normalize_brand_key,
    normalize_category_key,
    normalize_model_key,
)
from apps.orders.models import GarageVehicle


def _pick_canonical_brand(candidates: list[Brand]) -> Brand:
    def score(b: Brand) -> tuple[int, int, int, int]:
        has_logo = 1 if (b.logo_url or b.logo) else 0
        preferred_vt = 1 if (b.vehicle_type.slug == "2w") else 0
        models_cnt = getattr(b, "models_cnt", 0)
        return (has_logo, models_cnt, preferred_vt, -b.id)

    return max(candidates, key=score)


def _pick_canonical_model(candidates: list[VehicleModel]) -> VehicleModel:
    def score(m: VehicleModel) -> tuple[int, int, int, int]:
        has_img = 1 if (m.image_url or m.image) else 0
        parts_cnt = getattr(m, "parts_cnt", 0)
        variants_cnt = getattr(m, "variants_cnt", 0)
        return (has_img, parts_cnt, variants_cnt, -m.id)

    return max(candidates, key=score)


def _pick_canonical_category(candidates: list[PartCategory]) -> PartCategory:
    def score(c: PartCategory) -> tuple[int, int, int, int]:
        has_img = 1 if c.image_url else 0
        parts_cnt = getattr(c, "parts_cnt", 0)
        sub_cnt = getattr(c, "subs_cnt", 0)
        return (has_img, parts_cnt, sub_cnt, -c.id)

    return max(candidates, key=score)


def audit_catalog_duplicates() -> dict:
    """Read-only audit listing duplicate Brands, Models, Categories, and Sub-categories."""
    brands_by_key: dict[str, list[Brand]] = defaultdict(list)
    for brand in (
        Brand.objects.select_related("vehicle_type")
        .annotate(models_cnt=Count("models", distinct=True))
        .order_by("id")
    ):
        key, _ = normalize_brand_key(brand.name)
        brands_by_key[key].append(brand)

    dup_brands = []
    brand_canonical_map: dict[int, str] = {}
    for key, items in sorted(brands_by_key.items()):
        canon = _pick_canonical_brand(items)
        for item in items:
            brand_canonical_map[item.id] = key
        if len(items) > 1:
            dup_brands.append(
                {
                    "normalized_key": key,
                    "canonical_id": canon.id,
                    "canonical_name": normalize_brand_key(canon.name)[1],
                    "records": [
                        {
                            "id": b.id,
                            "name": b.name,
                            "slug": b.slug,
                            "vehicle_type": b.vehicle_type.name,
                            "has_logo": bool(b.logo_url or b.logo),
                            "models_count": b.models_cnt,
                        }
                        for b in items
                    ],
                }
            )

    models_by_key: dict[tuple[str, str], list[VehicleModel]] = defaultdict(list)
    for vm in (
        VehicleModel.objects.select_related("brand", "brand__vehicle_type")
        .annotate(
            parts_cnt=Count("compatible_parts", distinct=True),
            variants_cnt=Count("variants", distinct=True),
        )
        .order_by("id")
    ):
        b_key = brand_canonical_map.get(vm.brand_id) or normalize_brand_key(vm.brand.name)[0]
        m_key = normalize_model_key(vm.name)
        models_by_key[(b_key, m_key)].append(vm)

    dup_models = []
    for (b_key, m_key), items in sorted(models_by_key.items()):
        if len(items) > 1:
            canon = _pick_canonical_model(items)
            dup_models.append(
                {
                    "brand_key": b_key,
                    "model_key": m_key,
                    "canonical_id": canon.id,
                    "records": [
                        {
                            "id": m.id,
                            "brand_id": m.brand_id,
                            "brand_name": m.brand.name,
                            "name": m.name,
                            "slug": m.slug,
                            "has_image": bool(m.image_url or m.image),
                            "compatible_parts_count": m.parts_cnt,
                            "variants_count": m.variants_cnt,
                        }
                        for m in items
                    ],
                }
            )

    roots_by_key: dict[str, list[PartCategory]] = defaultdict(list)
    for cat in (
        PartCategory.objects.filter(parent__isnull=True)
        .annotate(
            parts_cnt=Count("parts", distinct=True),
            subs_cnt=Count("subcategories", distinct=True),
        )
        .order_by("id")
    ):
        roots_by_key[normalize_category_key(cat.name)].append(cat)

    dup_root_cats = []
    root_key_by_id: dict[int, str] = {}
    for key, items in sorted(roots_by_key.items()):
        for item in items:
            root_key_by_id[item.id] = key
        if len(items) > 1:
            canon = _pick_canonical_category(items)
            dup_root_cats.append(
                {
                    "normalized_key": key,
                    "canonical_id": canon.id,
                    "records": [
                        {
                            "id": c.id,
                            "name": c.name,
                            "slug": c.slug,
                            "parts_count": c.parts_cnt,
                            "subcategories_count": c.subs_cnt,
                        }
                        for c in items
                    ],
                }
            )

    subs_by_key: dict[tuple[str, str], list[PartCategory]] = defaultdict(list)
    for sub in (
        PartCategory.objects.filter(parent__isnull=False)
        .select_related("parent")
        .annotate(parts_cnt=Count("parts", distinct=True))
        .order_by("id")
    ):
        p_key = root_key_by_id.get(sub.parent_id) or normalize_category_key(sub.parent.name)
        s_key = normalize_category_key(sub.name)
        subs_by_key[(p_key, s_key)].append(sub)

    dup_sub_cats = []
    for (p_key, s_key), items in sorted(subs_by_key.items()):
        if len(items) > 1:
            canon = _pick_canonical_category(items)
            dup_sub_cats.append(
                {
                    "parent_key": p_key,
                    "sub_key": s_key,
                    "canonical_id": canon.id,
                    "records": [
                        {
                            "id": c.id,
                            "parent_id": c.parent_id,
                            "parent_name": c.parent.name if c.parent else "",
                            "name": c.name,
                            "slug": c.slug,
                            "parts_count": c.parts_cnt,
                        }
                        for c in items
                    ],
                }
            )

    return {
        "duplicate_brands": dup_brands,
        "duplicate_models": dup_models,
        "duplicate_categories": dup_root_cats,
        "duplicate_subcategories": dup_sub_cats,
        "totals": {
            "brand_groups": len(dup_brands),
            "brand_extra_rows": sum(len(g["records"]) - 1 for g in dup_brands),
            "model_groups": len(dup_models),
            "model_extra_rows": sum(len(g["records"]) - 1 for g in dup_models),
            "category_groups": len(dup_root_cats),
            "category_extra_rows": sum(len(g["records"]) - 1 for g in dup_root_cats),
            "subcategory_groups": len(dup_sub_cats),
            "subcategory_extra_rows": sum(len(g["records"]) - 1 for g in dup_sub_cats),
        },
    }


def dedupe_catalog(*, dry_run: bool = True) -> dict:
    """Compute and optionally execute batch FK-safe merges inside transaction.atomic().

    Preloads catalog + FK tables in minimal bulk queries so both --dry-run
    and live merge complete in seconds even over remote WAN MySQL.
    """
    stats = {
        "dry_run": dry_run,
        "brands_merged": 0,
        "models_merged": 0,
        "models_repointed": 0,
        "variants_merged": 0,
        "variants_repointed": 0,
        "compat_repointed": 0,
        "garage_repointed": 0,
        "models_parts_repointed": 0,
        "categories_merged": 0,
        "subcategories_merged": 0,
        "subcategories_repointed": 0,
        "parts_repointed": 0,
        "banners_repointed": 0,
    }

    # Bulk preload
    all_brands = list(
        Brand.objects.select_related("vehicle_type")
        .annotate(models_cnt=Count("models", distinct=True))
        .order_by("id")
    )
    all_models = list(
        VehicleModel.objects.annotate(
            parts_cnt=Count("compatible_parts", distinct=True),
            variants_cnt=Count("variants", distinct=True),
        ).order_by("id")
    )
    all_variants = list(VehicleVariant.objects.order_by("id"))
    ThroughModel = Part.compatible_models.through
    all_model_parts = list(ThroughModel.objects.values_list("part_id", "vehiclemodel_id"))
    all_var_compats = list(PartCompatibility.objects.all())
    all_garage = list(GarageVehicle.objects.all())
    all_banners = list(Banner.objects.all())
    all_cats = list(
        PartCategory.objects.annotate(
            parts_cnt=Count("parts", distinct=True),
            subs_cnt=Count("subcategories", distinct=True),
        ).order_by("id")
    )

    models_by_brand: dict[int, list[VehicleModel]] = defaultdict(list)
    for m in all_models:
        models_by_brand[m.brand_id].append(m)

    variants_by_model: dict[int, list[VehicleVariant]] = defaultdict(list)
    for v in all_variants:
        variants_by_model[v.model_id].append(v)

    parts_by_model: dict[int, set[int]] = defaultdict(set)
    for pid, mid in all_model_parts:
        parts_by_model[mid].add(pid)

    compats_by_variant: dict[int, list[PartCompatibility]] = defaultdict(list)
    for pc in all_var_compats:
        compats_by_variant[pc.variant_id].append(pc)

    garage_by_variant: dict[int, list[GarageVehicle]] = defaultdict(list)
    for gv in all_garage:
        garage_by_variant[gv.variant_id].append(gv)

    # Plan Brand & Model merges
    brands_by_key: dict[str, list[Brand]] = defaultdict(list)
    for b in all_brands:
        key, _ = normalize_brand_key(b.name)
        brands_by_key[key].append(b)

    dup_brand_ids: list[int] = []
    dup_model_ids: list[int] = []
    dup_variant_ids: list[int] = []
    dup_compat_ids: list[int] = []
    dup_garage_ids: list[int] = []

    brand_updates: list[Brand] = []
    model_updates: list[VehicleModel] = []
    variant_repoints: list[VehicleVariant] = []
    compat_creates: list[PartCompatibility] = []
    model_part_creates: list = []
    garage_repoints: list[GarageVehicle] = []
    garage_primary_updates: list[GarageVehicle] = []
    banner_updates: list[Banner] = []

    # Helper lookup for banner re-pointing
    banners_by_type_val: dict[tuple[str, str], list[Banner]] = defaultdict(list)
    for ban in all_banners:
        banners_by_type_val[(ban.link_type, ban.link_value)].append(ban)

    # Track user->variant ownership in memory so garage unique_together stays clean
    user_variants: set[tuple[int, int]] = {(gv.user_id, gv.variant_id) for gv in all_garage}

    def merge_variant_lists(src_model_id: int, canon_model: VehicleModel) -> None:
        canon_v_map = {
            (v.name.strip().lower(), v.year_from, v.year_to, v.fuel_type): v
            for v in variants_by_model.get(canon_model.id, [])
        }
        canon_var_part_ids: dict[int, set[int]] = {
            v.id: {pc.part_id for pc in compats_by_variant.get(v.id, [])}
            for v in canon_v_map.values()
        }
        for dv in variants_by_model.get(src_model_id, []):
            sig = (dv.name.strip().lower(), dv.year_from, dv.year_to, dv.fuel_type)
            cv = canon_v_map.get(sig)
            if cv is None:
                dv.model = canon_model
                variant_repoints.append(dv)
                canon_v_map[sig] = dv
                canon_var_part_ids[dv.id] = {pc.part_id for pc in compats_by_variant.get(dv.id, [])}
                variants_by_model[canon_model.id].append(dv)
                stats["variants_repointed"] += 1
            else:
                target_pids = canon_var_part_ids[cv.id]
                for pc in compats_by_variant.get(dv.id, []):
                    if pc.part_id not in target_pids:
                        compat_creates.append(
                            PartCompatibility(part_id=pc.part_id, variant_id=cv.id, notes=pc.notes)
                        )
                        target_pids.add(pc.part_id)
                        stats["compat_repointed"] += 1
                    dup_compat_ids.append(pc.id)

                for gv in garage_by_variant.get(dv.id, []):
                    if (gv.user_id, cv.id) not in user_variants:
                        gv.variant_id = cv.id
                        garage_repoints.append(gv)
                        user_variants.add((gv.user_id, cv.id))
                        stats["garage_repointed"] += 1
                    else:
                        if gv.is_primary:
                            for existing in garage_by_variant.get(cv.id, []):
                                if existing.user_id == gv.user_id and not existing.is_primary:
                                    existing.is_primary = True
                                    garage_primary_updates.append(existing)
                        dup_garage_ids.append(gv.id)

                dup_variant_ids.append(dv.id)
                stats["variants_merged"] += 1

    for key, items in sorted(brands_by_key.items()):
        canon_brand = _pick_canonical_brand(items)
        _, canonical_display_name = normalize_brand_key(canon_brand.name)

        canon_models: dict[str, VehicleModel] = {}
        # Pre-seed canonical brand models (and dedupe any duplicates within canonical brand)
        for m in models_by_brand.get(canon_brand.id, []):
            m_key = normalize_model_key(m.name)
            if m_key not in canon_models:
                canon_models[m_key] = m
            else:
                cm = canon_models[m_key]
                cm_pids = parts_by_model[cm.id]
                for pid in parts_by_model.get(m.id, ()):
                    if pid not in cm_pids:
                        model_part_creates.append(ThroughModel(part_id=pid, vehiclemodel_id=cm.id))
                        cm_pids.add(pid)
                        stats["models_parts_repointed"] += 1
                merge_variant_lists(m.id, cm)
                dup_model_ids.append(m.id)
                stats["models_merged"] += 1

        brand_modified = False
        for db in items:
            if db.id == canon_brand.id:
                continue
            if not canon_brand.logo_url and db.logo_url:
                canon_brand.logo_url = db.logo_url
                brand_modified = True
            if not canon_brand.logo and db.logo:
                canon_brand.logo = db.logo
                brand_modified = True

            for dm in models_by_brand.get(db.id, []):
                m_key = normalize_model_key(dm.name)
                target_m = canon_models.get(m_key)
                if target_m is None:
                    dm.brand = canon_brand
                    dm.slug = m_key
                    model_updates.append(dm)
                    canon_models[m_key] = dm
                    stats["models_repointed"] += 1
                else:
                    # Prefer higher-value image/cc on target_m
                    if not target_m.image_url and dm.image_url:
                        target_m.image_url = dm.image_url
                        target_m.image_credit = target_m.image_credit or dm.image_credit
                        model_updates.append(target_m)
                    if not target_m.engine_cc and dm.engine_cc:
                        target_m.engine_cc = dm.engine_cc
                        model_updates.append(target_m)

                    cm_pids = parts_by_model[target_m.id]
                    for pid in parts_by_model.get(dm.id, ()):
                        if pid not in cm_pids:
                            model_part_creates.append(
                                ThroughModel(part_id=pid, vehiclemodel_id=target_m.id)
                            )
                            cm_pids.add(pid)
                            stats["models_parts_repointed"] += 1

                    merge_variant_lists(dm.id, target_m)
                    for key_val in (str(dm.id), dm.slug):
                        for ban in banners_by_type_val.get(("model", key_val), []):
                            ban.link_value = str(target_m.id)
                            banner_updates.append(ban)
                            stats["banners_repointed"] += 1
                    dup_model_ids.append(dm.id)
                    stats["models_merged"] += 1

            for key_val in (str(db.id), db.slug):
                for ban in banners_by_type_val.get(("brand", key_val), []):
                    ban.link_value = str(canon_brand.id)
                    banner_updates.append(ban)
                    stats["banners_repointed"] += 1

            dup_brand_ids.append(db.id)
            stats["brands_merged"] += 1

        if canon_brand.name != canonical_display_name or canon_brand.slug != key or brand_modified:
            canon_brand.name = canonical_display_name
            canon_brand.slug = key
            brand_updates.append(canon_brand)

        for m_key, m in canon_models.items():
            if m.slug != m_key:
                m.slug = m_key
                model_updates.append(m)

    # Plan Category & Sub-category merges
    roots_by_key: dict[str, list[PartCategory]] = defaultdict(list)
    subs_all: list[PartCategory] = []
    for cat in all_cats:
        if cat.parent_id is None:
            roots_by_key[normalize_category_key(cat.name)].append(cat)
        else:
            subs_all.append(cat)

    dup_cat_ids: list[int] = []
    cat_part_repoints: list[tuple[int, int]] = []  # (old_cat_id, canon_cat_id)
    sub_parent_repoints: list[tuple[int, int]] = []  # (old_root_id, canon_root_id)
    cat_updates: list[PartCategory] = []

    root_canon_by_id: dict[int, PartCategory] = {}
    for key, items in sorted(roots_by_key.items()):
        canon = _pick_canonical_category(items)
        for c in items:
            root_canon_by_id[c.id] = canon
        if len(items) > 1:
            for dc in items:
                if dc.id == canon.id:
                    continue
                if not canon.image_url and dc.image_url:
                    canon.image_url = dc.image_url
                cat_part_repoints.append((dc.id, canon.id))
                sub_parent_repoints.append((dc.id, canon.id))
                stats["parts_repointed"] += dc.parts_cnt
                stats["subcategories_repointed"] += dc.subs_cnt
                for key_val in (str(dc.id), dc.slug):
                    for ban in banners_by_type_val.get(("category", key_val), []):
                        ban.link_value = str(canon.id)
                        banner_updates.append(ban)
                        stats["banners_repointed"] += 1
                dup_cat_ids.append(dc.id)
                stats["categories_merged"] += 1
        if canon.slug != key:
            canon.slug = key
            cat_updates.append(canon)

    subs_by_key: dict[tuple[int, str], list[PartCategory]] = defaultdict(list)
    for sub in subs_all:
        canon_parent = root_canon_by_id.get(sub.parent_id)
        p_id = canon_parent.id if canon_parent else sub.parent_id
        subs_by_key[(p_id, normalize_category_key(sub.name))].append(sub)

    for (p_id, sub_key), items in sorted(subs_by_key.items()):
        canon = _pick_canonical_category(items)
        if len(items) > 1:
            for dc in items:
                if dc.id == canon.id:
                    continue
                if not canon.image_url and dc.image_url:
                    canon.image_url = dc.image_url
                cat_part_repoints.append((dc.id, canon.id))
                stats["parts_repointed"] += dc.parts_cnt
                for key_val in (str(dc.id), dc.slug):
                    for ban in banners_by_type_val.get(("category", key_val), []):
                        ban.link_value = str(canon.id)
                        banner_updates.append(ban)
                        stats["banners_repointed"] += 1
                dup_cat_ids.append(dc.id)
                stats["subcategories_merged"] += 1
        parent_obj = root_canon_by_id.get(p_id)
        p_slug = parent_obj.slug if parent_obj else "cat"
        desired_sub_slug = f"{p_slug}-{sub_key}"[:100]
        if canon.slug != desired_sub_slug:
            canon.slug = desired_sub_slug
            cat_updates.append(canon)

    if dry_run:
        return stats

    # Execute planned merges atomically in batch operations
    with transaction.atomic():
        if model_part_creates:
            ThroughModel.objects.bulk_create(model_part_creates, batch_size=500, ignore_conflicts=True)
        if variant_repoints:
            VehicleVariant.objects.bulk_update(variant_repoints, ["model"], batch_size=200)
        if compat_creates:
            PartCompatibility.objects.bulk_create(compat_creates, batch_size=500, ignore_conflicts=True)
        if dup_compat_ids:
            PartCompatibility.objects.filter(id__in=dup_compat_ids).delete()
        if garage_repoints:
            GarageVehicle.objects.bulk_update(garage_repoints, ["variant_id"], batch_size=200)
        if garage_primary_updates:
            GarageVehicle.objects.bulk_update(garage_primary_updates, ["is_primary"], batch_size=100)
        if dup_garage_ids:
            GarageVehicle.objects.filter(id__in=dup_garage_ids).delete()
        if dup_variant_ids:
            VehicleVariant.objects.filter(id__in=dup_variant_ids).delete()

        # Re-point non-colliding models to canonical brands
        repoint_models = [m for m in model_updates if m.id not in dup_model_ids]
        if repoint_models:
            # First assign temporary slugs on conflicting updates to prevent rare intra-brand unique clashes
            unique_model_updates = {m.id: m for m in repoint_models}.values()
            VehicleModel.objects.bulk_update(
                list(unique_model_updates),
                ["brand", "slug", "image_url", "image_credit", "engine_cc"],
                batch_size=200,
            )

        if dup_model_ids:
            VehicleModel.objects.filter(id__in=dup_model_ids).delete()

        if banner_updates:
            unique_banners = {b.id: b for b in banner_updates}.values()
            Banner.objects.bulk_update(list(unique_banners), ["link_value"], batch_size=100)

        if dup_brand_ids:
            Brand.objects.filter(id__in=dup_brand_ids).delete()

        if brand_updates:
            unique_brands = {b.id: b for b in brand_updates}.values()
            Brand.objects.bulk_update(
                list(unique_brands),
                ["name", "slug", "logo_url", "logo"],
                batch_size=100,
            )

        for old_id, new_id in cat_part_repoints:
            Part.objects.filter(category_id=old_id).update(category_id=new_id)
        for old_id, new_id in sub_parent_repoints:
            PartCategory.objects.filter(parent_id=old_id).update(parent_id=new_id)
        if dup_cat_ids:
            PartCategory.objects.filter(id__in=dup_cat_ids).delete()
        if cat_updates:
            unique_cats = {c.id: c for c in cat_updates if c.id not in dup_cat_ids}.values()
            PartCategory.objects.bulk_update(list(unique_cats), ["slug", "image_url"], batch_size=200)

    return stats
