"""Studio-lit automotive PNG image generator for spare parts, vehicle models, and brand emblems."""
import math
from pathlib import Path

from django.conf import settings
from PIL import Image, ImageDraw, ImageFont

CATEGORY_PALETTES: dict[str, tuple[str, str, str]] = {
    "Engine & Filters": ("#FF6B1A", "#252B36", "#141820"),
    "Brakes & Pads": ("#EF4444", "#2B2126", "#14161D"),
    "Electrical & Ignition": ("#F59E0B", "#2A251D", "#14161D"),
    "Suspension & Steering": ("#3B82F6", "#1E2736", "#13161E"),
    "Clutch & Transmission": ("#8B5CF6", "#262136", "#14161E"),
    "Body & Lighting": ("#06B6D4", "#1B2A33", "#12171D"),
    "Oils & Lubricants": ("#10B981", "#1B2C27", "#121817"),
    "EV Power & Thermal": ("#22C55E", "#192B22", "#111916"),
}

VEHICLE_PALETTES: dict[str, str] = {
    "Bike": "#FF6B1A",
    "Scooter": "#06B6D4",
    "Car": "#3B82F6",
    "SUV": "#F59E0B",
    "Auto-Rickshaw": "#10B981",
    "Truck": "#EF4444",
    "Tractor": "#84CC16",
    "EV": "#22C55E",
}


def _load_font(size: int, bold: bool = False) -> ImageFont.ImageFont:
    candidates = (
        ["C:/Windows/Fonts/segoeuib.ttf", "C:/Windows/Fonts/arialbd.ttf"]
        if bold
        else ["C:/Windows/Fonts/segoeui.ttf", "C:/Windows/Fonts/arial.ttf"]
    )
    for path in candidates:
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size)
            except Exception:
                pass
    return ImageFont.load_default()


def _draw_studio_backdrop(
    img: Image.Image,
    draw: ImageDraw.ImageDraw,
    accent: str,
    top_hex: str,
    bot_hex: str,
) -> None:
    w, h = img.size
    r1, g1, b1 = int(top_hex[1:3], 16), int(top_hex[3:5], 16), int(top_hex[5:7], 16)
    r2, g2, b2 = int(bot_hex[1:3], 16), int(bot_hex[3:5], 16), int(bot_hex[5:7], 16)
    for y in range(h):
        t = y / max(1, h - 1)
        r = int(r1 + (r2 - r1) * t)
        g = int(g1 + (g2 - g1) * t)
        b = int(b1 + (b2 - b1) * t)
        draw.line((0, y, w, y), fill=(r, g, b))

    # Subtle studio grid & radial highlight rings
    for gx in range(40, w, 48):
        draw.line((gx, 0, gx, h), fill="#1E232D", width=1)
    for gy in range(40, h, 48):
        draw.line((0, gy, w, gy), fill="#1E232D", width=1)

    cx, cy = w // 2, int(h * 0.42)
    draw.ellipse((cx - 190, cy - 160, cx + 190, cy + 160), fill="#181C24", outline=accent, width=2)
    draw.ellipse((cx - 145, cy - 125, cx + 145, cy + 125), fill="#1F242E", outline="#2F3747", width=2)


def _draw_part_graphic(draw: ImageDraw.ImageDraw, category: str, accent: str) -> None:
    cx, cy = 400, 248
    if "Brake" in category:
        # Ventilated disc rotor + caliper
        draw.ellipse((cx - 122, cy - 122, cx + 122, cy + 122), fill="#333B4A", outline="#D1D5DB", width=6)
        draw.ellipse((cx - 102, cy - 102, cx + 102, cy + 102), outline="#9CA3AF", width=3)
        for deg in range(0, 360, 20):
            rad = math.radians(deg)
            for rad_r in (72, 90):
                px, py = cx + int(rad_r * math.cos(rad)), cy + int(rad_r * math.sin(rad))
                draw.ellipse((px - 3, py - 3, px + 3, py + 3), fill="#11151C")
        draw.ellipse((cx - 46, cy - 46, cx + 46, cy + 46), fill="#1A1F28", outline=accent, width=6)
        draw.ellipse((cx - 18, cy - 18, cx + 18, cy + 18), fill="#0F1115", outline="#6B7280", width=3)
        # Performance caliper
        draw.pieslice((cx + 28, cy - 132, cx + 148, cy - 8), 285, 48, fill=accent, outline="#FFFFFF", width=2)
    elif "Filter" in category or "Engine" in category:
        # Spin-on filter canister with fluted top & gasket
        draw.rounded_rectangle((cx - 78, cy - 105, cx + 78, cy + 105), radius=24, fill="#2A313E", outline="#9CA3AF", width=4)
        draw.rectangle((cx - 78, cy - 35, cx + 78, cy + 30), fill=accent)
        for y in range(cy - 85, cy + 90, 26):
            draw.line((cx - 58, y, cx + 58, y), fill="#141820", width=3)
        draw.rounded_rectangle((cx - 56, cy - 126, cx + 56, cy - 98), radius=10, fill="#D1D5DB", outline="#4B5563", width=2)
        draw.ellipse((cx - 22, cy - 118, cx + 22, cy - 104), fill="#11151C")
    elif "Electrical" in category or "EV" in category:
        # High-voltage power module / battery pack
        draw.rounded_rectangle((cx - 115, cy - 78, cx + 115, cy + 88), radius=22, fill="#1E242E", outline=accent, width=5)
        draw.rounded_rectangle((cx - 95, cy - 58, cx + 95, cy + 68), radius=14, fill="#141820", outline="#374151", width=2)
        draw.rectangle((cx - 78, cy - 102, cx - 42, cy - 78), fill="#EF4444")
        draw.rectangle((cx + 42, cy - 102, cx + 78, cy - 78), fill="#3B82F6")
        draw.polygon(
            [(cx + 10, cy - 44), (cx - 26, cy + 8), (cx + 2, cy + 8), (cx - 10, cy + 52), (cx + 30, cy - 6), (cx + 2, cy - 6)],
            fill=accent,
        )
    elif "Suspension" in category:
        # Coil-over damper strut
        draw.rectangle((cx - 16, cy - 132, cx + 16, cy + 132), fill="#D1D5DB")
        draw.rounded_rectangle((cx - 30, cy + 12, cx + 30, cy + 102), radius=10, fill="#374151", outline="#9CA3AF", width=2)
        for i in range(-88, 30, 28):
            draw.line((cx - 54, cy + i, cx + 54, cy + i + 16), fill=accent, width=11)
        draw.ellipse((cx - 26, cy - 148, cx + 26, cy - 108), fill="#181B22", outline=accent, width=6)
        draw.ellipse((cx - 26, cy + 104, cx + 26, cy + 144), fill="#181B22", outline=accent, width=6)
    elif "Clutch" in category or "Transmission" in category:
        # Precision gear / sprocket & clutch plate
        for deg in range(0, 360, 30):
            rad = math.radians(deg)
            x1, y1 = cx + int(98 * math.cos(rad)), cy + int(98 * math.sin(rad))
            x2, y2 = cx + int(124 * math.cos(rad)), cy + int(124 * math.sin(rad))
            draw.line((x1, y1, x2, y2), fill=accent, width=14)
        draw.ellipse((cx - 105, cy - 105, cx + 105, cy + 105), fill="#2A313E", outline="#D1D5DB", width=6)
        draw.ellipse((cx - 58, cy - 58, cx + 58, cy + 58), fill="#141820", outline=accent, width=5)
        draw.ellipse((cx - 24, cy - 24, cx + 24, cy + 24), fill="#374151")
    elif "Oil" in category:
        # Synthetic lubricant bottle
        draw.rounded_rectangle((cx - 72, cy - 68, cx + 72, cy + 115), radius=24, fill="#262D3B", outline=accent, width=5)
        draw.polygon([(cx - 46, cy - 68), (cx - 18, cy - 126), (cx + 32, cy - 126), (cx + 52, cy - 68)], fill="#374151", outline=accent)
        draw.rounded_rectangle((cx - 50, cy - 22, cx + 50, cy + 72), radius=12, fill=accent)
        draw.ellipse((cx - 18, cy + 8, cx + 18, cy + 44), fill="#FFFFFF")
    elif "Body" in category or "Lighting" in category:
        # Bi-LED projector headlight housing
        draw.ellipse((cx - 110, cy - 110, cx + 110, cy + 110), fill="#1C222D", outline="#D1D5DB", width=6)
        draw.ellipse((cx - 82, cy - 82, cx + 82, cy + 82), outline=accent, width=5)
        draw.ellipse((cx - 46, cy - 46, cx + 46, cy + 46), fill=accent)
        draw.ellipse((cx - 22, cy - 22, cx + 22, cy + 22), fill="#FFFFFF")
    else:
        draw.ellipse((cx - 105, cy - 105, cx + 105, cy + 105), fill="#222731", outline=accent, width=8)
        draw.ellipse((cx - 55, cy - 55, cx + 55, cy + 55), fill=accent)


def _draw_vehicle_silhouette(draw: ImageDraw.ImageDraw, vtype: str, accent: str) -> None:
    cx, cy = 400, 260
    if vtype in ("Bike", "Scooter") or (vtype == "EV" and False):
        # Motorcycle / Scooter silhouette
        draw.ellipse((cx - 155, cy + 10, cx - 65, cy + 100), fill="#12151B", outline=accent, width=10)
        draw.ellipse((cx + 65, cy + 10, cx + 155, cy + 100), fill="#12151B", outline=accent, width=10)
        draw.line((cx - 110, cy + 55, cx - 20, cy - 20, cx + 80, cy - 20, cx + 110, cy + 55), fill="#E5E7EB", width=10)
        draw.polygon([(cx - 45, cy - 28), (cx + 15, cy - 48), (cx + 72, cy - 24), (cx + 10, cy + 25)], fill=accent)
        draw.line((cx + 75, cy - 58, cx + 110, cy + 55), fill="#9CA3AF", width=9)
    elif vtype in ("Truck", "Tractor"):
        # Heavy commercial / Tractor silhouette
        draw.rounded_rectangle((cx - 165, cy - 78, cx + 45, cy + 48), radius=14, fill="#2A313E", outline="#D1D5DB", width=4)
        draw.rounded_rectangle((cx + 52, cy - 52, cx + 155, cy + 48), radius=16, fill=accent, outline="#FFFFFF", width=3)
        draw.rectangle((cx + 78, cy - 34, cx + 138, cy + 2), fill="#12151B")
        draw.ellipse((cx - 135, cy + 20, cx - 65, cy + 90), fill="#12151B", outline=accent, width=10)
        draw.ellipse((cx + 68, cy + 20, cx + 138, cy + 90), fill="#12151B", outline=accent, width=10)
    elif vtype == "Auto-Rickshaw":
        draw.rounded_rectangle((cx - 110, cy - 75, cx + 95, cy + 45), radius=28, fill=accent, outline="#FFFFFF", width=3)
        draw.rectangle((cx - 88, cy - 52, cx + 42, cy - 2), fill="#12151B")
        draw.ellipse((cx - 115, cy + 22, cx - 55, cy + 82), fill="#12151B", outline="#E5E7EB", width=8)
        draw.ellipse((cx + 55, cy + 22, cx + 115, cy + 82), fill="#12151B", outline="#E5E7EB", width=8)
    else:
        # Car / SUV / EV car silhouette
        draw.polygon(
            [(cx - 165, cy + 35), (cx - 148, cy - 12), (cx - 75, cy - 68), (cx + 68, cy - 68), (cx + 145, cy - 12), (cx + 170, cy + 35)],
            fill=accent,
            outline="#F9FAFB",
            width=4,
        )
        draw.polygon(
            [(cx - 65, cy - 54), (cx + 58, cy - 54), (cx + 112, cy - 10), (cx - 98, cy - 10)],
            fill="#141820",
        )
        draw.ellipse((cx - 135, cy + 12, cx - 65, cy + 82), fill="#12151B", outline="#E5E7EB", width=9)
        draw.ellipse((cx + 65, cy + 12, cx + 135, cy + 82), fill="#12151B", outline="#E5E7EB", width=9)


def ensure_part_image_file(*, sku: str, name: str, brand: str, category: str) -> str:
    rel_path = f"parts/{sku}.png"
    full_path = Path(settings.MEDIA_ROOT) / rel_path
    full_path.parent.mkdir(parents=True, exist_ok=True)

    accent, top_bg, bot_bg = CATEGORY_PALETTES.get(category, ("#FF6B1A", "#222731", "#12151B"))
    img = Image.new("RGB", (800, 600), bot_bg)
    draw = ImageDraw.Draw(img)
    _draw_studio_backdrop(img, draw, accent, top_bg, bot_bg)
    _draw_part_graphic(draw, category, accent)

    font_brand = _load_font(21, bold=True)
    font_title = _load_font(26, bold=True)
    font_meta = _load_font(18, bold=False)

    draw.rounded_rectangle((40, 36, 285, 82), radius=14, fill=accent)
    draw.text((58, 46), brand[:18].upper(), fill="#FFFFFF", font=font_brand)

    draw.rounded_rectangle((568, 36, 760, 82), radius=14, fill="#12151B", outline="#2E3440", width=2)
    draw.text((590, 46), sku, fill="#F4F6F9", font=font_meta)

    draw.rounded_rectangle((40, 458, 760, 560), radius=22, fill="#12151B", outline="#2E3440", width=2)
    draw.text((64, 474), name[:44], fill="#F4F6F9", font=font_title)
    draw.text((64, 514), f"{category}  •  Genuine OEM Fitment", fill="#9CA3AF", font=font_meta)

    img.save(full_path, format="PNG")
    return rel_path


def ensure_vehicle_image_file(*, slug: str, brand: str, model: str, vtype: str) -> str:
    rel_path = f"vehicles/{slug}.png"
    full_path = Path(settings.MEDIA_ROOT) / rel_path
    full_path.parent.mkdir(parents=True, exist_ok=True)

    accent = VEHICLE_PALETTES.get(vtype, "#FF6B1A")
    img = Image.new("RGB", (800, 500), "#12151B")
    draw = ImageDraw.Draw(img)
    _draw_studio_backdrop(img, draw, accent, "#212733", "#101318")
    _draw_vehicle_silhouette(draw, vtype, accent)

    font_brand = _load_font(20, bold=True)
    font_title = _load_font(28, bold=True)

    draw.rounded_rectangle((38, 34, 230, 76), radius=14, fill=accent)
    draw.text((54, 44), vtype.upper(), fill="#FFFFFF", font=font_brand)

    draw.rounded_rectangle((38, 386, 762, 466), radius=20, fill="#12151B", outline="#2E3440", width=2)
    draw.text((62, 405), f"{brand} {model}"[:38], fill="#F4F6F9", font=font_title)

    img.save(full_path, format="PNG")
    return rel_path
