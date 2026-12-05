import base64
from datetime import date, timedelta
import json
import os
import re
from typing import Optional
import httpx

from .schemas import (
    ClientPrediction,
    StorageLocation,
    VisionCandidate,
    VisionDetectResponse,
)
from .shelf_life import get_days_for_storage, map_ml_label_to_grocery, search_shelf_life


def _strip_data_url(image_b64: str) -> tuple[str, str]:
    """Return (mime_type, clean_base64)."""
    match = re.match(r"^data:(image/[a-zA-Z0-9.+-]+);base64,(.+)$", image_b64.strip(), re.DOTALL)
    if match:
        return match.group(1), match.group(2)
    return "image/jpeg", image_b64.strip()


def _enrich_candidate_with_shelf_life(
    name: str,
    category: Optional[str],
    confidence: float,
    storage_hint: Optional[str] = None,
    days_hint: Optional[int] = None,
    tips_hint: Optional[str] = None,
) -> VisionCandidate:
    valid_storages: set[str] = {"fridge", "freezer", "pantry", "counter"}
    chosen_storage: StorageLocation = (
        storage_hint if storage_hint in valid_storages else "fridge"  # type: ignore[assignment]
    )

    shelf_res = search_shelf_life(name, limit=1)
    if shelf_res.best_match:
        entry = shelf_res.best_match
        rec_storage, db_days = get_days_for_storage(
            entry, chosen_storage if storage_hint in valid_storages else None
        )
        final_days = db_days if db_days is not None else days_hint
        final_exp = date.today() + timedelta(days=final_days) if final_days else None
        return VisionCandidate(
            name=entry.name if len(name) < 3 else name,
            category=category or entry.category,
            confidence=round(min(max(confidence, 0.0), 1.0), 3),
            recommended_storage=rec_storage,
            typical_shelf_life_days=final_days,
            suggested_expiry_date=final_exp,
            tips=tips_hint or entry.tips,
        )

    final_exp = date.today() + timedelta(days=days_hint) if days_hint else None
    return VisionCandidate(
        name=name,
        category=category or "Other",
        confidence=round(min(max(confidence, 0.0), 1.0), 3),
        recommended_storage=chosen_storage,
        typical_shelf_life_days=days_hint,
        suggested_expiry_date=final_exp,
        tips=tips_hint or "Check appearance and odor regularly; store properly sealed.",
    )


async def _detect_with_gemini(image_base64: str, api_key: str) -> Optional[VisionDetectResponse]:
    mime_type, clean_b64 = _strip_data_url(image_base64)
    # Validate base64 sanity
    try:
        base64.b64decode(clean_b64[:64] + "===", validate=False)
    except Exception:
        return None

    prompt = (
        "Identify the primary grocery or food item visible in this camera frame (especially unbranded items "
        "like produce, bread, meat, seafood, dairy, or pantry staples). "
        "Return ONLY valid JSON with this exact structure: "
        '{"detected": true, "primary": {"name": "Sourdough Bread", "category": "Bakery & Bread", '
        '"confidence": 0.92, "recommended_storage": "counter", "typical_shelf_life_days": 4, '
        '"tips": "Keep wrapped at room temperature or freeze slices."}, '
        '"alternatives": [{"name": "Sliced Sandwich Bread", "category": "Bakery & Bread", '
        '"confidence": 0.45, "recommended_storage": "counter", "typical_shelf_life_days": 6}]}. '
        "Valid recommended_storage values: fridge, freezer, pantry, counter. "
        "If no food or grocery item is visible, return {\"detected\": false, \"primary\": null, \"alternatives\": []}."
    )

    url = "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent"
    payload = {
        "contents": [
            {
                "parts": [
                    {"text": prompt},
                    {"inline_data": {"mime_type": mime_type, "data": clean_b64}},
                ]
            }
        ],
        "generationConfig": {
            "responseMimeType": "application/json",
            "temperature": 0.2,
        },
    }

    try:
        async with httpx.AsyncClient(timeout=12.0) as client:
            resp = await client.post(url, params={"key": api_key}, json=payload)
            if resp.status_code != 200:
                return None
            body = resp.json()
            candidates = body.get("candidates") or []
            if not candidates:
                return None
            text = candidates[0].get("content", {}).get("parts", [{}])[0].get("text", "")
            parsed = json.loads(text)
            if not parsed.get("detected") or not parsed.get("primary"):
                return VisionDetectResponse(
                    detected=False,
                    engine="gemini-2.5-flash",
                    message="No recognizable food item detected in the frame. Try moving closer or enter manually.",
                )

            p = parsed["primary"]
            primary_cand = _enrich_candidate_with_shelf_life(
                name=p.get("name", "Unknown Item"),
                category=p.get("category"),
                confidence=float(p.get("confidence", 0.85)),
                storage_hint=p.get("recommended_storage"),
                days_hint=p.get("typical_shelf_life_days"),
                tips_hint=p.get("tips"),
            )

            alt_cands: list[VisionCandidate] = []
            for alt in parsed.get("alternatives") or []:
                if alt.get("name"):
                    alt_cands.append(
                        _enrich_candidate_with_shelf_life(
                            name=alt["name"],
                            category=alt.get("category"),
                            confidence=float(alt.get("confidence", 0.4)),
                            storage_hint=alt.get("recommended_storage"),
                            days_hint=alt.get("typical_shelf_life_days"),
                        )
                    )

            return VisionDetectResponse(
                detected=True,
                engine="gemini-2.5-flash",
                primary=primary_cand,
                alternatives=alt_cands[:3],
                message="Detected via Gemini Vision AI. Please confirm if this item is correct.",
            )
    except Exception:
        return None


def _detect_from_local_predictions(predictions: list[ClientPrediction]) -> VisionDetectResponse:
    seen_ids: set[str] = set()
    candidates: list[VisionCandidate] = []

    for pred in sorted(predictions, key=lambda x: x.confidence, reverse=True):
        matched_entry = map_ml_label_to_grocery(pred.label)
        if matched_entry and matched_entry.id not in seen_ids:
            seen_ids.add(matched_entry.id)
            rec_storage, days = get_days_for_storage(matched_entry)
            exp_date = date.today() + timedelta(days=days) if days else None
            candidates.append(
                VisionCandidate(
                    name=matched_entry.name,
                    category=matched_entry.category,
                    confidence=round(min(max(pred.confidence, 0.0), 1.0), 3),
                    recommended_storage=rec_storage,
                    typical_shelf_life_days=days,
                    suggested_expiry_date=exp_date,
                    tips=matched_entry.tips,
                )
            )

    if candidates:
        return VisionDetectResponse(
            detected=True,
            engine="local-tfjs-mobilenet",
            primary=candidates[0],
            alternatives=candidates[1:4],
            message="Detected using built-in local camera ML. Confirm if correct, or search shelf life manually.",
        )

    return VisionDetectResponse(
        detected=False,
        engine="local-tfjs-mobilenet",
        message="Couldn't confidently match a grocery item from camera. Enter the item name below to look up its usual shelf life!",
    )


async def detect_unbranded_item(
    image_base64: Optional[str],
    client_predictions: list[ClientPrediction],
    configured_gemini_key: Optional[str] = None,
) -> VisionDetectResponse:
    api_key = (configured_gemini_key or os.environ.get("GEMINI_API_KEY") or "").strip()

    if api_key and image_base64:
        gemini_res = await _detect_with_gemini(image_base64, api_key)
        if gemini_res is not None:
            # If Gemini found nothing, still check if local predictions caught something obvious
            if gemini_res.detected or not client_predictions:
                return gemini_res

    return _detect_from_local_predictions(client_predictions)
