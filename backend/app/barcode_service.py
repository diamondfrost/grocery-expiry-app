from datetime import date, datetime
import json
import re
from typing import Optional
import httpx
from sqlalchemy.orm import Session

from .brand_storage import match_brand_storage_standard
from .models import ProductCatalogCache
from .schemas import BarcodeLookupResponse, StorageLocation
from .shelf_life import recommend_storage_instructions, search_shelf_life

# Regional Singapore & common supermarket barcode fallback catalog
REGIONAL_SG_BARCODES: dict[str, dict] = {
    # Pokka Ice Lemon Tea (SG RTD teas)
    "8888196131110": {
        "name": "Pokka Ice Lemon Tea (500ml)",
        "brand": "Pokka",
        "category": "Beverages",
        "storage_location": "pantry",
        "storage_instructions": "Pokka standard: Store unopened bottles, cans, or packets in a cool, dry place away from direct sunlight and heat; chill before serving. Refrigerate promptly at ≤4°C (40°F) after opening and consume within 2–3 days.",
        "does_not_expire": False,
    },
    "8888196111013": {
        "name": "Pokka Ice Lemon Tea (300ml Can)",
        "brand": "Pokka",
        "category": "Beverages",
        "storage_location": "pantry",
        "storage_instructions": "Pokka standard: Store unopened bottles, cans, or packets in a cool, dry place away from direct sunlight and heat; chill before serving. Refrigerate promptly at ≤4°C (40°F) after opening and consume within 2–3 days.",
        "does_not_expire": False,
    },
    "8888196131011": {
        "name": "Pokka Ice Lemon Tea (1.5L)",
        "brand": "Pokka",
        "category": "Beverages",
        "storage_location": "pantry",
        "storage_instructions": "Pokka standard: Store unopened bottles, cans, or packets in a cool, dry place away from direct sunlight and heat; chill before serving. Refrigerate promptly at ≤4°C (40°F) after opening and consume within 2–3 days.",
        "does_not_expire": False,
    },
    "8888196171017": {
        "name": "Pokka Ice Lemon Tea (250ml Packet)",
        "brand": "Pokka",
        "category": "Beverages",
        "storage_location": "pantry",
        "storage_instructions": "Pokka standard: Store unopened bottles, cans, or packets in a cool, dry place away from direct sunlight and heat; chill before serving. Refrigerate promptly at ≤4°C (40°F) after opening and consume within 2–3 days.",
        "does_not_expire": False,
    },
    # Ruffles Potato Chips (US-imported & SG variants)
    "0028400097581": {
        "name": "Ruffles Original Potato Chips",
        "brand": "Ruffles",
        "category": "Pantry & Dry Goods",
        "storage_location": "pantry",
        "storage_instructions": "Ruffles/Frito-Lay/Calbee standard: Store unopened bags in a cool, dry pantry away from direct sunlight and heat. After opening, press out excess air and reseal the bag tightly with a clip (or transfer to an airtight container) to keep chips crisp.",
        "does_not_expire": False,
    },
    "0028400589277": {
        "name": "Ruffles Cheddar & Sour Cream Potato Chips",
        "brand": "Ruffles",
        "category": "Pantry & Dry Goods",
        "storage_location": "pantry",
        "storage_instructions": "Ruffles/Frito-Lay/Calbee standard: Store unopened bags in a cool, dry pantry away from direct sunlight and heat. After opening, press out excess air and reseal the bag tightly with a clip (or transfer to an airtight container) to keep chips crisp.",
        "does_not_expire": False,
    },
    "0028400040112": {
        "name": "Ruffles Sour Cream & Onion Potato Chips",
        "brand": "Ruffles",
        "category": "Pantry & Dry Goods",
        "storage_location": "pantry",
        "storage_instructions": "Ruffles/Frito-Lay/Calbee standard: Store unopened bags in a cool, dry pantry away from direct sunlight and heat. After opening, press out excess air and reseal the bag tightly with a clip (or transfer to an airtight container) to keep chips crisp.",
        "does_not_expire": False,
    },
    "0028400199612": {
        "name": "Ruffles Flamin' Hot Potato Chips",
        "brand": "Ruffles",
        "category": "Pantry & Dry Goods",
        "storage_location": "pantry",
        "storage_instructions": "Ruffles/Frito-Lay/Calbee standard: Store unopened bags in a cool, dry pantry away from direct sunlight and heat. After opening, press out excess air and reseal the bag tightly with a clip (or transfer to an airtight container) to keep chips crisp.",
        "does_not_expire": False,
    },
    "8888056901013": {
        "name": "Ruffles Potato Chips",
        "brand": "Ruffles",
        "category": "Pantry & Dry Goods",
        "storage_location": "pantry",
        "storage_instructions": "Ruffles/Frito-Lay/Calbee standard: Store unopened bags in a cool, dry pantry away from direct sunlight and heat. After opening, press out excess air and reseal the bag tightly with a clip (or transfer to an airtight container) to keep chips crisp.",
        "does_not_expire": False,
    },
    # Yeo's Chrysanthemum Tea
    "8888010101121": {
        "name": "Yeo's Chrysanthemum Tea",
        "brand": "Yeo's",
        "category": "Beverages",
        "storage_location": "pantry",
        "storage_instructions": "Yeo's standard: Store unopened packets, cans, or bottles in a cool, dry place away from direct sunlight; shake well and chill before serving. Refrigerate at ≤4°C (40°F) after opening and consume within 2–3 days.",
        "does_not_expire": False,
    },
    # Milo
    "8888002010539": {
        "name": "Milo Activ-Go Chocolate Malt Powder",
        "brand": "Milo",
        "category": "Beverages",
        "storage_location": "pantry",
        "storage_instructions": "Milo Powder standard: Store tin or refill pouch in a cool, dry cupboard away from heat and humidity. Always use a clean, completely dry spoon and reseal the lid or pouch tightly (or transfer to an airtight container) immediately after use to prevent clumping.",
        "does_not_expire": False,
    },
    # Marigold HL Milk
    "8888026200016": {
        "name": "Marigold HL Milk",
        "brand": "Marigold",
        "category": "Dairy & Eggs",
        "storage_location": "fridge",
        "storage_instructions": "Marigold chilled dairy standard: Keep continuously refrigerated at 2–4°C (36–40°F) on an interior fridge shelf even before opening; do not freeze. Shake well before pouring, recap tightly, and consume within 3–5 days of opening.",
        "does_not_expire": False,
    },
    # Meiji Fresh Milk
    "8850329111119": {
        "name": "Meiji Fresh Milk",
        "brand": "Meiji",
        "category": "Dairy & Eggs",
        "storage_location": "fridge",
        "storage_instructions": "Meiji chilled dairy standard: Keep continuously refrigerated at 2–4°C (36–40°F) on an interior fridge shelf (not the warmer door) even before opening; do not freeze. Recap tightly after each use and consume within 3–5 days of opening.",
        "does_not_expire": False,
    },
    # Calbee Potato Chips
    "4901330502881": {
        "name": "Calbee Potato Chips",
        "brand": "Calbee",
        "category": "Pantry & Dry Goods",
        "storage_location": "pantry",
        "storage_instructions": "Ruffles/Frito-Lay/Calbee standard: Store unopened bags in a cool, dry pantry away from direct sunlight and heat. After opening, press out excess air and reseal the bag tightly with a clip (or transfer to an airtight container) to keep chips crisp.",
        "does_not_expire": False,
    },
}

# Built-in sample catalog so users can test common demo & regional SG barcodes offline as Step 1 before scanning the expiry date
SAMPLE_BARCODES: dict[str, dict] = {
    "0049000042566": {
        "name": "Coca-Cola Zero Sugar",
        "brand": "Coca-Cola",
        "category": "Beverages",
        "storage_location": "pantry",
        "storage_instructions": "Store unopened cans/bottles in a cool, dry place away from sunlight; chill in the fridge before serving.",
        "does_not_expire": False,
    },
    "3017620422003": {
        "name": "Nutella Hazelnut Spread",
        "brand": "Ferrero",
        "category": "Pantry & Dry Goods",
        "storage_location": "pantry",
        "storage_instructions": "Store at room temperature (18–24°C) in a cool, dry cupboard. Do not refrigerate, as chilling hardens the spread.",
        "does_not_expire": False,
    },
    "0016000275287": {
        "name": "Honey Nut Cheerios",
        "brand": "General Mills",
        "category": "Pantry & Dry Goods",
        "storage_location": "pantry",
        "storage_instructions": "Roll down the inner bag liner tightly after each use and store in a cool, dry pantry to maintain crunch.",
        "does_not_expire": False,
    },
    "0021130126026": {
        "name": "Organic Whole Milk",
        "brand": "Signature Organic",
        "category": "Dairy & Eggs",
        "storage_location": "fridge",
        "storage_instructions": "Keep refrigerated at or below 4°C (40°F) on an interior shelf rather than the door; consume within 5–7 days of opening.",
        "does_not_expire": False,
    },
    **REGIONAL_SG_BARCODES,
}


def _barcode_variants(code: str) -> list[str]:
    """Generate normalized barcode variants to handle UPC-A (12) <-> EAN-13 (13) leading-zero mismatches."""
    raw = (code or "").strip()
    if not raw:
        return []

    compact = re.sub(r"[\s-]+", "", raw)
    if not re.fullmatch(r"\d{6,14}", compact):
        return [raw]

    variants: list[str] = []

    def _add(val: str) -> None:
        if val and val not in variants:
            variants.append(val)

    _add(compact)

    # 12-digit UPC-A <-> 13-digit EAN-13 (and 14-digit GTIN-14) leading-zero equivalents
    if len(compact) == 12:
        _add("0" + compact)
    elif len(compact) == 13 and compact.startswith("0"):
        _add(compact[1:])
    elif len(compact) == 14 and compact.startswith("0"):
        _add(compact[1:])
        if compact.startswith("00"):
            _add(compact[2:])

    # Stripped leading zeros (e.g. 0028400097581 <-> 28400097581) and padded UPC-A / EAN-13
    stripped = compact.lstrip("0")
    if len(stripped) >= 8:
        if len(compact) < 12:
            _add(compact.zfill(12))
        if len(compact) < 13:
            _add(compact.zfill(13))
        _add(stripped)

    return variants


def _clean_product_name(name: str, code: Optional[str] = None) -> str:
    """Remove accidental barcode digits prepended to a product name."""
    cleaned = re.sub(r"\s+", " ", (name or "").strip())
    if not cleaned:
        return ""

    if code:
        code_clean = code.strip()
        if code_clean and re.fullmatch(r"\d{6,14}", code_clean):
            stripped = re.sub(
                rf"^{re.escape(code_clean)}\s*[-:|/]?\s+",
                "",
                cleaned,
            ).strip()
            if stripped:
                cleaned = stripped

    # Strip any generic leading 8–14 digit barcode prefix followed by whitespace/separator
    stripped_generic = re.sub(r"^\d{8,14}\s*[-:|/]?\s+", "", cleaned).strip()
    if stripped_generic:
        cleaned = stripped_generic

    return cleaned


def _extract_off_storage(
    prod: dict,
) -> tuple[Optional[StorageLocation], Optional[str], Optional[str]]:
    """Extract (inferred_location, official_conservation_text, label_based_tip) from Open Food Facts product payload."""
    raw_text = (
        prod.get("conservation_conditions_en")
        or prod.get("conservation_conditions")
        or prod.get("storage_conditions_en")
        or prod.get("storage_conditions")
        or ""
    )
    off_text = re.sub(r"\s+", " ", str(raw_text)).strip() or None

    raw_labels = prod.get("labels_tags") or []
    labels_joined = " ".join(str(tag).lower() for tag in raw_labels)
    text_lower = (off_text or "").lower()

    inferred_loc: Optional[StorageLocation] = None
    label_tip: Optional[str] = None

    # 1. Frozen indicators
    if any(
        tok in labels_joined
        for tok in ("frozen", "deep-frozen", "keep-frozen", "surgele", "congele")
    ) or any(
        phrase in text_lower
        for phrase in ("keep frozen", "store frozen", "-18°c", "-18 c", "0°f", "in the freezer")
    ):
        inferred_loc = "freezer"
        label_tip = (
            "Keep frozen solid at or below -18°C (0°F) until ready to use; "
            "do not refreeze once thawed."
        )
    # 2. UHT / Shelf-stable / Aseptic indicators (must check before "refrigerate after opening")
    elif any(
        tok in labels_joined
        for tok in ("uht", "shelf-stable", "aseptic", "ambient", "store-at-room-temperature")
    ) or any(
        phrase in text_lower
        for phrase in (
            "cool, dry",
            "cool dry",
            "room temperature",
            "ambient",
            "before opening",
            "refrigerate after opening",
            "keep refrigerated after opening",
            "once opened",
        )
    ):
        inferred_loc = "pantry"
        if any(tok in labels_joined for tok in ("uht", "aseptic")):
            label_tip = (
                "UHT/aseptic shelf-stable: Store unopened in a cool, dry pantry at room temperature; "
                "refrigerate at ≤4°C (40°F) after opening and consume within 5–7 days."
            )
        elif "shelf-stable" in labels_joined or "ambient" in labels_joined:
            label_tip = (
                "Shelf-stable: Store unopened in a cool, dry pantry away from heat and sunlight; "
                "refrigerate after opening if required by the label."
            )
    # 3. Always-refrigerated / chilled indicators
    elif any(
        tok in labels_joined
        for tok in ("keep-refrigerated", "refrigerated", "keep-chilled", "chilled", "fresh-product")
    ) or any(
        phrase in text_lower
        for phrase in (
            "keep refrigerated",
            "keep chilled",
            "store in the fridge",
            "store in a refrigerator",
            "2°c",
            "4°c",
            "40°f",
        )
    ):
        inferred_loc = "fridge"
        label_tip = (
            "Keep continuously refrigerated at 1–4°C (34–40°F) on an interior shelf; "
            "reseal tightly after opening and consume by the printed date."
        )

    return inferred_loc, off_text, label_tip


def _parse_flexible_date(raw: str) -> Optional[date]:
    raw = raw.strip()
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%d-%m-%Y", "%d/%m/%Y", "%y%m%d"):
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
    return None


def _try_parse_qr_payload(code: str) -> Optional[BarcodeLookupResponse]:
    """Parse structured QR payloads (JSON, GS1 Digital Link, or key:value pairs)."""
    text = code.strip()

    # 1. JSON payload e.g. {"name":"Whole Milk","brand":"Horizon","expiry":"2026-12-15"}
    if text.startswith("{") and text.endswith("}"):
        try:
            data = json.loads(text)
            if isinstance(data, dict) and (data.get("name") or data.get("product")):
                name = _clean_product_name(str(data.get("name") or data.get("product")))
                brand = str(data.get("brand") or "").strip() or None
                category_raw = str(data.get("category") or "").strip()
                shelf_info = search_shelf_life(name, limit=1)
                category = (
                    category_raw
                    if category_raw
                    else (shelf_info.best_match.category if shelf_info.best_match else "Other")
                )
                does_not_expire = bool(data.get("does_not_expire", False))
                exp_raw = data.get("expiry_date") or data.get("expiry") or data.get("exp")
                exp_date = _parse_flexible_date(str(exp_raw)) if exp_raw else None

                rec_loc, rec_tips = recommend_storage_instructions(name, category, brand=brand)
                custom_instructions = str(data.get("storage_instructions") or "").strip() or rec_tips

                return BarcodeLookupResponse(
                    found=True,
                    code=code,
                    code_type="qr",
                    name=name,
                    brand=brand,
                    category=category,
                    storage_location=rec_loc,
                    storage_instructions=custom_instructions,
                    embedded_expiry_date=exp_date,
                    does_not_expire=does_not_expire,
                    source="qr_payload",
                    message=(
                        "Decoded product and expiry date from QR code."
                        if exp_date
                        else "Decoded product details from QR code. Next, scan the expiry date on the package."
                    ),
                )
        except json.JSONDecodeError:
            pass

    # 2. GS1 Digital Link QR URL e.g. https://example.com/01/09506000134352/17/261225
    gs1_gtin = re.search(r"/01/(\d{8,14})", text)
    if gs1_gtin:
        gtin = gs1_gtin.group(1)
        gs1_exp = re.search(r"/17/(\d{6})", text)
        exp_date = _parse_flexible_date(gs1_exp.group(1)) if gs1_exp else None
        return BarcodeLookupResponse(
            found=False,
            code=gtin,
            code_type="qr",
            embedded_expiry_date=exp_date,
            source="gs1_qr",
        )

    # 3. Key-value text QR e.g. "Name: Sourdough Bread | Brand: Tartine | Expiry: 2026-12-10"
    kv_pairs: dict[str, str] = {}
    for chunk in re.split(r"[\n|;]+", text):
        if ":" in chunk:
            k, v = chunk.split(":", 1)
            kv_pairs[k.strip().lower()] = v.strip()
    if "name" in kv_pairs or "product" in kv_pairs:
        name = _clean_product_name(kv_pairs.get("name") or kv_pairs.get("product") or "")
        brand = kv_pairs.get("brand")
        exp_raw = kv_pairs.get("expiry") or kv_pairs.get("exp") or kv_pairs.get("expiry_date")
        exp_date = _parse_flexible_date(exp_raw) if exp_raw else None
        shelf_info = search_shelf_life(name, limit=1)
        category = shelf_info.best_match.category if shelf_info.best_match else "Other"
        rec_loc, rec_tips = recommend_storage_instructions(name, category, brand=brand)
        storage_instr = kv_pairs.get("storage") or kv_pairs.get("storage_instructions") or rec_tips
        return BarcodeLookupResponse(
            found=True,
            code=code,
            code_type="qr",
            name=name,
            brand=brand,
            category=category,
            storage_location=rec_loc,
            storage_instructions=storage_instr,
            embedded_expiry_date=exp_date,
            source="qr_payload",
            message=(
                "Decoded product and expiry date from QR text."
                if exp_date
                else "Decoded product details from QR text. Next, scan the expiry date."
            ),
        )

    return None


def _infer_category_from_off(categories_tags: list[str], name: str) -> str:
    joined = " ".join(categories_tags).lower() + " " + name.lower()
    if any(k in joined for k in ["dairy", "milk", "cheese", "yogurt", "yoghurt", "butter", "egg"]):
        return "Dairy & Eggs"
    if any(k in joined for k in ["bread", "bakery", "biscuit", "pastry", "bagel", "tortilla"]):
        return "Bakery & Bread"
    if any(k in joined for k in ["meat", "poultry", "chicken", "beef", "pork", "ham", "sausage"]):
        return "Meat & Poultry"
    if any(k in joined for k in ["fish", "seafood", "salmon", "tuna", "shrimp"]):
        return "Seafood"
    if any(k in joined for k in ["beverage", "drink", "soda", "juice", "water", "coffee", "tea"]):
        return "Beverages"
    if any(k in joined for k in ["frozen", "ice-cream", "ice cream"]):
        return "Frozen"
    if any(k in joined for k in ["fruit", "apple", "banana", "berry", "orange"]):
        return "Produce - Fruits"
    if any(k in joined for k in ["vegetable", "salad", "spinach", "carrot", "broccoli"]):
        return "Produce - Vegetables"
    if any(k in joined for k in ["sauce", "condiment", "ketchup", "mustard", "mayo", "dressing"]):
        return "Condiments"
    return "Pantry & Dry Goods"


def _valid_storage(loc: Optional[str], fallback: StorageLocation = "pantry") -> StorageLocation:
    if loc in ("fridge", "freezer", "pantry", "counter"):
        return loc  # type: ignore[return-value]
    return fallback


def _resolve_storage_for_product(
    name: str,
    brand: Optional[str],
    category: str,
    off_loc: Optional[StorageLocation] = None,
    off_storage_text: Optional[str] = None,
    off_label_tip: Optional[str] = None,
) -> tuple[StorageLocation, str]:
    brand_match = match_brand_storage_standard(name=name, brand=brand, category=category)
    fallback_loc, fallback_tips = recommend_storage_instructions(name, category, brand=brand)

    # Prioritize exact brand+product standard, then official OFF package conservation conditions,
    # then OFF label-tag guidance, then local item/category rules.
    if brand_match and brand_match.is_specific:
        return brand_match.recommended_storage, brand_match.instructions
    if off_storage_text:
        final_loc = off_loc or (brand_match.recommended_storage if brand_match else fallback_loc)
        return final_loc, off_storage_text
    if brand_match:
        return brand_match.recommended_storage, brand_match.instructions
    if off_label_tip:
        return off_loc or fallback_loc, off_label_tip
    return off_loc or fallback_loc, fallback_tips


async def _lookup_openfoodfacts(
    client: httpx.AsyncClient, variants: list[str]
) -> Optional[dict]:
    """Query regional Singapore Open Food Facts first, then global Open Food Facts across barcode variants."""
    endpoints = (
        "https://sg.openfoodfacts.org/api/v2/product",
        "https://world.openfoodfacts.org/api/v2/product",
    )
    for base_url in endpoints:
        for variant in variants:
            try:
                resp = await client.get(
                    f"{base_url}/{variant}.json",
                    headers={"User-Agent": "FreshKeepGroceryTracker/1.0"},
                )
                if resp.status_code != 200:
                    continue
                payload = resp.json()
                if payload.get("status") != 1 or not payload.get("product"):
                    continue
                prod = payload["product"]
                raw_name = (
                    prod.get("product_name_en")
                    or prod.get("product_name")
                    or prod.get("product_name_sg")
                    or prod.get("generic_name_en")
                    or prod.get("generic_name")
                    or ""
                ).strip()
                name = _clean_product_name(raw_name, code=variant)
                if not name:
                    continue
                brand_raw = (prod.get("brands") or "").strip()
                brand = brand_raw.split(",")[0].strip() if brand_raw else None
                image_url = prod.get("image_front_small_url") or prod.get("image_url")
                cats = prod.get("categories_tags") or []
                off_loc, off_storage_text, off_label_tip = _extract_off_storage(prod)
                return {
                    "name": name,
                    "brand": brand,
                    "category": _infer_category_from_off(cats, name),
                    "image_url": image_url,
                    "off_loc": off_loc,
                    "off_storage_text": off_storage_text,
                    "off_label_tip": off_label_tip,
                    "source": "openfoodfacts",
                }
            except (httpx.HTTPError, ValueError):
                continue
    return None


async def _lookup_upcitemdb(
    client: httpx.AsyncClient, variants: list[str]
) -> Optional[dict]:
    """Secondary free barcode lookup via UPCitemdb trial endpoint for US/international & SG-imported items."""
    for variant in variants:
        try:
            resp = await client.get(
                "https://api.upcitemdb.com/prod/trial/lookup",
                params={"upc": variant},
                headers={"User-Agent": "FreshKeepGroceryTracker/1.0", "Accept": "application/json"},
                timeout=4.0,
            )
            if resp.status_code != 200:
                continue
            payload = resp.json()
            items = payload.get("items") or []
            if not isinstance(items, list) or not items:
                continue
            item = items[0]
            if not isinstance(item, dict):
                continue
            raw_name = str(item.get("title") or "").strip()
            name = _clean_product_name(raw_name, code=variant)
            if not name:
                continue
            brand = str(item.get("brand") or "").strip() or None
            cat_raw = str(item.get("category") or "").strip()
            images = item.get("images") or []
            image_url = (
                images[0]
                if isinstance(images, list) and images and isinstance(images[0], str)
                else None
            )
            return {
                "name": name,
                "brand": brand,
                "category": _infer_category_from_off([cat_raw] if cat_raw else [], name),
                "image_url": image_url,
                "off_loc": None,
                "off_storage_text": None,
                "off_label_tip": None,
                "source": "upcitemdb",
            }
        except (httpx.HTTPError, ValueError):
            continue
    return None


async def lookup_code(code: str, db: Session) -> BarcodeLookupResponse:
    cleaned = code.strip()
    compact_digits = re.sub(r"[\s-]+", "", cleaned)
    is_numeric_barcode = bool(re.fullmatch(r"\d{6,14}", compact_digits))
    if is_numeric_barcode:
        cleaned = compact_digits
    inferred_type = "barcode" if is_numeric_barcode else "qr"
    embedded_expiry: Optional[date] = None

    # 1. Check structured QR payload first if non-numeric
    if not is_numeric_barcode:
        qr_parsed = _try_parse_qr_payload(cleaned)
        if qr_parsed:
            if qr_parsed.found:
                return qr_parsed
            # GS1 QR extracted an inner GTIN barcode + optional embedded expiry date
            cleaned = qr_parsed.code
            embedded_expiry = qr_parsed.embedded_expiry_date
            inferred_type = "qr"

    variants = _barcode_variants(cleaned)

    # 2. Check user's local ProductCatalogCache across all normalized barcode variants
    cached_rows = (
        db.query(ProductCatalogCache)
        .filter(ProductCatalogCache.code.in_(variants))
        .all()
        if variants
        else []
    )
    cached = next((row for row in cached_rows if row.code == cleaned), None) or (
        cached_rows[0] if cached_rows else None
    )
    if cached:
        clean_cached_name = _clean_product_name(cached.name, code=cleaned) or cached.name
        rec_loc, rec_tips = recommend_storage_instructions(
            clean_cached_name, cached.category, brand=cached.brand
        )
        storage_loc = _valid_storage(cached.storage_location, rec_loc)
        storage_instr = cached.storage_instructions or rec_tips
        return BarcodeLookupResponse(
            found=True,
            code=cleaned,
            code_type=inferred_type,
            name=clean_cached_name,
            brand=cached.brand,
            category=cached.category,
            storage_location=storage_loc,
            storage_instructions=storage_instr,
            image_url=cached.image_url,
            embedded_expiry_date=embedded_expiry,
            does_not_expire=cached.default_does_not_expire,
            source=cached.source,
            message=(
                "Loaded product from your saved catalog. Now scan the expiry date on the package!"
                if not cached.default_does_not_expire and not embedded_expiry
                else "Loaded product from your saved catalog."
            ),
        )

    # 3. Query Open Food Facts (regional SG -> global) and UPCitemdb fallback for numeric barcodes
    if re.fullmatch(r"\d{6,14}", cleaned) and variants:
        async with httpx.AsyncClient(timeout=4.0) as client:
            remote_hit = await _lookup_openfoodfacts(client, variants)
            if not remote_hit:
                remote_hit = await _lookup_upcitemdb(client, variants)

        if remote_hit:
            name = remote_hit["name"]
            brand = remote_hit["brand"]
            category = remote_hit["category"]
            image_url = remote_hit["image_url"]
            source = remote_hit["source"]

            shelf_match = search_shelf_life(name, limit=1)
            does_not_exp = bool(
                shelf_match.best_match and shelf_match.best_match.does_not_expire_option
            )
            final_loc, storage_instructions = _resolve_storage_for_product(
                name=name,
                brand=brand,
                category=category,
                off_loc=remote_hit["off_loc"],
                off_storage_text=remote_hit["off_storage_text"],
                off_label_tip=remote_hit["off_label_tip"],
            )

            # Cache product metadata & storage instructions locally
            db_entry = ProductCatalogCache(
                code=cleaned,
                name=name,
                brand=brand,
                category=category,
                storage_location=final_loc,
                storage_instructions=storage_instructions,
                default_does_not_expire=does_not_exp,
                image_url=image_url,
                source=source,
            )
            db.merge(db_entry)
            db.commit()

            source_label = "Open Food Facts" if source == "openfoodfacts" else "UPCitemdb"
            return BarcodeLookupResponse(
                found=True,
                code=cleaned,
                code_type=inferred_type,
                name=name,
                brand=brand,
                category=category,
                storage_location=final_loc,
                storage_instructions=storage_instructions,
                image_url=image_url,
                embedded_expiry_date=embedded_expiry,
                does_not_expire=does_not_exp,
                source=source,
                message=f"Found product via {source_label}. Next, scan the expiry date printed on the package!",
            )

    # 4. Check built-in offline sample & regional Singapore barcodes across all variants
    for variant in variants:
        if variant in SAMPLE_BARCODES:
            sample = SAMPLE_BARCODES[variant]
            sample_name = _clean_product_name(sample["name"], code=variant)
            sample_brand = sample.get("brand")
            rec_loc, rec_tips = recommend_storage_instructions(
                sample_name, sample["category"], brand=sample_brand
            )
            return BarcodeLookupResponse(
                found=True,
                code=cleaned,
                code_type=inferred_type,
                name=sample_name,
                brand=sample_brand,
                category=sample["category"],
                storage_location=_valid_storage(sample.get("storage_location"), rec_loc),
                storage_instructions=rec_tips or sample.get("storage_instructions"),
                embedded_expiry_date=embedded_expiry,
                does_not_expire=sample["does_not_expire"],
                source="builtin_catalog",
                message="Matched product barcode! Next, scan the printed expiry date on the package.",
            )

    _, fallback_tips = recommend_storage_instructions("", "Other")
    return BarcodeLookupResponse(
        found=False,
        code=cleaned,
        code_type=inferred_type,
        storage_location="pantry",
        storage_instructions=fallback_tips,
        embedded_expiry_date=embedded_expiry,
        message="Barcode recorded (not in catalog yet). Next, scan the expiry date on the package, then enter product name & brand!",
    )
