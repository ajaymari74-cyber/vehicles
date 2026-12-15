"""Real image fetching pipeline (Wikimedia Commons / Pexels / Unsplash -> WebP multi-size).

Downloads real motorcycle model photos, brand logos, category photos, and accessory photos
into MEDIA_ROOT in WebP format with attribution tracking and clean local fallback.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from io import BytesIO
import logging
import os
from pathlib import Path
import re
import time

from django.conf import settings
from django.utils.text import slugify
from PIL import Image
import requests

from apps.catalog.management.commands._image_gen import (
    ensure_banner_image_file,
    ensure_brand_logo_file,
    ensure_part_image_file,
    ensure_vehicle_image_file,
)
from apps.catalog.models import Banner, Brand, Part, PartCategory, PartImage, VehicleModel

logger = logging.getLogger(__name__)

USER_AGENT = "ArulJothiBikeSpares/2.0 (https://aruljothi.in; support@aruljothi.in)"
WIKIMEDIA_API = "https://commons.wikimedia.org/w/api.php"
WIKIPEDIA_API = "https://en.wikipedia.org/w/api.php"
PEXELS_API = "https://api.pexels.com/v1/search"
UNSPLASH_API = "https://api.unsplash.com/search/photos"

WEBP_SIZES = {
    "thumb": 200,
    "card": 600,
    "detail": 1200,
}

# Category / spare-part search keywords tuned to hit real Wikimedia / Pexels / Unsplash photos
CATEGORY_PHOTO_QUERIES: dict[str, str] = {
    "Tyres, Wheels & Tubes": "motorcycle tire wheel",
    "Oils, Lubricants & Fluids": "motor oil bottle automotive lubricant",
    "Electronic & Electrical Accessories": "motorcycle headlight battery spark plug",
    "Body Parts & Styling (Fairings & Panels)": "motorcycle fuel tank fairing mirror",
    "Protection & Crash Guards": "motorcycle engine crash guard",
    "Mechanical & Engine Spare Parts": "motorcycle engine chain sprocket filter",
    "Braking & Suspension Parts": "motorcycle disc brake caliper shock absorber",
    "Exhaust & Performance Parts": "motorcycle exhaust muffler",
    "Touring & Luggage Accessories": "motorcycle saddlebag touring pannier",
    "Rider Safety Gear & Maintenance Tools": "motorcycle helmet riding gloves jacket",
}

PART_KEYWORD_MAP: list[tuple[str, str]] = [
    ("tyre", "motorcycle tire tread"),
    ("tire", "motorcycle tire"),
    ("alloy wheel", "motorcycle alloy wheel"),
    ("spoke wheel", "motorcycle spoked wheel"),
    ("tube", "bicycle motorcycle inner tube"),
    ("oil", "engine oil bottle"),
    ("coolant", "antifreeze coolant bottle"),
    ("brake fluid", "brake fluid bottle"),
    ("chain lube", "chain lubricant spray"),
    ("headlight", "motorcycle LED headlight"),
    ("fog light", "motorcycle auxiliary light"),
    ("indicator", "motorcycle turn signal"),
    ("tail lamp", "motorcycle tail light"),
    ("battery", "motorcycle AGM battery"),
    ("spark plug", "spark plug ignition"),
    ("horn", "motorcycle electric horn"),
    ("holder", "motorcycle phone mount handlebar"),
    ("charger", "motorcycle USB charger"),
    ("helmet", "full face motorcycle helmet"),
    ("jacket", "motorcycle riding jacket"),
    ("glove", "motorcycle riding gloves"),
    ("boot", "motorcycle riding boots"),
    ("cover", "motorcycle cover"),
    ("paddock", "motorcycle paddock stand"),
    ("inflator", "portable air compressor tire inflator"),
    ("disc brake", "motorcycle disc brake rotor"),
    ("brake pad", "disc brake pads"),
    ("brake shoe", "drum brake shoes"),
    ("monoshock", "motorcycle shock absorber spring"),
    ("fork", "motorcycle front fork suspension"),
    ("exhaust", "motorcycle exhaust pipe muffler"),
    ("muffler", "motorcycle exhaust muffler"),
    ("chain", "motorcycle drive chain sprocket"),
    ("sprocket", "motorcycle rear sprocket"),
    ("clutch", "motorcycle clutch plates"),
    ("air filter", "motorcycle air filter"),
    ("oil filter", "motorcycle oil filter"),
    ("piston", "engine piston rings"),
    ("mirror", "motorcycle rear view mirror"),
    ("seat", "motorcycle seat saddle"),
    ("crash guard", "motorcycle crash bar"),
    ("saddlebag", "motorcycle saddlebag"),
    ("top box", "motorcycle top box case"),
    ("tank bag", "motorcycle tank bag"),
    ("visor", "motorcycle windshield windscreen"),
    ("fuel tank", "motorcycle fuel tank"),
]


def _media_root() -> Path:
    root = Path(settings.MEDIA_ROOT)
    root.mkdir(parents=True, exist_ok=True)
    return root


def _clean_html(raw: str) -> str:
    return re.sub(r"<[^>]+>", "", raw or "").strip()


def _http_session() -> requests.Session:
    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT})
    return session


def _download_bytes(session: requests.Session, url: str, timeout: int = 14) -> bytes | None:
    if not url:
        return None
    for attempt in range(3):
        try:
            resp = session.get(url, timeout=timeout, allow_redirects=True)
            if resp.status_code in (429, 503):
                time.sleep(1.2 * (attempt + 1))
                continue
            if resp.status_code == 200 and len(resp.content) > 1200:
                ctype = (resp.headers.get("Content-Type") or "").lower()
                if "image" in ctype or url.lower().endswith((".jpg", ".jpeg", ".png", ".webp")):
                    return resp.content
        except Exception:
            time.sleep(0.5 * (attempt + 1))
    return None


def _save_webp_variants(
    raw_bytes: bytes,
    subdir: str,
    slug: str,
    *,
    sizes: dict[str, int] | None = None,
    preserve_alpha: bool = False,
) -> dict[str, str]:
    target_dir = _media_root() / subdir
    target_dir.mkdir(parents=True, exist_ok=True)
    im = Image.open(BytesIO(raw_bytes))
    if preserve_alpha and im.mode in ("RGBA", "LA", "P"):
        im = im.convert("RGBA")
    else:
        im = im.convert("RGB")

    result_urls: dict[str, str] = {}
    target_sizes = sizes or WEBP_SIZES
    for key, max_side in target_sizes.items():
        copy_im = im.copy()
        copy_im.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
        filename = f"{slug}_{key}.webp" if key else f"{slug}.webp"
        out_path = target_dir / filename
        copy_im.save(out_path, format="WEBP", quality=82, method=4)
        result_urls[key] = f"/media/{subdir}/{filename}"
    return result_urls


def _search_wikimedia(
    session: requests.Session,
    query: str,
    *,
    require_landscape: bool = False,
    allow_svg_thumb: bool = False,
) -> tuple[str, str] | None:
    """Return (download_url, credit) from Wikimedia Commons search or None."""
    params = {
        "action": "query",
        "generator": "search",
        "gsrnamespace": "6",
        "gsrsearch": query,
        "gsrlimit": "6",
        "prop": "imageinfo",
        "iiprop": "url|mime|size|extmetadata",
        "iiurlwidth": "1200",
        "format": "json",
    }
    try:
        resp = session.get(WIKIMEDIA_API, params=params, timeout=12)
        if resp.status_code != 200:
            return None
        pages = (resp.json().get("query") or {}).get("pages") or {}
    except Exception:
        return None

    for page in pages.values():
        infos = page.get("imageinfo") or []
        if not infos:
            continue
        info = infos[0]
        mime = (info.get("mime") or "").lower()
        if mime not in ("image/jpeg", "image/png", "image/webp") and not (
            allow_svg_thumb and mime == "image/svg+xml"
        ):
            continue
        w = int(info.get("width") or 0)
        h = int(info.get("height") or 0)
        if require_landscape and h > 0 and w < h:
            continue
        dl_url = info.get("thumburl") or info.get("url") or ""
        if not dl_url:
            continue
        meta = info.get("extmetadata") or {}
        lic = _clean_html((meta.get("LicenseShortName") or {}).get("value", ""))
        artist = _clean_html((meta.get("Artist") or {}).get("value", ""))
        if "all rights reserved" in lic.lower():
            continue
        credit_parts = ["Wikimedia Commons"]
        if lic:
            credit_parts.append(lic)
        if artist:
            credit_parts.append(artist[:60])
        return dl_url, " · ".join(credit_parts)[:235]
    return None


def _search_wikipedia_page_image(session: requests.Session, query: str) -> tuple[str, str] | None:
    """Lookup main page image on English Wikipedia (great for Indian bikes & logos)."""
    params = {
        "action": "query",
        "generator": "search",
        "gsrsearch": query,
        "gsrlimit": "3",
        "prop": "pageimages",
        "pithumbsize": "1000",
        "format": "json",
    }
    try:
        resp = session.get(WIKIPEDIA_API, params=params, timeout=12)
        if resp.status_code != 200:
            return None
        pages = (resp.json().get("query") or {}).get("pages") or {}
        for page in pages.values():
            thumb = (page.get("thumbnail") or {}).get("source")
            title = page.get("title") or ""
            if thumb:
                return thumb, f"Wikipedia ({title})"[:235]
    except Exception:
        return None
    return None


def _search_pexels_or_unsplash(session: requests.Session, query: str) -> tuple[str, str] | None:
    pexels_key = os.getenv("PEXELS_KEY", "").strip()
    if pexels_key:
        try:
            r = session.get(
                PEXELS_API,
                headers={"Authorization": pexels_key},
                params={"query": query, "per_page": 2, "orientation": "landscape"},
                timeout=12,
            )
            if r.status_code == 200:
                photos = r.json().get("photos") or []
                if photos:
                    p = photos[0]
                    src = (p.get("src") or {}).get("large") or (p.get("src") or {}).get("medium")
                    if src:
                        photographer = p.get("photographer") or "Pexels"
                        return src, f"Pexels · {photographer}"[:235]
        except Exception:
            pass

    unsplash_key = os.getenv("UNSPLASH_KEY", "").strip()
    if unsplash_key:
        try:
            r = session.get(
                UNSPLASH_API,
                headers={"Authorization": f"Client-ID {unsplash_key}"},
                params={"query": query, "per_page": 2},
                timeout=12,
            )
            if r.status_code == 200:
                results = r.json().get("results") or []
                if results:
                    u = results[0]
                    src = (u.get("urls") or {}).get("regular")
                    if src:
                        author = (u.get("user") or {}).get("name") or "Unsplash"
                        return src, f"Unsplash · {author}"[:235]
        except Exception:
            pass
    return None


def _search_part_query_keyword(part_name: str, category_name: str) -> str:
    low = part_name.lower()
    for kw, mapped in PART_KEYWORD_MAP:
        if kw in low:
            return mapped
    if category_name in CATEGORY_PHOTO_QUERIES:
        return CATEGORY_PHOTO_QUERIES[category_name]
    cleaned = re.sub(r"\([^)]*\)", "", part_name).strip()
    return f"{cleaned} motorcycle"


def _local_webp_exists(url_path: str) -> bool:
    if not url_path or not url_path.startswith("/media/"):
        return False
    rel = url_path.replace("/media/", "", 1)
    p = _media_root() / rel
    return p.exists() and p.stat().st_size > 1000


def fetch_brand_logo(brand: Brand, *, force: bool = False, allow_remote: bool = True) -> bool:
    if not force and brand.image_status == "ok" and _local_webp_exists(brand.logo_url):
        return True
    for cand in (f"/media/brands/{brand.slug}_card.webp", f"/media/brands/2w-{brand.slug}_card.webp"):
        if not force and _local_webp_exists(cand):
            brand.logo_url = cand
            brand.image_credit = brand.image_credit or "Wikimedia Commons"
            brand.image_status = "ok"
            brand.save(update_fields=["logo_url", "image_credit", "image_status"])
            return True

    if allow_remote:
        session = _http_session()
        queries = [
            f'"{brand.name}" motorcycle logo',
            f"{brand.name} logo",
        ]
        for q in queries:
            found = _search_wikimedia(session, q, allow_svg_thumb=True)
            if found:
                url, credit = found
                raw = _download_bytes(session, url)
                if raw:
                    try:
                        saved = _save_webp_variants(
                            raw,
                            "brands",
                            brand.slug,
                            sizes={"card": 400},
                            preserve_alpha=True,
                        )
                        brand.logo_url = saved["card"]
                        brand.image_credit = credit
                        brand.image_status = "ok"
                        brand.save(update_fields=["logo_url", "image_credit", "image_status"])
                        return True
                    except Exception:
                        pass

    fallback = ensure_brand_logo_file(slug=brand.slug, brand_name=brand.name)
    brand.logo_url = fallback
    brand.image_credit = "Generated brand badge fallback"
    brand.image_status = "fallback"
    brand.save(update_fields=["logo_url", "image_credit", "image_status"])
    return False


def fetch_vehicle_model_image(
    model: VehicleModel,
    *,
    force: bool = False,
    allow_remote: bool = True,
) -> bool:
    if not force and model.image_status == "ok" and _local_webp_exists(model.image_url):
        return True
    for cand in (
        f"/media/vehicles/{model.brand.slug}-{model.slug}_card.webp",
        f"/media/vehicles/2w-{model.brand.slug}-{model.slug}_card.webp",
    ):
        if not force and _local_webp_exists(cand):
            model.image_url = cand
            model.image_credit = model.image_credit or "Wikimedia Commons"
            model.image_status = "ok"
            model.save(update_fields=["image_url", "image_credit", "image_status"])
            return True

    if allow_remote:
        session = _http_session()
        clean_name = re.sub(r"\([^)]*\)", "", model.name).strip()
        queries = [
            f"{model.brand.name} {clean_name} motorcycle",
            f"{model.brand.name} {clean_name} scooter"
            if "scooter" in model.segment.lower()
            else f"{clean_name} motorcycle",
            f"{model.brand.name} motorcycle",
        ]
        for q in queries:
            found = _search_wikipedia_page_image(session, q) or _search_wikimedia(
                session, q, require_landscape=True
            )
            if found:
                url, credit = found
                raw = _download_bytes(session, url)
                if raw:
                    try:
                        slug = f"{model.brand.slug}-{model.slug}"
                        saved = _save_webp_variants(
                            raw,
                            "vehicles",
                            slug,
                            sizes={"thumb": 200, "card": 600},
                        )
                        model.image_url = saved["card"]
                        model.image_credit = credit
                        model.image_status = "ok"
                        model.save(update_fields=["image_url", "image_credit", "image_status"])
                        return True
                    except Exception:
                        pass

    fallback = ensure_vehicle_image_file(
        slug=f"{model.brand.slug}-{model.slug}",
        brand_name=model.brand.name,
        model_name=model.name,
    )
    model.image_url = fallback
    model.image_credit = "Studio fallback illustration"
    model.image_status = "fallback"
    model.save(update_fields=["image_url", "image_credit", "image_status"])
    return False


def fetch_category_image(
    category: PartCategory,
    *,
    force: bool = False,
    allow_remote: bool = True,
    query_cache: dict[str, tuple[dict[str, str], str]] | None = None,
) -> bool:
    if not force and category.image_status == "ok" and _local_webp_exists(category.image_url):
        return True
    disk_url = f"/media/categories/{category.slug}_card.webp"
    if not force and _local_webp_exists(disk_url):
        category.image_url = disk_url
        category.image_credit = category.image_credit or "Open-license stock photo"
        category.image_status = "ok"
        category.save(update_fields=["image_url", "image_credit", "image_status"])
        return True

    if allow_remote:
        session = _http_session()
        top_name = category.parent.name if category.parent else category.name
        query = (
            CATEGORY_PHOTO_QUERIES.get(category.name)
            or _search_part_query_keyword(category.name, top_name)
        )
        if query_cache is not None and query in query_cache:
            saved, credit = query_cache[query]
            category.image_url = saved["card"]
            category.image_credit = credit
            category.image_status = "ok"
            category.save(update_fields=["image_url", "image_credit", "image_status"])
            return True

        found = (
            _search_pexels_or_unsplash(session, query)
            or _search_wikimedia(session, query, require_landscape=False)
            or _search_wikipedia_page_image(session, query)
        )
        if found:
            url, credit = found
            raw = _download_bytes(session, url)
            if raw:
                try:
                    saved = _save_webp_variants(
                        raw,
                        "categories",
                        category.slug,
                        sizes={"thumb": 200, "card": 600},
                    )
                    if query_cache is not None:
                        query_cache[query] = (saved, credit)
                    category.image_url = saved["card"]
                    category.image_credit = credit
                    category.image_status = "ok"
                    category.save(update_fields=["image_url", "image_credit", "image_status"])
                    return True
                except Exception:
                    pass

    fallback = ensure_part_image_file(
        sku=f"CAT-{category.slug[:18].upper()}",
        name=category.name,
        category_name=category.parent.name if category.parent else category.name,
        brand_name="Arul Jothi",
    )
    category.image_url = fallback
    category.image_credit = "Category illustration fallback"
    category.image_status = "fallback"
    category.save(update_fields=["image_url", "image_credit", "image_status"])
    return False


def fetch_part_image(
    part: Part,
    *,
    force: bool = False,
    allow_remote: bool = True,
    query_cache: dict[str, tuple[dict[str, str], str]] | None = None,
) -> bool:
    existing = part.images.filter(is_primary=True).first()
    if (
        not force
        and part.image_status == "ok"
        and existing is not None
        and _local_webp_exists(existing.resolved_url)
    ):
        return True
    sku_slug = slugify(part.sku)
    disk_card = f"/media/parts/{sku_slug}_card.webp"
    if not force and _local_webp_exists(disk_card):
        PartImage.objects.update_or_create(
            part=part,
            is_primary=True,
            defaults={
                "image_url": disk_card,
                "thumb_url": f"/media/parts/{sku_slug}_thumb.webp",
                "card_url": disk_card,
                "detail_url": f"/media/parts/{sku_slug}_detail.webp",
                "image_credit": part.image_credit or "Open-license photo",
                "image_status": "ok",
                "sort_order": 0,
            },
        )
        part.image_status = "ok"
        part.save(update_fields=["image_status", "updated_at"])
        return True

    top_cat = part.category.parent.name if part.category.parent else part.category.name
    if allow_remote:
        session = _http_session()
        query = _search_part_query_keyword(part.name, top_cat)

        if query_cache is not None and query in query_cache:
            saved, credit = query_cache[query]
            source_url = saved.get("detail", "")
        else:
            found = (
                _search_pexels_or_unsplash(session, query)
                or _search_wikimedia(session, query)
                or _search_wikipedia_page_image(session, query)
            )
            saved = None
            credit = ""
            source_url = ""
            if found:
                source_url, credit = found
                raw = _download_bytes(session, source_url)
                if raw:
                    try:
                        saved = _save_webp_variants(
                            raw,
                            "parts",
                            slugify(part.sku),
                            sizes=WEBP_SIZES,
                        )
                        if query_cache is not None:
                            query_cache[query] = (saved, credit)
                    except Exception:
                        saved = None

        if saved:
            PartImage.objects.update_or_create(
                part=part,
                is_primary=True,
                defaults={
                    "image_url": saved["card"],
                    "thumb_url": saved["thumb"],
                    "card_url": saved["card"],
                    "detail_url": saved["detail"],
                    "source_url": source_url[:490],
                    "image_credit": credit,
                    "image_status": "ok",
                    "sort_order": 0,
                },
            )
            part.image_status = "ok"
            part.image_credit = credit
            part.save(update_fields=["image_status", "image_credit", "updated_at"])
            return True

        # Reuse parent category's real image if already downloaded cleanly
        if part.category.image_status == "ok" and _local_webp_exists(part.category.image_url):
            PartImage.objects.update_or_create(
                part=part,
                is_primary=True,
                defaults={
                    "image_url": part.category.image_url,
                    "thumb_url": part.category.image_url,
                    "card_url": part.category.image_url,
                    "detail_url": part.category.image_url,
                    "image_credit": part.category.image_credit,
                    "image_status": "ok",
                    "sort_order": 0,
                },
            )
            part.image_status = "ok"
            part.image_credit = part.category.image_credit
            part.save(update_fields=["image_status", "image_credit", "updated_at"])
            return True

    fallback = ensure_part_image_file(
        sku=part.sku,
        name=part.name,
        category_name=top_cat,
        brand_name=part.brand_name,
    )
    PartImage.objects.update_or_create(
        part=part,
        is_primary=True,
        defaults={
            "image_url": fallback,
            "thumb_url": fallback,
            "card_url": fallback,
            "detail_url": fallback,
            "image_credit": "Studio fallback illustration",
            "image_status": "fallback",
            "sort_order": 0,
        },
    )
    part.image_status = "fallback"
    part.image_credit = "Studio fallback illustration"
    part.save(update_fields=["image_status", "image_credit", "updated_at"])
    return False


def _sync_offline_catalog_images(
    *,
    force: bool = False,
    only_failed: bool = False,
) -> dict[str, int]:
    """Single-connection bulk image sync using disk WebP files + local SVG/PNG fallbacks."""
    stats = {
        "brands_ok": 0,
        "models_ok": 0,
        "categories_ok": 0,
        "parts_ok": 0,
        "banners_ok": 0,
        "fallback_count": 0,
    }

    brand_qs = list(Brand.objects.exclude(image_status="ok") if only_failed else Brand.objects.all())
    brands_to_save: list[Brand] = []
    for b in brand_qs:
        if not force and b.image_status == "ok" and _local_webp_exists(b.logo_url):
            stats["brands_ok"] += 1
            continue
        disk_url = next(
            (
                u
                for u in (
                    f"/media/brands/{b.slug}_card.webp",
                    f"/media/brands/2w-{b.slug}_card.webp",
                )
                if _local_webp_exists(u)
            ),
            "",
        )
        if not force and disk_url:
            b.logo_url = disk_url
            b.image_credit = b.image_credit or "Wikimedia Commons"
            b.image_status = "ok"
            brands_to_save.append(b)
            stats["brands_ok"] += 1
        else:
            fallback = ensure_brand_logo_file(slug=b.slug, brand_name=b.name)
            if b.logo_url != fallback or b.image_status != "fallback":
                b.logo_url = fallback
                b.image_credit = "Generated brand badge fallback"
                b.image_status = "fallback"
                brands_to_save.append(b)
            stats["fallback_count"] += 1
    if brands_to_save:
        Brand.objects.bulk_update(brands_to_save, ["logo_url", "image_credit", "image_status"], batch_size=200)

    cat_qs = list(
        PartCategory.objects.select_related("parent").exclude(image_status="ok")
        if only_failed
        else PartCategory.objects.select_related("parent").all()
    )
    cats_to_save: list[PartCategory] = []
    for c in cat_qs:
        if not force and c.image_status == "ok" and _local_webp_exists(c.image_url):
            stats["categories_ok"] += 1
            continue
        disk_url = f"/media/categories/{c.slug}_card.webp"
        if not force and _local_webp_exists(disk_url):
            c.image_url = disk_url
            c.image_credit = c.image_credit or "Open-license stock photo"
            c.image_status = "ok"
            cats_to_save.append(c)
            stats["categories_ok"] += 1
        else:
            fallback = ensure_part_image_file(
                sku=f"CAT-{c.slug[:18].upper()}",
                name=c.name,
                category_name=c.parent.name if c.parent else c.name,
                brand_name="Arul Jothi",
            )
            if c.image_url != fallback or c.image_status != "fallback":
                c.image_url = fallback
                c.image_credit = "Category illustration fallback"
                c.image_status = "fallback"
                cats_to_save.append(c)
            stats["fallback_count"] += 1
    if cats_to_save:
        PartCategory.objects.bulk_update(cats_to_save, ["image_url", "image_credit", "image_status"], batch_size=200)

    model_qs = list(
        VehicleModel.objects.select_related("brand").exclude(image_status="ok")
        if only_failed
        else VehicleModel.objects.select_related("brand").all()
    )
    models_to_save: list[VehicleModel] = []
    for m in model_qs:
        if not force and m.image_status == "ok" and _local_webp_exists(m.image_url):
            stats["models_ok"] += 1
            continue
        disk_url = next(
            (
                u
                for u in (
                    f"/media/vehicles/{m.brand.slug}-{m.slug}_card.webp",
                    f"/media/vehicles/2w-{m.brand.slug}-{m.slug}_card.webp",
                )
                if _local_webp_exists(u)
            ),
            "",
        )
        if not force and disk_url:
            m.image_url = disk_url
            m.image_credit = m.image_credit or "Wikimedia Commons"
            m.image_status = "ok"
            models_to_save.append(m)
            stats["models_ok"] += 1
        else:
            fallback = ensure_vehicle_image_file(
                slug=f"{m.brand.slug}-{m.slug}",
                brand_name=m.brand.name,
                model_name=m.name,
            )
            if m.image_url != fallback or m.image_status != "fallback":
                m.image_url = fallback
                m.image_credit = "Studio fallback illustration"
                m.image_status = "fallback"
                models_to_save.append(m)
            stats["fallback_count"] += 1
    if models_to_save:
        VehicleModel.objects.bulk_update(models_to_save, ["image_url", "image_credit", "image_status"], batch_size=200)

    part_qs = list(
        Part.objects.select_related("category", "category__parent").exclude(image_status="ok")
        if only_failed
        else Part.objects.select_related("category", "category__parent").all()
    )
    existing_primary = {
        pi.part_id: pi
        for pi in PartImage.objects.filter(part_id__in=[p.id for p in part_qs], is_primary=True)
    }
    parts_to_save: list[Part] = []
    imgs_to_create: list[PartImage] = []
    imgs_to_update: list[PartImage] = []

    def _upsert_part_img(p: Part, url: str, thumb: str, detail: str, credit: str, status: str) -> None:
        cur = existing_primary.get(p.id)
        if cur is None:
            imgs_to_create.append(
                PartImage(
                    part=p,
                    is_primary=True,
                    image_url=url,
                    thumb_url=thumb,
                    card_url=url,
                    detail_url=detail,
                    image_credit=credit,
                    image_status=status,
                    sort_order=0,
                )
            )
        elif cur.image_url != url or cur.image_status != status:
            cur.image_url = url
            cur.thumb_url = thumb
            cur.card_url = url
            cur.detail_url = detail
            cur.image_credit = credit
            cur.image_status = status
            imgs_to_update.append(cur)

    for p in part_qs:
        cur_img = existing_primary.get(p.id)
        if not force and p.image_status == "ok" and cur_img is not None and _local_webp_exists(cur_img.resolved_url):
            stats["parts_ok"] += 1
            continue
        sku_slug = slugify(p.sku)
        disk_card = f"/media/parts/{sku_slug}_card.webp"
        if not force and _local_webp_exists(disk_card):
            _upsert_part_img(
                p,
                disk_card,
                f"/media/parts/{sku_slug}_thumb.webp",
                f"/media/parts/{sku_slug}_detail.webp",
                p.image_credit or "Open-license photo",
                "ok",
            )
            p.image_status = "ok"
            parts_to_save.append(p)
            stats["parts_ok"] += 1
            continue
        if p.category.image_status == "ok" and _local_webp_exists(p.category.image_url):
            _upsert_part_img(
                p,
                p.category.image_url,
                p.category.image_url,
                p.category.image_url,
                p.category.image_credit,
                "ok",
            )
            p.image_status = "ok"
            p.image_credit = p.category.image_credit
            parts_to_save.append(p)
            stats["parts_ok"] += 1
            continue

        top_cat = p.category.parent.name if p.category.parent else p.category.name
        fallback = ensure_part_image_file(
            sku=p.sku,
            name=p.name,
            category_name=top_cat,
            brand_name=p.brand_name,
        )
        _upsert_part_img(p, fallback, fallback, fallback, "Studio fallback illustration", "fallback")
        p.image_status = "fallback"
        p.image_credit = "Studio fallback illustration"
        parts_to_save.append(p)
        stats["fallback_count"] += 1

    if imgs_to_create:
        PartImage.objects.bulk_create(imgs_to_create, batch_size=200)
    if imgs_to_update:
        PartImage.objects.bulk_update(
            imgs_to_update,
            ["image_url", "thumb_url", "card_url", "detail_url", "image_credit", "image_status"],
            batch_size=200,
        )
    if parts_to_save:
        Part.objects.bulk_update(parts_to_save, ["image_status", "image_credit"], batch_size=200)

    banners_to_save: list[Banner] = []
    for b in Banner.objects.all():
        rel = ensure_banner_image_file(slug=f"banner-{b.id}", title=b.title, subtitle=b.subtitle)
        if b.image_url != rel:
            b.image_url = rel
            banners_to_save.append(b)
        stats["banners_ok"] += 1
    if banners_to_save:
        Banner.objects.bulk_update(banners_to_save, ["image_url"], batch_size=50)

    return stats


def fetch_images_for_catalog(
    *,
    allow_remote: bool = True,
    force: bool = False,
    only_failed: bool = False,
) -> dict[str, int]:
    """Fetch/sync real WebP images for brands, bike models, categories, parts, and banners."""
    if not allow_remote:
        return _sync_offline_catalog_images(force=force, only_failed=only_failed)

    stats = {
        "brands_ok": 0,
        "models_ok": 0,
        "categories_ok": 0,
        "parts_ok": 0,
        "banners_ok": 0,
        "fallback_count": 0,
    }

    brand_qs = list(Brand.objects.exclude(image_status="ok") if only_failed else Brand.objects.all())
    for b in brand_qs:
        if fetch_brand_logo(b, force=force, allow_remote=True):
            stats["brands_ok"] += 1
        else:
            stats["fallback_count"] += 1

    # Categories (shared query cache keeps fetches fast and deduplicated)
    cat_cache: dict[str, tuple[dict[str, str], str]] = {}
    cat_qs = list(
        PartCategory.objects.select_related("parent").exclude(image_status="ok")
        if only_failed
        else PartCategory.objects.select_related("parent").all()
    )
    for c in cat_qs:
        if fetch_category_image(
            c,
            force=force,
            allow_remote=True,
            query_cache=cat_cache,
        ):
            stats["categories_ok"] += 1
        else:
            stats["fallback_count"] += 1

    # Bike models (2 workers max to respect managed MySQL connection limits)
    model_qs = list(VehicleModel.objects.select_related("brand").all())
    if only_failed:
        model_qs = [m for m in model_qs if m.image_status != "ok"]
    if len(model_qs) > 1:
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [
                pool.submit(fetch_vehicle_model_image, m, force=force, allow_remote=True)
                for m in model_qs
            ]
            for fut in as_completed(futures):
                if fut.result():
                    stats["models_ok"] += 1
                else:
                    stats["fallback_count"] += 1
    else:
        for m in model_qs:
            if fetch_vehicle_model_image(m, force=force, allow_remote=True):
                stats["models_ok"] += 1
            else:
                stats["fallback_count"] += 1

    # Parts (reuses shared keyword query cache + parent category images)
    part_cache: dict[str, tuple[dict[str, str], str]] = {}
    part_qs = list(
        Part.objects.select_related("category", "category__parent").exclude(image_status="ok")
        if only_failed
        else Part.objects.select_related("category", "category__parent").all()
    )
    for p in part_qs:
        if fetch_part_image(
            p,
            force=force,
            allow_remote=True,
            query_cache=part_cache,
        ):
            stats["parts_ok"] += 1
        else:
            stats["fallback_count"] += 1

    for b in Banner.objects.all():
        rel = ensure_banner_image_file(slug=f"banner-{b.id}", title=b.title, subtitle=b.subtitle)
        if b.image_url != rel:
            b.image_url = rel
            b.save(update_fields=["image_url"])
        stats["banners_ok"] += 1

    return stats
