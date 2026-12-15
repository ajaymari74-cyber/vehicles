"""Pure normalization & alias helpers shared by models, dedupe, and seeders."""
from __future__ import annotations

import re

from django.utils.text import slugify

BRAND_ALIASES: dict[str, str] = {
    "hero": "Hero MotoCorp",
    "heromotocorp": "Hero MotoCorp",
    "heromotors": "Hero MotoCorp",
    "heromotorcorp": "Hero MotoCorp",
    "heroelectric": "Hero Electric",
    "honda": "Honda",
    "hondamotorcycle": "Honda",
    "hondamotorcycles": "Honda",
    "bajaj": "Bajaj",
    "bajajauto": "Bajaj",
    "tvs": "TVS",
    "tvsmotor": "TVS",
    "tvsmotors": "TVS",
    "tvsmotorcompany": "TVS",
    "royalenfield": "Royal Enfield",
    "re": "Royal Enfield",
    "yamaha": "Yamaha",
    "yamahamotor": "Yamaha",
    "indiayamaha": "Yamaha",
    "suzuki": "Suzuki",
    "suzukimotorcycle": "Suzuki",
    "ktm": "KTM",
    "ktmindia": "KTM",
    "husqvarna": "Husqvarna",
    "husqvarnamotorcycles": "Husqvarna",
    "jawa": "Jawa",
    "jawamotorcycles": "Jawa",
    "yezdi": "Yezdi",
    "triumph": "Triumph",
    "triumphmotorcycles": "Triumph",
    "harleydavidson": "Harley-Davidson",
    "bmw": "BMW Motorrad",
    "bmwmotorrad": "BMW Motorrad",
    "kawasaki": "Kawasaki",
    "indiakawasaki": "Kawasaki",
    "ola": "Ola Electric",
    "olaelectric": "Ola Electric",
    "ather": "Ather Energy",
    "atherenergy": "Ather Energy",
    "revolt": "Revolt Motors",
    "revoltmotors": "Revolt Motors",
    "revoltsmotors": "Revolt Motors",
    "tork": "Tork Motors",
    "torkmotors": "Tork Motors",
    "ultraviolette": "Ultraviolette Automotive",
    "ultravioletteautomotive": "Ultraviolette Automotive",
    "obenelectric": "Oben Electric",
    "oben": "Oben Electric",
    "matter": "Matter",
    "simpleenergy": "Simple Energy",
    "aprilia": "Aprilia",
    "benelli": "Benelli",
    "cfmoto": "CFMoto",
    "cyborg": "Cyborg",
    "ducati": "Ducati",
    "indianmotorcycle": "Indian Motorcycle",
    "komaki": "Komaki",
    "motomorini": "Moto Morini",
    "norton": "Norton",
    "qjmotor": "QJ Motor",
    "amoelectric": "AMO Electric",
    "ampere": "Ampere Electric",
    "ampereelectric": "Ampere Electric",
    "deltic": "Deltic",
    "esprinto": "E-Sprinto",
    "motoguzzi": "Moto Guzzi",
    "vespa": "Vespa",
    "zontes": "Zontes",
    "vida": "Vida",
}

CATEGORY_ALIASES: dict[str, str] = {
    "oillubricants": "oilslot",
    "engineoil": "engineoils",
    "engineoils": "engineoils",
    "tyretubes": "tyrestubes",
    "tyrestubes": "tyrestubes",
    "tyreswheelstubes": "tyreswheelstubes",
    "brakes": "braking",
    "brakepads": "braking",
    "brakingsuspensionparts": "brakingsuspensionparts",
    "electricals": "electronicelectricalaccessories",
}


def compact_norm(value: str) -> str:
    """Lowercase alphanumeric-only normalization after trimming & stripping punctuation."""
    return re.sub(r"[^a-z0-9]+", "", (value or "").strip().lower())


def clean_display_name(value: str) -> str:
    """Collapse repeated internal whitespace and trim edges."""
    return re.sub(r"\s+", " ", (value or "").strip())


def normalize_brand_key(name: str) -> tuple[str, str]:
    """Return (normalized_slug_key, canonical_display_name) for a brand string."""
    raw = clean_display_name(name)
    token = compact_norm(raw)
    canonical_name = BRAND_ALIASES.get(token, raw)
    return slugify(canonical_name) or token, canonical_name


def normalize_model_key(name: str) -> str:
    """Normalized slug key for a bike model within a brand."""
    raw = clean_display_name(name)
    return slugify(raw) or compact_norm(raw)


def normalize_category_key(name: str) -> str:
    """Normalized slug key for category or sub-category."""
    raw = clean_display_name(name)
    token = compact_norm(raw)
    if token in CATEGORY_ALIASES:
        return CATEGORY_ALIASES[token]
    return slugify(raw) or token
