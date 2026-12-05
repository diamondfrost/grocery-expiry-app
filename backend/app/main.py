import asyncio
from contextlib import asynccontextmanager
from datetime import date
import os
from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session

from .barcode_service import lookup_code
from .brand_storage import match_brand_storage_standard, query_gemini_brand_storage
from .database import Base, SessionLocal, engine, ensure_sqlite_columns, get_db
from .expiry_ocr_service import scan_expiry_date
from .models import AppSettings, GroceryItem, NotificationLog, ProductCatalogCache
from .reminder_service import (
    compute_expiry_metadata,
    evaluate_expiry_reminders,
    get_or_create_settings,
    send_smtp_email_sync,
)
from .schemas import (
    BarcodeLookupResponse,
    ExpiryScanRequest,
    ExpiryScanResponse,
    GroceryItemCreate,
    GroceryItemOut,
    GroceryItemUpdate,
    NotificationOut,
    SettingsOut,
    SettingsUpdate,
    ShelfLifeSearchResponse,
    StorageInstructionSuggestion,
    StorageLocation,
    VisionDetectRequest,
    VisionDetectResponse,
)
from .shelf_life import (
    SHELF_LIFE_DB,
    recommend_storage_instructions,
    search_shelf_life,
)
from .vision_service import detect_unbranded_item


async def _periodic_reminder_worker(stop_event: asyncio.Event):
    """Background loop that checks for expiring items every 15 minutes."""
    while not stop_event.is_set():
        try:
            with SessionLocal() as db:
                await evaluate_expiry_reminders(db)
        except Exception:
            pass
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=900)
        except asyncio.TimeoutError:
            continue


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    ensure_sqlite_columns()
    stop_event = asyncio.Event()
    worker_task = asyncio.create_task(_periodic_reminder_worker(stop_event))
    try:
        yield
    finally:
        stop_event.set()
        worker_task.cancel()
        try:
            await worker_task
        except asyncio.CancelledError:
            pass


app = FastAPI(
    title="FreshKeep Grocery Expiry Tracker API",
    version="1.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _serialize_item(item: GroceryItem, reminder_days: int) -> GroceryItemOut:
    days_left, status = compute_expiry_metadata(item, reminder_days)
    out = GroceryItemOut.model_validate(item)
    out.days_until_expiry = days_left
    out.expiry_status = status
    return out


def _serialize_settings(settings: AppSettings) -> SettingsOut:
    env_gemini = bool(os.environ.get("GEMINI_API_KEY", "").strip())
    db_gemini = bool((settings.gemini_api_key or "").strip())
    if db_gemini:
        gemini_source = "settings"
    elif env_gemini:
        gemini_source = "environment"
    else:
        gemini_source = "none"

    return SettingsOut(
        reminder_days_before=settings.reminder_days_before,
        browser_notifications_enabled=settings.browser_notifications_enabled,
        email_notifications_enabled=settings.email_notifications_enabled,
        recipient_email=settings.recipient_email,
        smtp_host=settings.smtp_host,
        smtp_port=settings.smtp_port,
        smtp_username=settings.smtp_username,
        has_smtp_password=bool(settings.smtp_password),
        smtp_use_tls=settings.smtp_use_tls,
        has_gemini_api_key=db_gemini or env_gemini,
        gemini_source=gemini_source,
    )


@app.get("/api/health")
def health_check():
    return {"status": "ok", "today": date.today().isoformat()}


# --- Grocery Inventory Endpoints ---

@app.get("/api/items", response_model=list[GroceryItemOut])
def list_items(
    include_consumed: bool = Query(default=False),
    status_filter: Optional[str] = Query(default=None),
    category: Optional[str] = Query(default=None),
    search: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
):
    settings = get_or_create_settings(db)
    query = db.query(GroceryItem)
    if not include_consumed:
        query = query.filter(GroceryItem.is_consumed.is_(False))
    if category and category != "All":
        query = query.filter(GroceryItem.category == category)
    if search:
        pattern = f"%{search.strip()}%"
        query = query.filter(
            (GroceryItem.name.ilike(pattern))
            | (GroceryItem.brand.ilike(pattern))
            | (GroceryItem.barcode.ilike(pattern))
        )

    items = query.all()
    serialized = [_serialize_item(it, settings.reminder_days_before) for it in items]

    if status_filter and status_filter != "all":
        if status_filter == "attention":
            serialized = [
                s for s in serialized if s.expiry_status in ("expired", "expires_today", "expiring_soon")
            ]
        else:
            serialized = [s for s in serialized if s.expiry_status == status_filter]

    def sort_key(x: GroceryItemOut):
        if x.is_consumed:
            return (2, 999999, x.name.lower())
        if x.does_not_expire or x.days_until_expiry is None:
            return (1, 999999, x.name.lower())
        return (0, x.days_until_expiry, x.name.lower())

    serialized.sort(key=sort_key)
    return serialized


@app.post("/api/items", response_model=GroceryItemOut, status_code=201)
async def create_item(payload: GroceryItemCreate, db: Session = Depends(get_db)):
    settings = get_or_create_settings(db)
    clean_code = payload.barcode.strip() if payload.barcode else None
    clean_name = payload.name.strip()
    clean_brand = payload.brand.strip() if payload.brand else None
    clean_category = payload.category.strip() or "Other"

    # Ensure every item has helpful storage instructions if none were explicitly entered
    explicit_storage_instr = (
        payload.storage_instructions.strip() if payload.storage_instructions else None
    )
    if not explicit_storage_instr:
        _, explicit_storage_instr = recommend_storage_instructions(
            clean_name, clean_category, payload.storage_location, brand=clean_brand
        )

    item = GroceryItem(
        barcode=clean_code,
        code_type=payload.code_type,
        name=clean_name,
        brand=clean_brand,
        category=clean_category,
        storage_location=payload.storage_location,
        storage_instructions=explicit_storage_instr,
        quantity=payload.quantity,
        unit=payload.unit.strip() or "pcs",
        does_not_expire=payload.does_not_expire,
        expiry_date=None if payload.does_not_expire else payload.expiry_date,
        expiry_scanned=False if payload.does_not_expire else payload.expiry_scanned,
        image_url=payload.image_url,
        notes=payload.notes.strip() if payload.notes else None,
    )
    db.add(item)
    db.commit()
    db.refresh(item)

    # Save barcode / QR product metadata & storage instructions to local catalog (expiry date is scanned per package!)
    if clean_code and payload.save_to_catalog:
        cached = ProductCatalogCache(
            code=clean_code,
            name=item.name,
            brand=item.brand,
            category=item.category,
            storage_location=item.storage_location,
            storage_instructions=item.storage_instructions,
            default_does_not_expire=item.does_not_expire,
            image_url=item.image_url,
            source="user_saved",
        )
        db.merge(cached)
        db.commit()

    await evaluate_expiry_reminders(db)
    return _serialize_item(item, settings.reminder_days_before)


@app.put("/api/items/{item_id}", response_model=GroceryItemOut)
async def update_item(item_id: int, payload: GroceryItemUpdate, db: Session = Depends(get_db)):
    item = db.query(GroceryItem).filter(GroceryItem.id == item_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Grocery item not found.")

    update_data = payload.model_dump(exclude_unset=True)

    new_does_not_expire = update_data.get("does_not_expire", item.does_not_expire)
    new_expiry_date = (
        None
        if new_does_not_expire
        else update_data.get("expiry_date", item.expiry_date)
    )
    if not new_does_not_expire and new_expiry_date is None:
        raise HTTPException(
            status_code=422,
            detail="expiry_date is required when does_not_expire is False.",
        )

    for field, value in update_data.items():
        if isinstance(value, str) and field in (
            "name",
            "brand",
            "category",
            "unit",
            "notes",
            "barcode",
            "storage_instructions",
        ):
            value = value.strip() or (
                None if field in ("brand", "notes", "barcode", "storage_instructions") else value
            )
        setattr(item, field, value)

    if item.does_not_expire:
        item.expiry_date = None
        item.expiry_scanned = False

    db.commit()
    db.refresh(item)

    settings = get_or_create_settings(db)
    await evaluate_expiry_reminders(db)
    return _serialize_item(item, settings.reminder_days_before)


@app.delete("/api/items/{item_id}", status_code=204)
def delete_item(item_id: int, db: Session = Depends(get_db)):
    item = db.query(GroceryItem).filter(GroceryItem.id == item_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Grocery item not found.")
    db.delete(item)
    db.commit()
    return None


# --- Barcode / QR Lookup & Separate Expiry Date Scan ---

@app.get("/api/barcode/{code:path}", response_model=BarcodeLookupResponse)
async def lookup_barcode_or_qr(code: str, db: Session = Depends(get_db)):
    if not code.strip():
        raise HTTPException(status_code=400, detail="Code cannot be empty.")
    return await lookup_code(code, db)


@app.post("/api/ocr/expiry-date", response_model=ExpiryScanResponse)
async def scan_package_expiry_date(
    payload: ExpiryScanRequest, db: Session = Depends(get_db)
):
    settings = get_or_create_settings(db)
    return await scan_expiry_date(
        image_base64=payload.image_base64,
        client_ocr_text=payload.client_ocr_text,
        configured_gemini_key=settings.gemini_api_key,
    )


# --- Storage Instructions Suggestion & Unbranded Shelf-Life ---

@app.get(
    "/api/storage-instructions/suggest",
    response_model=StorageInstructionSuggestion,
)
async def suggest_storage_instructions(
    name: str = Query(default=""),
    category: str = Query(default="Other"),
    storage: Optional[StorageLocation] = Query(default=None),
    brand: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
):
    clean_name = name.strip()
    clean_brand = (brand or "").strip() or None

    # 1. Local curated brand storage standards registry
    brand_match = match_brand_storage_standard(
        name=clean_name, brand=clean_brand, category=category
    )
    if brand_match:
        return StorageInstructionSuggestion(
            storage_location=brand_match.recommended_storage,
            storage_instructions=brand_match.instructions,
        )

    # 2. For branded products not in our local registry, check cached Open Food Facts
    #    conservation conditions first, then optionally query Gemini 2.5 Flash.
    if clean_brand and clean_brand.lower() not in ("unbranded", "generic", "none", "n/a"):
        if clean_name:
            cached_off = (
                db.query(ProductCatalogCache)
                .filter(
                    ProductCatalogCache.source == "openfoodfacts",
                    ProductCatalogCache.brand.ilike(clean_brand),
                    ProductCatalogCache.name.ilike(f"%{clean_name}%"),
                    ProductCatalogCache.storage_instructions.isnot(None),
                )
                .first()
            )
            if cached_off and (cached_off.storage_instructions or "").strip():
                cached_loc = (
                    cached_off.storage_location
                    if cached_off.storage_location in ("fridge", "freezer", "pantry", "counter")
                    else (storage or "pantry")
                )
                return StorageInstructionSuggestion(
                    storage_location=cached_loc,  # type: ignore[arg-type]
                    storage_instructions=cached_off.storage_instructions.strip(),
                )

            settings = get_or_create_settings(db)
            api_key = (
                (settings.gemini_api_key or "") or os.environ.get("GEMINI_API_KEY", "")
            ).strip()
            if api_key:
                gemini_res = await query_gemini_brand_storage(
                    name=clean_name,
                    brand=clean_brand,
                    category=category,
                    preferred_storage=storage,
                    api_key=api_key,
                )
                if gemini_res:
                    gem_loc, gem_instructions = gemini_res
                    return StorageInstructionSuggestion(
                        storage_location=gem_loc,
                        storage_instructions=gem_instructions,
                    )

    # 3. Safe fallback to local item & category storage rules
    loc, tips = recommend_storage_instructions(
        clean_name, category, storage, brand=clean_brand
    )
    return StorageInstructionSuggestion(
        storage_location=loc, storage_instructions=tips
    )


@app.post("/api/vision/detect", response_model=VisionDetectResponse)
async def detect_item_on_camera(payload: VisionDetectRequest, db: Session = Depends(get_db)):
    settings = get_or_create_settings(db)
    return await detect_unbranded_item(
        image_base64=payload.image_base64,
        client_predictions=payload.client_predictions,
        configured_gemini_key=settings.gemini_api_key,
    )


@app.get("/api/shelf-life/search", response_model=ShelfLifeSearchResponse)
def shelf_life_lookup(
    q: str = Query(default="", description="Grocery item name e.g. bread, chicken, milk"),
    storage: Optional[StorageLocation] = Query(default=None),
):
    return search_shelf_life(q, storage=storage)


@app.get("/api/shelf-life/categories", response_model=list[str])
def list_categories():
    cats = sorted({entry.category for entry in SHELF_LIFE_DB})
    for extra in ["Beverages", "Frozen", "Condiments", "Other"]:
        if extra not in cats:
            cats.append(extra)
    return cats


# --- Reminders & Notifications ---

@app.get("/api/notifications", response_model=list[NotificationOut])
async def list_notifications(
    unread_only: bool = Query(default=False),
    refresh: bool = Query(default=True),
    db: Session = Depends(get_db),
):
    if refresh:
        await evaluate_expiry_reminders(db)
    query = db.query(NotificationLog)
    if unread_only:
        query = query.filter(NotificationLog.is_read.is_(False))
    return query.order_by(NotificationLog.created_at.desc()).limit(50).all()


@app.post("/api/notifications/{notif_id}/read", response_model=NotificationOut)
def mark_notification_read(notif_id: int, db: Session = Depends(get_db)):
    notif = db.query(NotificationLog).filter(NotificationLog.id == notif_id).first()
    if not notif:
        raise HTTPException(status_code=404, detail="Notification not found.")
    notif.is_read = True
    db.commit()
    db.refresh(notif)
    return notif


@app.post("/api/notifications/read-all")
def mark_all_notifications_read(db: Session = Depends(get_db)):
    db.query(NotificationLog).filter(NotificationLog.is_read.is_(False)).update(
        {NotificationLog.is_read: True}
    )
    db.commit()
    return {"status": "ok"}


# --- App Settings & Email Test ---

@app.get("/api/settings", response_model=SettingsOut)
def get_settings(db: Session = Depends(get_db)):
    settings = get_or_create_settings(db)
    return _serialize_settings(settings)


@app.put("/api/settings", response_model=SettingsOut)
async def update_settings(payload: SettingsUpdate, db: Session = Depends(get_db)):
    settings = get_or_create_settings(db)
    data = payload.model_dump(exclude_unset=True)

    for key, val in data.items():
        if key in ("smtp_password", "gemini_api_key") and val == "__KEEP__":
            continue
        if isinstance(val, str):
            val = val.strip() or None
        setattr(settings, key, val)

    db.commit()
    db.refresh(settings)
    await evaluate_expiry_reminders(db)
    return _serialize_settings(settings)


@app.post("/api/settings/test-email")
async def send_test_email(db: Session = Depends(get_db)):
    settings = get_or_create_settings(db)
    ok, detail = await asyncio.to_thread(
        send_smtp_email_sync,
        settings,
        "FreshKeep Test Reminder",
        "Your FreshKeep SMTP email reminders are configured and working properly!",
    )
    if not ok:
        raise HTTPException(status_code=400, detail=detail)
    return {"status": "sent", "message": detail}


# --- Production Static SPA Serving ---

_static_dir_env = os.environ.get("STATIC_DIR", "/app/static")
_static_dir = Path(_static_dir_env).resolve() if _static_dir_env else None

if _static_dir and _static_dir.is_dir() and (_static_dir / "index.html").is_file():
    _assets_dir = _static_dir / "assets"
    if _assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=str(_assets_dir)), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def serve_spa(full_path: str):
        if full_path == "api" or full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not Found")

        if full_path:
            candidate = (_static_dir / full_path).resolve()
            if candidate.is_relative_to(_static_dir) and candidate.is_file():
                return FileResponse(candidate)

        return FileResponse(_static_dir / "index.html")
