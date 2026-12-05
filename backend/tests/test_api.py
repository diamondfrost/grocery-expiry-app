import atexit
from datetime import date, timedelta
import json
import os
import tempfile
from urllib.parse import quote

import pytest

# Point to an isolated temp SQLite DB before importing the app
_tmp_db = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
_tmp_db.close()
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp_db.name}"
atexit.register(lambda: os.path.exists(_tmp_db.name) and os.unlink(_tmp_db.name))

from fastapi.testclient import TestClient  # noqa: E402
from backend.app.barcode_service import _clean_product_name  # noqa: E402
from backend.app.main import app  # noqa: E402


def test_full_grocery_workflows():
    with TestClient(app) as client:
        # 1. Health check
        resp = client.get("/api/health")
        assert resp.status_code == 200
        assert resp.json()["status"] == "ok"

        # 2. Step 1 Barcode Lookup: returns product + storage_instructions (NO guessed typical shelf life!)
        sample_code = "3017620422003"
        res_sample = client.get(f"/api/barcode/{sample_code}")
        assert res_sample.status_code == 200
        sample_body = res_sample.json()
        assert sample_body["found"] is True
        assert sample_body["name"] == "Nutella Hazelnut Spread"
        assert sample_body["embedded_expiry_date"] is None
        assert "typical_shelf_life_days" not in sample_body
        assert sample_body["storage_instructions"]

        # 3. Step 2 Separate Expiry Date Scan (OCR): prioritizes EXP over MFG and parses printed dates
        ocr_res = client.post(
            "/api/ocr/expiry-date",
            json={
                "image_base64": None,
                "client_ocr_text": "LOT 8921 MFG 01/10/2026 BEST BEFORE 20 DEC 2026",
            },
        )
        assert ocr_res.status_code == 200
        ocr_body = ocr_res.json()
        assert ocr_body["detected"] is True
        assert ocr_body["expiry_date"] == "2026-12-20"

        # 4. Unknown barcode -> Step 2 Expiry Scan -> Save with scanned expiry & custom storage instructions
        unknown_code = "9991112223334"
        res_unknown = client.get(f"/api/barcode/{unknown_code}")
        assert res_unknown.status_code == 200
        assert res_unknown.json()["found"] is False
        assert res_unknown.json()["storage_instructions"] is not None

        scanned_exp = (date.today() + timedelta(days=2)).isoformat()
        created = client.post(
            "/api/items",
            json={
                "barcode": unknown_code,
                "code_type": "barcode",
                "name": "Local Farm Whole Milk",
                "brand": "Green Pastures",
                "category": "Dairy & Eggs",
                "storage_location": "fridge",
                "storage_instructions": "Keep chilled at 2–4°C on interior fridge shelf; consume within 5 days of opening.",
                "quantity": 1,
                "unit": "carton",
                "does_not_expire": False,
                "expiry_date": scanned_exp,
                "expiry_scanned": True,
                "save_to_catalog": True,
            },
        )
        assert created.status_code == 201
        created_data = created.json()
        assert created_data["expiry_scanned"] is True
        assert created_data["expiry_date"] == scanned_exp
        assert "2–4°C" in created_data["storage_instructions"]
        assert created_data["expiry_status"] == "expiring_soon"

        # Re-scanning that barcode loads saved product & storage instructions, leaving expiry_date for the new package scan!
        res_cached = client.get(f"/api/barcode/{unknown_code}")
        assert res_cached.status_code == 200
        cached_body = res_cached.json()
        assert cached_body["found"] is True
        assert cached_body["brand"] == "Green Pastures"
        assert "2–4°C" in cached_body["storage_instructions"]
        assert cached_body["embedded_expiry_date"] is None

        # 5. Non-expiring product STILL preserves and returns Storage Instructions!
        non_exp = client.post(
            "/api/items",
            json={
                "code_type": "manual",
                "name": "Pure Raw Honey",
                "brand": "Wildflower",
                "category": "Pantry & Dry Goods",
                "storage_location": "pantry",
                "quantity": 1,
                "unit": "bottle",
                "does_not_expire": True,
                "expiry_date": "2027-01-01",
            },
        )
        assert non_exp.status_code == 201
        non_exp_body = non_exp.json()
        assert non_exp_body["does_not_expire"] is True
        assert non_exp_body["expiry_date"] is None
        assert non_exp_body["expiry_scanned"] is False
        assert non_exp_body["storage_instructions"]  # auto-filled from honey guidelines!

        # 6. Storage instruction suggestion endpoint works for branded & unbranded items
        sug = client.get(
            "/api/storage-instructions/suggest?name=Raw%20Chicken&category=Meat%20%26%20Poultry"
        )
        assert sug.status_code == 200
        assert sug.json()["storage_location"] == "fridge"
        assert "bottom shelf" in sug.json()["storage_instructions"].lower()

        # 7. Unbranded Vision Detection & Shelf-Life Search still work for unbranded items
        vision_res = client.post(
            "/api/vision/detect",
            json={
                "image_base64": None,
                "client_predictions": [
                    {"label": "French loaf", "confidence": 0.88},
                ],
            },
        )
        assert vision_res.status_code == 200
        assert vision_res.json()["detected"] is True

        bread_shelf = client.get("/api/shelf-life/search?q=bread").json()
        assert bread_shelf["best_match"] is not None
        assert bread_shelf["suggested_storage_instructions"] is not None

        # 8. Expiry Reminder generated for expiring_soon item
        notifs = client.get("/api/notifications").json()
        assert any("Local Farm Whole Milk" in n["title"] for n in notifs)


@pytest.mark.parametrize(
    ("ocr_text", "expected_date"),
    [
        ("2O26-l2-2O", "2026-12-20"),
        ("EXP 20 OEC 26", "2026-12-20"),
        ("BB 20261225", "2026-12-25"),
        ("BBE 11.27", "2027-11-30"),
        ("MFG 01/05/2026 EXP 15/11/2026", "2026-11-15"),
        ("LOT 4221 PROD 2026-01-15 BEST BEFORE 2O26-l2-2O", "2026-12-20"),
    ],
)
def test_noisy_ocr_expiry_date_parsing(ocr_text: str, expected_date: str):
    with TestClient(app) as client:
        resp = client.post(
            "/api/ocr/expiry-date",
            json={"image_base64": None, "client_ocr_text": ocr_text},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["detected"] is True
        assert body["expiry_date"] == expected_date


@pytest.mark.parametrize(
    ("name", "brand", "category", "expected_loc", "required_phrases"),
    [
        (
            "Nutella Hazelnut Spread",
            "Ferrero",
            "Pantry & Dry Goods",
            "pantry",
            ["room temperature", "do not refrigerate"],
        ),
        (
            "Tomato Ketchup",
            "Heinz",
            "Condiments",
            "pantry",
            ["refrigerate", "after opening"],
        ),
        (
            "Soy Sauce",
            "Kikkoman",
            "Condiments",
            "pantry",
            ["refrigerate", "after opening"],
        ),
        (
            "Natural Peanut Butter",
            "Smucker's",
            "Pantry & Dry Goods",
            "fridge",
            ["refrigerate", "after opening"],
        ),
    ],
)
def test_brand_specific_storage_standards(
    name: str,
    brand: str,
    category: str,
    expected_loc: str,
    required_phrases: list[str],
):
    with TestClient(app) as client:
        resp = client.get(
            "/api/storage-instructions/suggest",
            params={"name": name, "brand": brand, "category": category},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["storage_location"] == expected_loc
        instructions_lower = body["storage_instructions"].lower()
        for phrase in required_phrases:
            assert phrase in instructions_lower


def test_barcode_lookup_storage_and_product_name_cleaning():
    # Direct unit checks for product name cleaning (strip leading barcode digits, keep numeric names)
    assert (
        _clean_product_name("3017620422003 - Nutella Hazelnut Spread", code="3017620422003")
        == "Nutella Hazelnut Spread"
    )
    assert (
        _clean_product_name("0049000042566 Coca-Cola Zero Sugar")
        == "Coca-Cola Zero Sugar"
    )
    assert _clean_product_name("2% Milk") == "2% Milk"
    assert _clean_product_name("7-Up Lemon Lime Soda") == "7-Up Lemon Lime Soda"

    with TestClient(app) as client:
        # Built-in / OFF barcode lookup returns brand-specific Ferrero Nutella storage instructions
        nutella_res = client.get("/api/barcode/3017620422003")
        assert nutella_res.status_code == 200
        nutella_body = nutella_res.json()
        assert nutella_body["found"] is True
        assert nutella_body["name"] == "Nutella Hazelnut Spread"
        assert not nutella_body["name"].startswith("3017620422003")
        assert nutella_body["storage_location"] == "pantry"
        nutella_instr = (nutella_body["storage_instructions"] or "").lower()
        assert "room temperature" in nutella_instr
        assert "do not refrigerate" in nutella_instr

        # Structured QR payload with leading barcode digits cleans product name & applies brand storage
        qr_payload = json.dumps(
            {
                "name": "0013000006408 - Tomato Ketchup",
                "brand": "Heinz",
                "category": "Condiments",
            }
        )
        qr_res = client.get(f"/api/barcode/{quote(qr_payload, safe='')}")
        assert qr_res.status_code == 200
        qr_body = qr_res.json()
        assert qr_body["found"] is True
        assert qr_body["name"] == "Tomato Ketchup"
        assert not qr_body["name"].startswith("0013000006408")
        assert qr_body["storage_location"] == "pantry"
        qr_instr = (qr_body["storage_instructions"] or "").lower()
        assert "refrigerate" in qr_instr and "after opening" in qr_instr


def test_regional_sg_barcode_lookups_and_upc_normalization():
    with TestClient(app) as client:
        # 1. Pokka Ice Lemon Tea (SG EAN-13)
        pokka_res = client.get("/api/barcode/8888196131110")
        assert pokka_res.status_code == 200
        pokka_body = pokka_res.json()
        assert pokka_body["found"] is True
        assert "pokka" in (pokka_body["brand"] or "").lower()
        assert "ice lemon tea" in (pokka_body["name"] or "").lower()
        assert pokka_body["storage_location"] == "pantry"
        assert "pokka" in (pokka_body["storage_instructions"] or "").lower()
        assert pokka_body["embedded_expiry_date"] is None
        assert "typical_shelf_life_days" not in pokka_body

        # 2. Ruffles (13-digit EAN-13 with leading zero)
        ruffles_ean_res = client.get("/api/barcode/0028400097581")
        assert ruffles_ean_res.status_code == 200
        ruffles_ean = ruffles_ean_res.json()
        assert ruffles_ean["found"] is True
        assert "ruffles" in (ruffles_ean["brand"] or "").lower()
        assert "ruffles" in (ruffles_ean["name"] or "").lower()
        assert ruffles_ean["storage_location"] == "pantry"
        assert "ruffles" in (ruffles_ean["storage_instructions"] or "").lower()
        assert ruffles_ean["embedded_expiry_date"] is None
        assert "typical_shelf_life_days" not in ruffles_ean

        # 3. 12-digit UPC-A leading-zero normalization (028400097581 -> Ruffles)
        ruffles_upc_res = client.get("/api/barcode/028400097581")
        assert ruffles_upc_res.status_code == 200
        ruffles_upc = ruffles_upc_res.json()
        assert ruffles_upc["found"] is True
        assert "ruffles" in (ruffles_upc["brand"] or "").lower()
        assert ruffles_upc["name"] == ruffles_ean["name"]
        assert ruffles_upc["storage_location"] == "pantry"
        assert "ruffles" in (ruffles_upc["storage_instructions"] or "").lower()
        assert ruffles_upc["embedded_expiry_date"] is None
        assert "typical_shelf_life_days" not in ruffles_upc


@pytest.mark.parametrize(
    ("name", "brand", "category", "expected_loc", "required_phrases"),
    [
        (
            "Ice Lemon Tea",
            "Pokka",
            "Beverages",
            "pantry",
            ["pokka", "refrigerate", "after opening"],
        ),
        (
            "Original Potato Chips",
            "Ruffles",
            "Snacks",
            "pantry",
            ["ruffles", "cool, dry", "crisp"],
        ),
        (
            "HL Milk",
            "Marigold",
            "Dairy & Eggs",
            "fridge",
            ["marigold", "2–4°c", "refrigerated"],
        ),
        (
            "UHT Chrysanthemum Tea Packet",
            "Marigold",
            "Beverages",
            "pantry",
            ["marigold", "uht", "after opening"],
        ),
    ],
)
def test_regional_sg_brand_storage_standards(
    name: str,
    brand: str,
    category: str,
    expected_loc: str,
    required_phrases: list[str],
):
    with TestClient(app) as client:
        resp = client.get(
            "/api/storage-instructions/suggest",
            params={"name": name, "brand": brand, "category": category},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["storage_location"] == expected_loc
        instructions_lower = body["storage_instructions"].lower()
        for phrase in required_phrases:
            assert phrase in instructions_lower
