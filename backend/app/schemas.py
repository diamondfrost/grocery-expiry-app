from datetime import date, datetime
from typing import Literal, Optional
from pydantic import BaseModel, ConfigDict, Field, model_validator


StorageLocation = Literal["fridge", "freezer", "pantry", "counter"]
CodeType = Literal["barcode", "qr", "unbranded", "manual"]


class GroceryItemBase(BaseModel):
    barcode: Optional[str] = None
    code_type: CodeType = "manual"
    name: str = Field(..., min_length=1, max_length=255)
    brand: Optional[str] = Field(default=None, max_length=255)
    category: str = Field(default="Other", max_length=100)
    storage_location: StorageLocation = "fridge"
    storage_instructions: Optional[str] = None
    quantity: float = Field(default=1.0, gt=0)
    unit: str = Field(default="pcs", max_length=32)
    does_not_expire: bool = False
    expiry_date: Optional[date] = None
    expiry_scanned: bool = False
    image_url: Optional[str] = None
    notes: Optional[str] = None

    @model_validator(mode="after")
    def validate_expiry_consistency(self):
        if self.does_not_expire:
            self.expiry_date = None
            self.expiry_scanned = False
        elif self.expiry_date is None:
            raise ValueError("expiry_date is required unless does_not_expire is True.")
        return self


class GroceryItemCreate(GroceryItemBase):
    save_to_catalog: bool = True


class GroceryItemUpdate(BaseModel):
    barcode: Optional[str] = None
    code_type: Optional[CodeType] = None
    name: Optional[str] = Field(default=None, min_length=1, max_length=255)
    brand: Optional[str] = Field(default=None, max_length=255)
    category: Optional[str] = Field(default=None, max_length=100)
    storage_location: Optional[StorageLocation] = None
    storage_instructions: Optional[str] = None
    quantity: Optional[float] = Field(default=None, gt=0)
    unit: Optional[str] = Field(default=None, max_length=32)
    does_not_expire: Optional[bool] = None
    expiry_date: Optional[date] = None
    expiry_scanned: Optional[bool] = None
    image_url: Optional[str] = None
    notes: Optional[str] = None
    is_consumed: Optional[bool] = None


class GroceryItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    barcode: Optional[str]
    code_type: str
    name: str
    brand: Optional[str]
    category: str
    storage_location: str
    storage_instructions: Optional[str]
    quantity: float
    unit: str
    does_not_expire: bool
    expiry_date: Optional[date]
    expiry_scanned: bool
    added_date: date
    image_url: Optional[str]
    notes: Optional[str]
    is_consumed: bool
    days_until_expiry: Optional[int] = None
    expiry_status: str = "non_expiring"
    created_at: datetime
    updated_at: datetime


class BarcodeLookupResponse(BaseModel):
    found: bool
    code: str
    code_type: CodeType = "barcode"
    name: Optional[str] = None
    brand: Optional[str] = None
    category: Optional[str] = None
    storage_location: StorageLocation = "pantry"
    storage_instructions: Optional[str] = None
    image_url: Optional[str] = None
    embedded_expiry_date: Optional[date] = None
    does_not_expire: bool = False
    source: Optional[str] = None
    message: Optional[str] = None


class ExpiryScanRequest(BaseModel):
    image_base64: Optional[str] = None
    client_ocr_text: Optional[str] = None


class ExpiryScanResponse(BaseModel):
    detected: bool
    engine: str
    expiry_date: Optional[date] = None
    raw_date_text: Optional[str] = None
    confidence: float = 0.0
    candidates: list[date] = []
    message: Optional[str] = None


class StorageInstructionSuggestion(BaseModel):
    storage_location: StorageLocation
    storage_instructions: str


class ShelfLifeEntry(BaseModel):
    id: str
    name: str
    category: str
    keywords: list[str]
    does_not_expire_option: bool = False
    fridge_days: Optional[int] = None
    freezer_days: Optional[int] = None
    pantry_days: Optional[int] = None
    counter_days: Optional[int] = None
    recommended_storage: StorageLocation = "fridge"
    tips: str


class ShelfLifeSearchResponse(BaseModel):
    query: str
    best_match: Optional[ShelfLifeEntry] = None
    results: list[ShelfLifeEntry] = []
    suggested_storage: StorageLocation = "fridge"
    suggested_days: Optional[int] = None
    suggested_expiry_date: Optional[date] = None
    suggested_storage_instructions: Optional[str] = None


class ClientPrediction(BaseModel):
    label: str
    confidence: float


class VisionDetectRequest(BaseModel):
    image_base64: Optional[str] = None
    client_predictions: list[ClientPrediction] = []


class VisionCandidate(BaseModel):
    name: str
    category: str
    confidence: float
    recommended_storage: StorageLocation = "fridge"
    typical_shelf_life_days: Optional[int] = None
    suggested_expiry_date: Optional[date] = None
    tips: Optional[str] = None


class VisionDetectResponse(BaseModel):
    detected: bool
    engine: str
    primary: Optional[VisionCandidate] = None
    alternatives: list[VisionCandidate] = []
    message: Optional[str] = None


class NotificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    item_id: int
    alert_type: str
    title: str
    message: str
    is_read: bool
    emailed: bool
    created_at: datetime


class SettingsUpdate(BaseModel):
    reminder_days_before: Optional[int] = Field(default=None, ge=0, le=60)
    browser_notifications_enabled: Optional[bool] = None
    email_notifications_enabled: Optional[bool] = None
    recipient_email: Optional[str] = None
    smtp_host: Optional[str] = None
    smtp_port: Optional[int] = Field(default=None, ge=1, le=65535)
    smtp_username: Optional[str] = None
    smtp_password: Optional[str] = None
    smtp_use_tls: Optional[bool] = None
    gemini_api_key: Optional[str] = None


class SettingsOut(BaseModel):
    reminder_days_before: int
    browser_notifications_enabled: bool
    email_notifications_enabled: bool
    recipient_email: Optional[str]
    smtp_host: Optional[str]
    smtp_port: int
    smtp_username: Optional[str]
    has_smtp_password: bool
    smtp_use_tls: bool
    has_gemini_api_key: bool
    gemini_source: str
