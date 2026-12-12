"""Studio artwork & optional web-photo fetcher for Arul Jothi (Two-Wheeler Spares & Accessories)."""
import math
from pathlib import Path
import urllib.request

from django.conf import settings
from PIL import Image, ImageDraw, ImageFont

CATEGORY_PALETTES: dict[str, tuple[str, str, str]] = {
    "Engine Oil": ("#F59E0B", "#1F2436", "#0A0F1C"),
    "Accessories": ("#5B5FEF", "#1D243C", "#0A0F1C"),
    "Tyres & Wheels": ("#38BDF8", "#1A263A", "#0A0F1C"),
    "Electronics": ("#A855F7", "#231E3A", "#0A0F1C"),
    "Brakes": ("#EF4444", "#2B1D26", "#0A0F1C"),
    "Chain & Sprocket": ("#8F94FF", "#1E223A", "#0A0F1C"),
    "Battery": ("#22C55E", "#192A25", "#0A0F1C"),
    "Lights": ("#FACC15", "#27251B", "#0A0F1C"),
    "Engine & Filters": ("#FB923C", "#29211E", "#0A0F1C"),
    "Body Parts": ("#06B6D4", "#182834", "#0A0F1C"),
    "Clutch": ("#6366F1", "#1E223A", "#0A0F1C"),
    "Suspension": ("#3B82F6", "#1A2538", "#0A0F1C"),
    "Protection & Touring": ("#10B981", "#182925", "#0A0F1C"),
    "Tools & Care": ("#9AA4BF", "#1E2434", "#0A0F1C"),
}

BRAND_ACCENTS: dict[str, str] = {
    "Hero MotoCorp": "#EF4444",
    "Honda": "#DC2626",
    "TVS": "#3B82F6",
    "Bajaj": "#2563EB",
    "Royal Enfield": "#F59E0B",
    "Yamaha": "#5B5FEF",
    "Suzuki": "#38BDF8",
    "KTM": "#F97316",
    "Jawa & Yezdi": "#991B1B",
    "Ola Electric": "#22C55E",
    "Ather Energy": "#10B981",
    "Revolt & EV": "#06B6D4",
}


def _load_font(size: int, bold: bool = False) -> ImageFont.ImageFont:
    candidates = (
        ["C:/Windows/Fonts/segoeuib.ttf", "C:/Windows/Fonts/arialbd.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]
        if bold
        else ["C:/Windows/Fonts/segoeui.ttf", "C:/Windows/Fonts/arial.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]
    )
    for path in candidates:
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size)
            except Exception:
                pass
    return ImageFont.load_default()


def try_fetch_web_image(url: str, dest: Path, timeout: int = 8) -> bool:
    """Download a verified photography asset if reachable and valid."""
    if not url:
        return False
    try:
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "ArulJothiCatalogSync/1.0"},
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_suffix(".tmp")
        tmp.write_bytes(raw)
        with Image.open(tmp) as im:
            im.verify()
        tmp.replace(dest)
        return True
    except Exception:
        return False


def _draw_backdrop(draw: ImageDraw.ImageDraw, w: int, h: int, accent: str, top_hex: str = "#1D243C", bot_hex: str = "#0A0F1C") -> None:
    r1, g1, b1 = int(top_hex[1:3], 16), int(top_hex[3:5], 16), int(top_hex[5:7], 16)
    r2, g2, b2 = int(bot_hex[1:3], 16), int(bot_hex[3:5], 16), int(bot_hex[5:7], 16)
    for y in range(h):
        t = y / max(1, h - 1)
        draw.line(
            (0, y, w, y),
            fill=(int(r1 + (r2 - r1) * t), int(g1 + (g2 - g1) * t), int(b1 + (b2 - b1) * t)),
        )
    cx, cy = w // 2, int(h * 0.45)
    draw.ellipse((cx - 180, cy - 150, cx + 180, cy + 150), fill="#141A2B", outline=accent, width=2)
    draw.ellipse((cx - 135, cy - 115, cx + 135, cy + 115), fill="#1B2234", outline="#2A3350", width=2)


def _draw_part_silhouette(draw: ImageDraw.ImageDraw, category: str, accent: str) -> None:
    cx, cy = 400, 240
    low = category.lower()
    if "oil" in low or "lub" in low or "fluid" in low:
        # Engine oil bottle
        draw.rounded_rectangle((cx - 72, cy - 95, cx + 72, cy + 110), radius=22, fill="#262E44", outline=accent, width=4)
        draw.rounded_rectangle((cx - 28, cy - 132, cx + 28, cy - 92), radius=8, fill=accent)
        draw.rectangle((cx - 56, cy - 30, cx + 56, cy + 56), fill=accent)
        draw.polygon([(cx, cy - 14), (cx - 22, cy + 28), (cx + 22, cy + 28)], fill="#0A0F1C")
    elif "tyre" in low or "wheel" in low or "tube" in low:
        # Knurled two-wheeler tyre & alloy spokes
        draw.ellipse((cx - 122, cy - 122, cx + 122, cy + 122), fill="#151922", outline="#4B5563", width=18)
        draw.ellipse((cx - 82, cy - 82, cx + 82, cy + 82), fill="#262E44", outline=accent, width=4)
        for deg in range(0, 360, 60):
            rad = math.radians(deg)
            draw.line((cx, cy, cx + int(76 * math.cos(rad)), cy + int(76 * math.sin(rad))), fill="#9AA4BF", width=7)
        draw.ellipse((cx - 20, cy - 20, cx + 20, cy + 20), fill=accent)
    elif "brake" in low:
        draw.ellipse((cx - 118, cy - 118, cx + 118, cy + 118), fill="#333B4A", outline="#D1D5DB", width=5)
        draw.ellipse((cx - 50, cy - 50, cx + 50, cy + 50), fill="#1B2234", outline=accent, width=5)
        for deg in range(0, 360, 24):
            rad = math.radians(deg)
            draw.ellipse((cx + int(82 * math.cos(rad)) - 4, cy + int(82 * math.sin(rad)) - 4, cx + int(82 * math.cos(rad)) + 4, cy + int(82 * math.sin(rad)) + 4), fill="#0A0F1C")
        draw.pieslice((cx + 24, cy - 126, cx + 142, cy - 8), 285, 48, fill=accent, outline="#FFFFFF", width=2)
    elif "battery" in low or "electron" in low or "light" in low:
        draw.rounded_rectangle((cx - 115, cy - 78, cx + 115, cy + 86), radius=20, fill="#1E2538", outline=accent, width=4)
        draw.rectangle((cx - 78, cy - 102, cx - 42, cy - 78), fill="#EF4444")
        draw.rectangle((cx + 42, cy - 102, cx + 78, cy - 78), fill="#5B5FEF")
        draw.polygon([(cx + 8, cy - 46), (cx - 26, cy + 6), (cx + 2, cy + 6), (cx - 10, cy + 54), (cx + 30, cy - 6), (cx + 2, cy - 6)], fill=accent)
    elif "chain" in low or "clutch" in low:
        for deg in range(0, 360, 25):
            rad = math.radians(deg)
            draw.line((cx + int(95 * math.cos(rad)), cy + int(95 * math.sin(rad)), cx + int(122 * math.cos(rad)), cy + int(122 * math.sin(rad))), fill=accent, width=9)
        draw.ellipse((cx - 100, cy - 100, cx + 100, cy + 100), fill="#262E44", outline="#D1D5DB", width=5)
        draw.ellipse((cx - 38, cy - 38, cx + 38, cy + 38), fill="#0A0F1C", outline=accent, width=4)
    elif "suspension" in low:
        draw.rectangle((cx - 16, cy - 130, cx + 16, cy + 130), fill="#D1D5DB")
        for i in range(-86, 36, 26):
            draw.line((cx - 52, cy + i, cx + 52, cy + i + 16), fill=accent, width=10)
        draw.ellipse((cx - 26, cy - 144, cx + 26, cy - 106), fill="#1B2234", outline=accent, width=5)
        draw.ellipse((cx - 26, cy + 104, cx + 26, cy + 142), fill="#1B2234", outline=accent, width=5)
    elif "accessor" in low or "protect" in low or "touring" in low or "body" in low:
        # Sleek motorcycle visor / helmet / guard silhouette
        draw.chord((cx - 112, cy - 105, cx + 112, cy + 115), 165, 15, fill="#262E44", outline=accent, width=5)
        draw.rounded_rectangle((cx - 88, cy - 30, cx + 78, cy + 28), radius=14, fill="#0A0F1C", outline="#8F94FF", width=3)
        draw.rounded_rectangle((cx - 95, cy + 45, cx + 95, cy + 92), radius=14, fill="#1B2234", outline=accent, width=3)
    else:
        # Engine filter / performance mechanical unit
        draw.rounded_rectangle((cx - 78, cy - 100, cx + 78, cy + 100), radius=24, fill="#262E44", outline="#9CA3AF", width=4)
        draw.rectangle((cx - 78, cy - 32, cx + 78, cy + 30), fill=accent)
        draw.rounded_rectangle((cx - 54, cy - 122, cx + 54, cy - 94), radius=10, fill="#D1D5DB", outline="#4B5563", width=2)


def _draw_bike_silhouette(draw: ImageDraw.ImageDraw, segment: str, accent: str) -> None:
    w_l, w_r, w_y = 245, 555, 295
    r = 68
    for wx in (w_l, w_r):
        draw.ellipse((wx - r, w_y - r, wx + r, w_y + r), fill="#101521", outline="#E2E8F0", width=9)
        draw.ellipse((wx - 36, w_y - 36, wx + 36, w_y + 36), outline=accent, width=4)
        draw.ellipse((wx - 12, w_y - 12, wx + 12, w_y + 12), fill=accent)

    if "scooter" in segment.lower() or "ev" in segment.lower():
        frame = [(w_l - 12, w_y - 40), (w_l + 55, w_y - 140), (w_l + 95, w_y - 145), (w_l + 115, w_y - 30), (w_r - 125, w_y - 30), (w_r - 85, w_y - 105), (w_r + 25, w_y - 100), (w_r - 35, w_y - 35)]
    else:
        frame = [(w_l - 5, w_y - 45), (w_l + 58, w_y - 148), (w_l + 148, w_y - 142), (w_l + 225, w_y - 88), (w_r - 20, w_y - 125), (w_r - 68, w_y - 42), (w_l + 125, w_y - 26)]
    draw.polygon(frame, fill=accent, outline="#FFFFFF", width=3)
    draw.line((w_l + 65, w_y - 150, w_l, w_y), fill="#E2E8F0", width=8)
    draw.line((w_l + 30, w_y - 165, w_l + 85, w_y - 160), fill="#FFFFFF", width=7)
    draw.ellipse((w_l - 38, w_y - 148, w_l - 8, w_y - 118), fill="#FACC15", outline="#FFFFFF", width=2)


def ensure_part_image_file(*, sku: str, name: str, category_name: str, brand_name: str, web_url: str = "") -> str:
    media_root = Path(settings.MEDIA_ROOT)
    out_path = media_root / "parts" / f"{sku}.png"
    if not out_path.exists():
        if web_url and try_fetch_web_image(web_url, out_path):
            return f"/media/parts/{sku}.png"
        out_path.parent.mkdir(parents=True, exist_ok=True)
        accent, top_hex, bot_hex = CATEGORY_PALETTES.get(category_name, ("#5B5FEF", "#1D243C", "#0A0F1C"))
        img = Image.new("RGB", (800, 600), bot_hex)
        draw = ImageDraw.Draw(img)
        _draw_backdrop(draw, 800, 600, accent, top_hex, bot_hex)
        _draw_part_silhouette(draw, category_name, accent)

        draw.rounded_rectangle((36, 30, 310, 74), radius=14, fill="#1B2234", outline=accent, width=2)
        draw.text((54, 42), f"{brand_name.upper()[:18]} • OEM", fill="#FFFFFF", font=_load_font(20, bold=True))
        draw.rounded_rectangle((610, 30, 764, 74), radius=14, fill=accent)
        draw.text((626, 42), sku[:12], fill="#FFFFFF", font=_load_font(18, bold=True))

        draw.rectangle((0, 448, 800, 600), fill="#0F1424")
        draw.line((0, 448, 800, 448), fill=accent, width=3)
        draw.text((40, 468), category_name.upper(), fill=accent, font=_load_font(18, bold=True))
        draw.text((40, 502), name[:42], fill="#FFFFFF", font=_load_font(28, bold=True))
        draw.text((40, 548), "Arul Jothi Genuine Two-Wheeler Spares", fill="#9AA4BF", font=_load_font(18))
        img.save(out_path, format="PNG", optimize=True)
    return f"/media/parts/{sku}.png"


def ensure_vehicle_image_file(*, slug: str, brand_name: str, model_name: str, segment: str = "Bike", web_url: str = "") -> str:
    media_root = Path(settings.MEDIA_ROOT)
    out_path = media_root / "vehicles" / f"{slug}.png"
    if not out_path.exists():
        if web_url and try_fetch_web_image(web_url, out_path):
            return f"/media/vehicles/{slug}.png"
        out_path.parent.mkdir(parents=True, exist_ok=True)
        accent = BRAND_ACCENTS.get(brand_name, "#5B5FEF")
        img = Image.new("RGB", (800, 520), "#0A0F1C")
        draw = ImageDraw.Draw(img)
        _draw_backdrop(draw, 800, 520, accent, "#1B2234", "#0A0F1C")
        _draw_bike_silhouette(draw, segment, accent)

        draw.rounded_rectangle((36, 28, 280, 68), radius=12, fill=accent)
        draw.text((54, 38), brand_name.upper()[:20], fill="#FFFFFF", font=_load_font(18, bold=True))
        draw.rectangle((0, 398, 800, 520), fill="#0F1424")
        draw.line((0, 398, 800, 398), fill=accent, width=3)
        draw.text((40, 418), f"{brand_name} {model_name}"[:38], fill="#FFFFFF", font=_load_font(28, bold=True))
        draw.text((40, 464), "Verified Fitment • Compatible Genuine Parts", fill="#8F94FF", font=_load_font(18))
        img.save(out_path, format="PNG", optimize=True)
    return f"/media/vehicles/{slug}.png"


def ensure_brand_logo_file(*, slug: str, brand_name: str, web_url: str = "") -> str:
    media_root = Path(settings.MEDIA_ROOT)
    out_path = media_root / "brands" / f"{slug}.png"
    if not out_path.exists():
        if web_url and try_fetch_web_image(web_url, out_path):
            return f"/media/brands/{slug}.png"
        out_path.parent.mkdir(parents=True, exist_ok=True)
        accent = BRAND_ACCENTS.get(brand_name, "#5B5FEF")
        img = Image.new("RGB", (320, 320), "#1B2234")
        draw = ImageDraw.Draw(img)
        draw.ellipse((20, 20, 300, 300), fill="#262E44", outline=accent, width=8)
        initials = "".join(part[0] for part in brand_name.split()[:2]).upper() or brand_name[:2].upper()
        draw.text((108, 92), initials, fill="#FFFFFF", font=_load_font(76, bold=True))
        draw.text((54, 212), brand_name.upper()[:16], fill=accent, font=_load_font(20, bold=True))
        img.save(out_path, format="PNG", optimize=True)
    return f"/media/brands/{slug}.png"


def ensure_banner_image_file(*, slug: str, title: str, subtitle: str, accent: str = "#5B5FEF") -> str:
    media_root = Path(settings.MEDIA_ROOT)
    out_path = media_root / "banners" / f"{slug}.png"
    if not out_path.exists():
        out_path.parent.mkdir(parents=True, exist_ok=True)
        img = Image.new("RGB", (1200, 520), "#0A0F1C")
        draw = ImageDraw.Draw(img)
        _draw_backdrop(draw, 1200, 520, accent, "#262E44", "#0A0F1C")
        _draw_bike_silhouette(draw, "Bike", accent)
        draw.rounded_rectangle((60, 72, 260, 114), radius=12, fill=accent)
        draw.text((78, 82), "ARUL JOTHI", fill="#FFFFFF", font=_load_font(20, bold=True))
        draw.text((60, 150), title[:34], fill="#FFFFFF", font=_load_font(46, bold=True))
        draw.text((60, 224), subtitle[:54], fill="#9AA4BF", font=_load_font(24))
        img.save(out_path, format="PNG", optimize=True)
    return f"/media/banners/{slug}.png"
