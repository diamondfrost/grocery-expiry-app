export type StorageLocation = 'fridge' | 'freezer' | 'pantry' | 'counter';
export type CodeType = 'barcode' | 'qr' | 'unbranded' | 'manual';
export type ExpiryStatus =
  | 'expired'
  | 'expires_today'
  | 'expiring_soon'
  | 'fresh'
  | 'non_expiring';

export interface GroceryItem {
  id: number;
  barcode: string | null;
  code_type: CodeType;
  name: string;
  brand: string | null;
  category: string;
  storage_location: StorageLocation;
  storage_instructions: string | null;
  quantity: number;
  unit: string;
  does_not_expire: boolean;
  expiry_date: string | null;
  expiry_scanned: boolean;
  added_date: string;
  image_url: string | null;
  notes: string | null;
  is_consumed: boolean;
  days_until_expiry: number | null;
  expiry_status: ExpiryStatus;
  created_at: string;
  updated_at: string;
}

export interface GroceryItemCreatePayload {
  barcode?: string | null;
  code_type?: CodeType;
  name: string;
  brand?: string | null;
  category: string;
  storage_location: StorageLocation;
  storage_instructions?: string | null;
  quantity: number;
  unit: string;
  does_not_expire: boolean;
  expiry_date?: string | null;
  expiry_scanned?: boolean;
  image_url?: string | null;
  notes?: string | null;
  save_to_catalog?: boolean;
}

export interface BarcodeLookupResponse {
  found: boolean;
  code: string;
  code_type: CodeType;
  name: string | null;
  brand: string | null;
  category: string | null;
  storage_location: StorageLocation;
  storage_instructions: string | null;
  image_url: string | null;
  embedded_expiry_date: string | null;
  does_not_expire: boolean;
  source: string | null;
  message: string | null;
}

export interface ExpiryScanResponse {
  detected: boolean;
  engine: string;
  expiry_date: string | null;
  raw_date_text: string | null;
  confidence: number;
  candidates: string[];
  message: string | null;
}

export interface StorageInstructionSuggestion {
  storage_location: StorageLocation;
  storage_instructions: string;
}

export interface ShelfLifeEntry {
  id: string;
  name: string;
  category: string;
  keywords: string[];
  does_not_expire_option: boolean;
  fridge_days: number | null;
  freezer_days: number | null;
  pantry_days: number | null;
  counter_days: number | null;
  recommended_storage: StorageLocation;
  tips: string;
}

export interface ShelfLifeSearchResponse {
  query: string;
  best_match: ShelfLifeEntry | null;
  results: ShelfLifeEntry[];
  suggested_storage: StorageLocation;
  suggested_days: number | null;
  suggested_expiry_date: string | null;
  suggested_storage_instructions: string | null;
}

export interface ClientPrediction {
  label: string;
  confidence: number;
}

export interface VisionCandidate {
  name: string;
  category: string;
  confidence: number;
  recommended_storage: StorageLocation;
  typical_shelf_life_days: number | null;
  suggested_expiry_date: string | null;
  tips: string | null;
}

export interface VisionDetectResponse {
  detected: boolean;
  engine: string;
  primary: VisionCandidate | null;
  alternatives: VisionCandidate[];
  message: string | null;
}

export interface NotificationItem {
  id: number;
  item_id: number;
  alert_type: 'expiring_soon' | 'expires_today' | 'expired';
  title: string;
  message: string;
  is_read: boolean;
  emailed: boolean;
  created_at: string;
}

export interface AppSettings {
  reminder_days_before: number;
  browser_notifications_enabled: boolean;
  email_notifications_enabled: boolean;
  recipient_email: string | null;
  smtp_host: string | null;
  smtp_port: number;
  smtp_username: string | null;
  has_smtp_password: boolean;
  smtp_use_tls: boolean;
  has_gemini_api_key: boolean;
  gemini_source: string;
}

export interface SettingsUpdatePayload {
  reminder_days_before?: number;
  browser_notifications_enabled?: boolean;
  email_notifications_enabled?: boolean;
  recipient_email?: string | null;
  smtp_host?: string | null;
  smtp_port?: number;
  smtp_username?: string | null;
  smtp_password?: string | null;
  smtp_use_tls?: boolean;
  gemini_api_key?: string | null;
}
