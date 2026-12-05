import base64
import calendar
from datetime import date
import io
import json
import os
import re
from typing import Optional
import httpx
from PIL import Image, ImageEnhance, ImageOps

from .schemas import ExpiryScanResponse

MONTH_MAP: dict[str, int] = {
    "jan": 1, "january": 1,
    "feb": 2, "february": 2,
    "mar": 3, "march": 3,
    "apr": 4, "april": 4,
    "may": 5,
    "jun": 6, "june": 6,
    "jul": 7, "july": 7,
    "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10,
    "nov": 11, "november": 11,
    "dec": 12, "december": 12,
}

# Common 3-4 letter OCR misreads on dot-matrix / low-contrast packaging labels
FUZZY_MONTH_MAP: dict[str, str] = {
    "j4n": "jan", "1an": "jan", "ian": "jan",
    "fe8": "feb", "f3b": "feb", "fe6": "feb", "f8b": "feb",
    "m4r": "mar",
    "4pr": "apr", "a9r": "apr",
    "m4y": "may",
    "jvn": "jun", "1un": "jun",
    "ju1": "jul", "jui": "jul", "1ul": "jul",
    "4ug": "aug", "au6": "aug", "a0g": "aug",
    "5ep": "sep", "$ep": "sep", "s3p": "sep", "53p": "sep", "5ept": "sept", "$ept": "sept",
    "0ct": "oct", "qct": "oct", "dct": "oct", "oc7": "oct", "0c7": "oct",
    "n0v": "nov", "nqv": "nov", "ndv": "nov", "n0y": "nov",
    "oec": "dec", "0ec": "dec", "d3c": "dec", "03c": "dec", "qec": "dec", "de0": "dec",
}

EXPIRY_KEYWORDS = re.compile(
    r"\b(?:exp(?:iry|ires|iration)?|e\.?x\.?p\.?|bb|bbe|b\.?b\.?e?\.?|best\s*(?:before|by|if\s*used\s*by)|use\s*by|sell\s*by|consume\s*by)\b",
    re.IGNORECASE,
)
MFG_KEYWORDS = re.compile(
    r"\b(?:mfg|mfd|m\.?f\.?[gd]\.?|prod(?:uction|uced)?|pack(?:ed)?(?:\s*on)?|pkd|lot|batch)\b",
    re.IGNORECASE,
)

_OCR_DIGIT_TRANS = str.maketrans({
    "O": "0", "o": "0", "Q": "0", "D": "0",
    "I": "1", "l": "1", "|": "1", "!": "1",
    "S": "5", "$": "5",
    "B": "8",
    "Z": "2",
})
_NUMERIC_LIKE_TOKEN_RE = re.compile(
    r"(?<![A-Za-z])([0-9OoQDIl|!S$BZ]+(?:[-./][0-9OoQDIl|!S$BZ]+)*)(?![A-Za-z])"
)
_THREE_LETTER_MONTHS = sorted(
    k for k in (set(MONTH_MAP.keys()) | set(FUZZY_MONTH_MAP.keys())) if len(k) == 3
)
_SPACED_MONTH_RE = re.compile(
    r"(?<![A-Za-z])("
    + "|".join(
        rf"{re.escape(k[0])}\s+{re.escape(k[1])}\s+{re.escape(k[2])}"
        for k in _THREE_LETTER_MONTHS
    )
    + r")(?![A-Za-z])",
    re.IGNORECASE,
)
_ALL_MONTH_TOKENS = sorted(
    set(MONTH_MAP.keys()) | set(FUZZY_MONTH_MAP.keys()),
    key=len,
    reverse=True,
)
_FUZZY_MONTH_RE = re.compile(
    r"(?<![A-Za-z])(" + "|".join(re.escape(k) for k in sorted(FUZZY_MONTH_MAP.keys(), key=len, reverse=True)) + r")(?![A-Za-z])",
    re.IGNORECASE,
)
_ATTACHED_MONTH_RE = re.compile(
    r"(?<![A-Za-z])([0-9OoQDIl|!S$BZ]{1,4})(" + "|".join(re.escape(k) for k in _ALL_MONTH_TOKENS) + r")([0-9OoQDIl|!S$BZ]{2,4})(?![A-Za-z])",
    re.IGNORECASE,
)


def _normalize_ocr_text(raw_text: str) -> str:
    """
    Normalize noisy OCR text from dot-matrix, blurry, or low-contrast packaging labels
    without corrupting EXP/MFG keywords or valid month names.
    """
    text = (
        raw_text.replace("\\", "/")
        .replace("\u2013", "-")
        .replace("\u2014", "-")
        .replace("\u2212", "-")
    )

    # 1. Rejoin spaced-out 3-letter months (e.g. "20 D E C 26" or "20 0 E C 26")
    def _collapse_spaced_month(m: re.Match[str]) -> str:
        combined = re.sub(r"\s+", "", m.group(1)).lower()
        if combined in MONTH_MAP:
            return combined.upper()
        if combined in FUZZY_MONTH_MAP:
            return FUZZY_MONTH_MAP[combined].upper()
        return m.group(0)

    text = _SPACED_MONTH_RE.sub(_collapse_spaced_month, text)

    # 2. Separate compact digit+month+digit tokens (e.g. "2OOEC26" -> "2O DEC 26", "15JAN27" -> "15 JAN 27")
    def _split_attached_month(m: re.Match[str]) -> str:
        left, mon, right = m.group(1), m.group(2).lower(), m.group(3)
        canon_mon = FUZZY_MONTH_MAP.get(mon, mon).upper()
        return f"{left} {canon_mon} {right}"

    text = _ATTACHED_MONTH_RE.sub(_split_attached_month, text)

    # 3. Canonicalize standalone fuzzy month misreads (e.g. "OEC" -> "DEC", "N0V" -> "NOV", "5EP" -> "SEP")
    text = _FUZZY_MONTH_RE.sub(lambda m: FUZZY_MONTH_MAP[m.group(1).lower()].upper(), text)

    # 4. Normalize OCR digit confusions inside numeric/date tokens only
    def _fix_numeric_token(m: re.Match[str]) -> str:
        tok = m.group(1)
        # Keep pure alphabetic tokens (like "BB", "ID", "SO", "IS") untouched
        if not any(ch.isdigit() for ch in tok):
            # Allow all-lookalike date tokens that have explicit date separators (e.g. "lO/O2/2O26" has digits,
            # but even "lO/OS/ZZ" has separators; require >= 2 separators and digit-length segments)
            parts = re.split(r"[-./]", tok)
            if len(parts) < 3 or not all(1 <= len(p) <= 4 for p in parts):
                return tok

        # If '|' is acting as a date separator (e.g. "15|02|2027"), convert '|' to '/' first
        if re.fullmatch(r"[0-9OoQDIlS$BZ]{1,4}\|[0-9OoQDIlS$BZ]{1,2}\|[0-9OoQDIlS$BZ]{2,4}", tok):
            tok = tok.replace("|", "/")

        return tok.translate(_OCR_DIGIT_TRANS)

    text = _NUMERIC_LIKE_TOKEN_RE.sub(_fix_numeric_token, text)

    # 5. Collapse spaced single-digit pairs around months (e.g. "2 0 DEC 2 6" -> "20 DEC 26")
    month_pat = "|".join(sorted(MONTH_MAP.keys(), key=len, reverse=True))
    text = re.sub(
        rf"\b(\d)\s(\d)\s+({month_pat})\s+(\d)\s(\d)\b",
        r"\1\2 \3 \4\5",
        text,
        flags=re.IGNORECASE,
    )
    text = re.sub(
        rf"\b(\d)\s(\d)\s+({month_pat})\s+(2)\s(0)\s(\d)\s(\d)\b",
        r"\1\2 \3 \4\5\6\7",
        text,
        flags=re.IGNORECASE,
    )

    return text


def _normalize_year(y: int) -> Optional[int]:
    if 100 > y >= 0:
        y += 2000
    if 2020 <= y <= 2045:
        return y
    return None


def _safe_date(year: int, month: int, day: int) -> Optional[date]:
    norm_y = _normalize_year(year)
    if norm_y is None or not (1 <= month <= 12):
        return None
    max_day = calendar.monthrange(norm_y, month)[1]
    if not (1 <= day <= max_day):
        return None
    return date(norm_y, month, day)


def extract_expiry_dates_from_text(raw_text: str) -> tuple[Optional[date], Optional[str], list[date]]:
    """
    Extract candidate dates from OCR text printed on grocery packaging.
    Hardened for dot-matrix, blurry, and low-contrast OCR noise.
    Prioritizes dates preceded by EXP / BB / BEST BY / USE BY and deprioritizes MFG / PROD / LOT dates.
    Returns (best_date, matched_snippet, all_unique_dates).
    """
    if not raw_text or not raw_text.strip():
        return None, None, []

    cleaned = _normalize_ocr_text(raw_text)
    scored_matches: list[tuple[float, date, str]] = []
    full_date_spans: list[tuple[int, int]] = []

    def _overlaps_full_date(start_idx: int, end_idx: int) -> bool:
        return any(s <= start_idx and end_idx <= e for s, e in full_date_spans)

    def score_context(start_idx: int, end_idx: int, parsed: date) -> float:
        prefix = cleaned[max(0, start_idx - 36):start_idx]
        score = 50.0

        exp_matches = list(EXPIRY_KEYWORDS.finditer(prefix))
        mfg_matches = list(MFG_KEYWORDS.finditer(prefix))
        last_exp_end = exp_matches[-1].end() if exp_matches else -1
        last_mfg_end = mfg_matches[-1].end() if mfg_matches else -1

        if last_exp_end > last_mfg_end:
            score += 45.0
        elif last_mfg_end > last_exp_end:
            score -= 40.0

        # Slight preference for future/near-future dates over past manufacturing dates
        if parsed >= date.today():
            score += 10.0
        return score

    # 1. YYYY-MM-DD / YYYY.MM.DD / YYYY/MM/DD / YYYY MM DD
    for m in re.finditer(r"\b(20\d{2})[-./\s]+(0?[1-9]|1[0-2])[-./\s]+(0?[1-9]|[12]\d|3[01])\b", cleaned):
        dt = _safe_date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        if dt:
            full_date_spans.append((m.start(), m.end()))
            scored_matches.append((score_context(m.start(), m.end(), dt) + 5.0, dt, m.group(0).strip()))

    # 2. DD MMM YYYY / DD MMM YY / DDMMMYY (e.g., 20 DEC 2026, 20 DEC 26, 15JAN27)
    month_regex = "|".join(sorted(MONTH_MAP.keys(), key=len, reverse=True))
    for m in re.finditer(
        rf"\b(0?[1-9]|[12]\d|3[01])[-./\s]*({month_regex})[a-z]*[-.,/\s]*(20\d{{2}}|\d{{2}})\b",
        cleaned,
        re.IGNORECASE,
    ):
        day = int(m.group(1))
        mon = MONTH_MAP[m.group(2).lower()]
        yr = int(m.group(3))
        dt = _safe_date(yr, mon, day)
        if dt:
            full_date_spans.append((m.start(), m.end()))
            scored_matches.append((score_context(m.start(), m.end(), dt) + 6.0, dt, m.group(0).strip()))

    # 3. MMM DD YYYY / MMM DD, YY (e.g., DEC 20 2026, Jan 15, 27)
    for m in re.finditer(
        rf"\b({month_regex})[a-z]*[-.,/\s]+(0?[1-9]|[12]\d|3[01])(?:st|nd|rd|th)?[-.,/\s]+(20\d{{2}}|\d{{2}})\b",
        cleaned,
        re.IGNORECASE,
    ):
        mon = MONTH_MAP[m.group(1).lower()]
        day = int(m.group(2))
        yr = int(m.group(3))
        dt = _safe_date(yr, mon, day)
        if dt:
            full_date_spans.append((m.start(), m.end()))
            scored_matches.append((score_context(m.start(), m.end(), dt) + 6.0, dt, m.group(0).strip()))

    # 4. DD/MM/YYYY or MM/DD/YYYY or DD.MM.YY or spaced DD MM YYYY / DD MM YY
    for m in re.finditer(
        r"\b(0?[1-9]|[12]\d|3[01])([-./\s])(0?[1-9]|[12]\d|3[01])\2(20\d{2}|\d{2})\b",
        cleaned,
    ):
        a, sep, b, yr = int(m.group(1)), m.group(2), int(m.group(3)), int(m.group(4))
        # Avoid false matches on arbitrary spaced numbers unless year is 4-digit or in 20..45
        if sep == " " and yr < 20:
            continue
        dt: Optional[date] = None
        if a > 12 and b <= 12:
            dt = _safe_date(yr, b, a)  # DD/MM/YYYY
        elif b > 12 and a <= 12:
            dt = _safe_date(yr, a, b)  # MM/DD/YYYY
        else:
            # Ambiguous <=12: default DD/MM/YYYY (international label standard), also keep MM/DD as secondary candidate
            dt = _safe_date(yr, b, a)
            alt_dt = _safe_date(yr, a, b)
            if alt_dt and alt_dt != dt:
                scored_matches.append((score_context(m.start(), m.end(), alt_dt) - 2.0, alt_dt, m.group(0).strip()))
        if dt:
            full_date_spans.append((m.start(), m.end()))
            bonus = -1.0 if sep == " " else 0.0
            scored_matches.append((score_context(m.start(), m.end(), dt) + bonus, dt, m.group(0).strip()))

    # 5. Compact 8-digit dot-matrix dates: YYYYMMDD (20261220) or DDMMYYYY / MMDDYYYY (20122026)
    for m in re.finditer(r"(?<!\d)(\d{8})(?!\d)", cleaned):
        raw8 = m.group(1)
        matched_any = False
        # 5a. YYYYMMDD
        if raw8.startswith("20"):
            dt = _safe_date(int(raw8[0:4]), int(raw8[4:6]), int(raw8[6:8]))
            if dt:
                full_date_spans.append((m.start(), m.end()))
                scored_matches.append((score_context(m.start(), m.end(), dt) + 2.0, dt, raw8))
                matched_any = True
        # 5b. DDMMYYYY / MMDDYYYY
        if not matched_any and raw8[4:6] == "20":
            a, b, yr = int(raw8[0:2]), int(raw8[2:4]), int(raw8[4:8])
            if a > 12 and b <= 12:
                dt = _safe_date(yr, b, a)
                if dt:
                    full_date_spans.append((m.start(), m.end()))
                    scored_matches.append((score_context(m.start(), m.end(), dt) + 2.0, dt, raw8))
            elif b > 12 and a <= 12:
                dt = _safe_date(yr, a, b)
                if dt:
                    full_date_spans.append((m.start(), m.end()))
                    scored_matches.append((score_context(m.start(), m.end(), dt) + 2.0, dt, raw8))
            else:
                dt = _safe_date(yr, b, a)
                alt_dt = _safe_date(yr, a, b)
                if dt:
                    full_date_spans.append((m.start(), m.end()))
                    scored_matches.append((score_context(m.start(), m.end(), dt) + 1.0, dt, raw8))
                if alt_dt and alt_dt != dt:
                    scored_matches.append((score_context(m.start(), m.end(), alt_dt) - 1.0, alt_dt, raw8))

    # 6. Compact 6-digit dot-matrix dates: DDMMYY (201226) / YYMMDD (261220) / MMDDYY (122026)
    for m in re.finditer(r"(?<!\d)(\d{6})(?!\d)", cleaned):
        raw6 = m.group(1)
        p1, p2, p3 = int(raw6[0:2]), int(raw6[2:4]), int(raw6[4:6])
        candidates_6: list[tuple[float, date]] = []

        # DDMMYY (most common on international packaging, e.g. 201226 -> 2026-12-20)
        if 20 <= p3 <= 45:
            dt_dmy = _safe_date(p3, p2, p1)
            if dt_dmy:
                candidates_6.append((0.0, dt_dmy))
            dt_mdy = _safe_date(p3, p1, p2)
            if dt_mdy and dt_mdy != dt_dmy:
                candidates_6.append((-2.0, dt_mdy))

        # YYMMDD (e.g. 261220 -> 2026-12-20)
        if 20 <= p1 <= 45:
            dt_ymd = _safe_date(p1, p2, p3)
            if dt_ymd and all(dt_ymd != c[1] for c in candidates_6):
                candidates_6.append((-1.0, dt_ymd))

        if candidates_6:
            full_date_spans.append((m.start(), m.end()))
            for offset, dt in candidates_6:
                scored_matches.append((score_context(m.start(), m.end(), dt) - 2.0 + offset, dt, raw6))

    # 7. Month + Year only (e.g., EXP 08/2027, DEC 2027, BBE 11.27, 12/26, 08 2027) -> last day of that month
    for m in re.finditer(
        rf"\b({month_regex})[a-z]*[-./\s]+(20\d{{2}}|\d{{2}})\b",
        cleaned,
        re.IGNORECASE,
    ):
        if _overlaps_full_date(m.start(), m.end()):
            continue
        mon = MONTH_MAP[m.group(1).lower()]
        norm_y = _normalize_year(int(m.group(2)))
        if norm_y:
            last_day = calendar.monthrange(norm_y, mon)[1]
            dt = _safe_date(norm_y, mon, last_day)
            if dt:
                scored_matches.append((score_context(m.start(), m.end(), dt) - 4.0, dt, m.group(0).strip()))

    # 7b. Numeric MM/YYYY, MM.YYYY, MM-YYYY, MM YYYY (e.g. 08 2027, 08/2027)
    for m in re.finditer(r"(?<![\d./-])(0?[1-9]|1[0-2])[-./\s]+(20\d{2})(?![\d./-])", cleaned):
        if _overlaps_full_date(m.start(), m.end()):
            continue
        mon = int(m.group(1))
        yr = int(m.group(2))
        norm_y = _normalize_year(yr)
        if norm_y:
            last_day = calendar.monthrange(norm_y, mon)[1]
            dt = _safe_date(norm_y, mon, last_day)
            if dt:
                scored_matches.append((score_context(m.start(), m.end(), dt) - 5.0, dt, m.group(0).strip()))

    # 7c. Numeric MM.YY, MM/YY, MM-YY (e.g. 11.27, 12/26)
    for m in re.finditer(r"(?<![\d./-])(0?[1-9]|1[0-2])[-./](2\d|3\d|4[0-5])(?![\d./-])", cleaned):
        if _overlaps_full_date(m.start(), m.end()):
            continue
        mon = int(m.group(1))
        yr = int(m.group(2))
        norm_y = _normalize_year(yr)
        if norm_y:
            last_day = calendar.monthrange(norm_y, mon)[1]
            dt = _safe_date(norm_y, mon, last_day)
            if dt:
                scored_matches.append((score_context(m.start(), m.end(), dt) - 5.5, dt, m.group(0).strip()))

    if not scored_matches:
        return None, None, []

    # Sort highest score first; tie-break by later date (since EXP > MFG when both are printed)
    scored_matches.sort(key=lambda item: (item[0], item[1]), reverse=True)

    best_score, best_date, best_snippet = scored_matches[0]
    unique_dates: list[date] = []
    for _, dt, _ in scored_matches:
        if dt not in unique_dates:
            unique_dates.append(dt)

    return best_date, best_snippet, unique_dates[:4]


def _strip_data_url(image_b64: str) -> tuple[str, str]:
    match = re.match(r"^data:(image/[a-zA-Z0-9.+-]+);base64,(.+)$", image_b64.strip(), re.DOTALL)
    if match:
        return match.group(1), match.group(2)
    return "image/jpeg", image_b64.strip()


def _preprocess_image_for_gemini(clean_b64: str, mime_type: str) -> tuple[str, str]:
    """
    Enhance unclear, dim, low-contrast, tiny, or EXIF-rotated package photos with Pillow
    before sending them to Gemini 2.5 Flash. Falls back to original payload on any error.
    """
    try:
        raw_bytes = base64.b64decode(clean_b64, validate=False)
        with Image.open(io.BytesIO(raw_bytes)) as img:
            img = ImageOps.exif_transpose(img)
            img = img.convert("RGB")

            w, h = img.size
            max_dim = max(w, h)
            min_dim = min(w, h)

            # Gently upscale tiny cropped date bands so dot-matrix / embossed glyphs are readable
            if min_dim < 480 or max_dim < 800:
                scale = min(2.0, 1400 / max(max_dim, 1))
                if scale > 1.05:
                    img = img.resize(
                        (max(1, int(round(w * scale))), max(1, int(round(h * scale)))),
                        Image.Resampling.LANCZOS,
                    )
            elif max_dim > 1800:
                scale = 1800 / max_dim
                img = img.resize(
                    (max(1, int(round(w * scale))), max(1, int(round(h * scale)))),
                    Image.Resampling.LANCZOS,
                )

            img = ImageOps.autocontrast(img, cutoff=1)
            img = ImageEnhance.Contrast(img).enhance(1.35)
            img = ImageEnhance.Sharpness(img).enhance(1.8)

            out_buf = io.BytesIO()
            img.save(out_buf, format="JPEG", quality=92)
            enhanced_b64 = base64.b64encode(out_buf.getvalue()).decode("ascii")
            return "image/jpeg", enhanced_b64
    except Exception:
        return mime_type, clean_b64


async def _scan_expiry_with_gemini(image_base64: str, api_key: str) -> Optional[ExpiryScanResponse]:
    mime_type, clean_b64 = _strip_data_url(image_base64)
    try:
        base64.b64decode(clean_b64[:64] + "===", validate=False)
    except Exception:
        return None

    mime_type, clean_b64 = _preprocess_image_for_gemini(clean_b64, mime_type)

    prompt = (
        "Read the printed, stamped, embossed, or dot-matrix/inkjet expiry / best-before / use-by date on this grocery package image. "
        "The label may be blurry, dim, low-contrast, curved, light ink on a dark bottle/can, or rotated/upside-down—read it carefully in any orientation. "
        "Handle compact and spaced formats (e.g., 20261220, 20122026, 201226, 20 DEC 26, 11.27, 12/26, 08 2027). "
        "If both manufacturing/lot (MFG/MFD/PROD/PKD/LOT) and expiry (EXP/BB/BBE/BEST BEFORE/USE BY) dates appear, ALWAYS choose the EXPIRY date. "
        "If only month and year are printed (e.g., 08/2027 or 11.27), use the last day of that month (2027-08-31 or 2027-11-30). "
        "Return ONLY valid JSON with this structure: "
        '{"detected": true, "expiry_date": "YYYY-MM-DD", "raw_date_text": "EXP 20 DEC 2026", '
        '"confidence": 0.95, "candidates": ["YYYY-MM-DD"]}. '
        'If no readable date is visible, return {"detected": false, "expiry_date": null, "raw_date_text": null, "confidence": 0.0, "candidates": []}.'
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
            "temperature": 0.1,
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
            if not parsed.get("detected") or not parsed.get("expiry_date"):
                return ExpiryScanResponse(
                    detected=False,
                    engine="gemini-2.5-flash",
                    message="No readable expiry date found on the label. Try moving closer with steady lighting or enter manually.",
                )

            exp_dt = date.fromisoformat(parsed["expiry_date"])
            cand_dates: list[date] = [exp_dt]
            for c in parsed.get("candidates") or []:
                try:
                    cdt = date.fromisoformat(c)
                    if cdt not in cand_dates:
                        cand_dates.append(cdt)
                except ValueError:
                    continue

            return ExpiryScanResponse(
                detected=True,
                engine="gemini-2.5-flash",
                expiry_date=exp_dt,
                raw_date_text=parsed.get("raw_date_text"),
                confidence=round(float(parsed.get("confidence", 0.9)), 3),
                candidates=cand_dates,
                message="Scanned expiry date from package label via Gemini Vision OCR.",
            )
    except Exception:
        return None


async def scan_expiry_date(
    image_base64: Optional[str],
    client_ocr_text: Optional[str],
    configured_gemini_key: Optional[str] = None,
) -> ExpiryScanResponse:
    api_key = (configured_gemini_key or os.environ.get("GEMINI_API_KEY") or "").strip()

    if api_key and image_base64:
        gemini_res = await _scan_expiry_with_gemini(image_base64, api_key)
        if gemini_res is not None and (gemini_res.detected or not client_ocr_text):
            return gemini_res

    if client_ocr_text:
        best_dt, snippet, all_dates = extract_expiry_dates_from_text(client_ocr_text)
        if best_dt:
            return ExpiryScanResponse(
                detected=True,
                engine="local-tesseract-ocr",
                expiry_date=best_dt,
                raw_date_text=snippet,
                confidence=0.84,
                candidates=all_dates,
                message=f'Detected expiry date "{best_dt.isoformat()}" from label text ({snippet}).',
            )

    return ExpiryScanResponse(
        detected=False,
        engine="local-tesseract-ocr",
        raw_date_text=(client_ocr_text or "").strip()[:120] or None,
        message="Couldn't read a clear expiry date from that frame. Aim closely at the printed EXP / Best Before date, upload a clear label photo, or select the date manually.",
    )
