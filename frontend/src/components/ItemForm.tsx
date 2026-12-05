import React, { useEffect, useState } from 'react';
import {
  CalendarCheck,
  Infinity as InfinityIcon,
  Loader2,
  Package,
  ScanLine,
  Sparkles,
} from 'lucide-react';
import { api } from '../api';
import type {
  CodeType,
  GroceryItemCreatePayload,
  StorageLocation,
} from '../types';
import { ExpiryDateScanner } from './ExpiryDateScanner';

export interface ItemFormInitialValues {
  barcode?: string | null;
  code_type?: CodeType;
  name?: string;
  brand?: string | null;
  category?: string;
  storage_location?: StorageLocation;
  storage_instructions?: string | null;
  quantity?: number;
  unit?: string;
  does_not_expire?: boolean;
  expiry_date?: string | null;
  expiry_scanned?: boolean;
  image_url?: string | null;
  notes?: string | null;
  bannerMessage?: string | null;
  bannerTone?: 'success' | 'warning' | 'info';
}

interface ItemFormProps {
  initialValues?: ItemFormInitialValues;
  categories: string[];
  isBarcodedFlow?: boolean;
  onRescanExpiry?: () => void;
  submitLabel?: string;
  onSubmit: (payload: GroceryItemCreatePayload) => Promise<void>;
  onCancel: () => void;
}

function addDaysISO(days: number): string {
  const d = new Date();
  d.setDate(d.getDate() + days);
  const yyyy = d.getFullYear();
  const mm = String(d.getMonth() + 1).padStart(2, '0');
  const dd = String(d.getDate()).padStart(2, '0');
  return `${yyyy}-${mm}-${dd}`;
}

export const ItemForm: React.FC<ItemFormProps> = ({
  initialValues,
  categories,
  isBarcodedFlow = false,
  onRescanExpiry,
  submitLabel = 'Save Grocery Item',
  onSubmit,
  onCancel,
}) => {
  const [name, setName] = useState(initialValues?.name ?? '');
  const [brand, setBrand] = useState(initialValues?.brand ?? '');
  const [barcode, setBarcode] = useState(initialValues?.barcode ?? '');
  const [codeType, setCodeType] = useState<CodeType>(
    initialValues?.code_type ?? 'manual'
  );
  const [category, setCategory] = useState(initialValues?.category ?? 'Other');
  const [storageLocation, setStorageLocation] = useState<StorageLocation>(
    initialValues?.storage_location ?? 'fridge'
  );
  const [storageInstructions, setStorageInstructions] = useState(
    initialValues?.storage_instructions ?? ''
  );
  const [quantity, setQuantity] = useState(
    String(initialValues?.quantity ?? 1)
  );
  const [unit, setUnit] = useState(initialValues?.unit ?? 'pcs');
  const [doesNotExpire, setDoesNotExpire] = useState(
    initialValues?.does_not_expire ?? false
  );
  const [expiryDate, setExpiryDate] = useState(
    initialValues?.expiry_date ?? ''
  );
  const [expiryScanned, setExpiryScanned] = useState(
    initialValues?.expiry_scanned ?? false
  );
  const [showInlineExpiryScanner, setShowInlineExpiryScanner] = useState(false);
  const [notes, setNotes] = useState(initialValues?.notes ?? '');
  const [imageUrl] = useState(initialValues?.image_url ?? null);

  const [saving, setSaving] = useState(false);
  const [suggestingStorage, setSuggestingStorage] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const hasBarcode = Boolean(barcode.trim()) || isBarcodedFlow;

  useEffect(() => {
    if (!initialValues) return;
    setName(initialValues.name ?? '');
    setBrand(initialValues.brand ?? '');
    setBarcode(initialValues.barcode ?? '');
    setCodeType(initialValues.code_type ?? 'manual');
    setCategory(initialValues.category ?? 'Other');
    setStorageLocation(initialValues.storage_location ?? 'fridge');
    setStorageInstructions(initialValues.storage_instructions ?? '');
    setQuantity(String(initialValues.quantity ?? 1));
    setUnit(initialValues.unit ?? 'pcs');
    setDoesNotExpire(initialValues.does_not_expire ?? false);
    setExpiryDate(initialValues.expiry_date ?? '');
    setExpiryScanned(initialValues.expiry_scanned ?? false);
    setNotes(initialValues.notes ?? '');
  }, [initialValues]);

  // Only used for unbranded items without a barcode/expiry label
  const handleEstimateUnbrandedShelfLife = async () => {
    if (!name.trim()) return;
    setError(null);
    try {
      const res = await api.searchShelfLife(name.trim(), storageLocation);
      if (res.best_match) {
        if (category === 'Other') {
          setCategory(res.best_match.category);
        }
        if (res.suggested_storage) {
          setStorageLocation(res.suggested_storage);
        }
        if (!storageInstructions.trim() && res.suggested_storage_instructions) {
          setStorageInstructions(res.suggested_storage_instructions);
        }
        if (
          res.best_match.does_not_expire_option &&
          res.suggested_days === null
        ) {
          setDoesNotExpire(true);
          setExpiryScanned(false);
        } else if (res.suggested_expiry_date) {
          setDoesNotExpire(false);
          setExpiryDate(res.suggested_expiry_date);
          setExpiryScanned(false);
        }
      } else {
        setError(
          `No preset shelf-life guide found for "${name.trim()}". Scan or select an expiry date below.`
        );
      }
    } catch {
      // ignore
    }
  };

  const handleSuggestStorageInstructions = async () => {
    setSuggestingStorage(true);
    try {
      const res = await api.suggestStorageInstructions(
        name.trim(),
        category,
        undefined,
        brand.trim() || undefined
      );
      setStorageInstructions(res.storage_instructions);
      if (res.storage_location) {
        setStorageLocation(res.storage_location);
      }
    } catch {
      // ignore
    } finally {
      setSuggestingStorage(false);
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);

    if (!name.trim()) {
      setError('Product Name is required.');
      return;
    }
    if (!doesNotExpire && !expiryDate) {
      setError(
        'Please scan or select an Expiry Date, or enable "Product does not expire".'
      );
      return;
    }

    setSaving(true);
    try {
      await onSubmit({
        barcode: barcode.trim() || null,
        code_type: barcode.trim() && codeType === 'manual' ? 'barcode' : codeType,
        name: name.trim(),
        brand: brand.trim() || null,
        category,
        storage_location: storageLocation,
        storage_instructions: storageInstructions.trim() || null,
        quantity: Math.max(0.1, Number(quantity) || 1),
        unit: unit.trim() || 'pcs',
        does_not_expire: doesNotExpire,
        expiry_date: doesNotExpire ? null : expiryDate,
        expiry_scanned: doesNotExpire ? false : expiryScanned,
        image_url: imageUrl,
        notes: notes.trim() || null,
        save_to_catalog: true,
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save item.');
    } finally {
      setSaving(false);
    }
  };

  const bannerToneClasses = {
    success: 'form-banner--success',
    warning: 'form-banner--warning',
    info: 'form-banner--info',
  };

  return (
    <form onSubmit={handleSubmit} className="form-stack">
      {initialValues?.bannerMessage && (
        <div
          className={`form-banner ${
            bannerToneClasses[initialValues.bannerTone ?? 'info']
          }`}
        >
          {initialValues.bannerMessage}
        </div>
      )}

      {error && (
        <div className="form-banner form-banner--danger">{error}</div>
      )}

      <div className="form-grid">
        {/* Product Name (Shelf-life estimation shown ONLY when unbranded / no barcode) */}
        <div className="form-field form-field--full">
          <div className="form-label-row">
            <label className="form-label">Product Name *</label>
            {!hasBarcode && (
              <button
                type="button"
                onClick={handleEstimateUnbrandedShelfLife}
                disabled={!name.trim()}
                className="form-link-action"
              >
                <Sparkles className="icon-sm" />
                Lookup usual shelf life (unbranded)
              </button>
            )}
          </div>
          <input
            type="text"
            required
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="e.g., Organic Whole Milk, Sourdough Bread, Chicken Breast"
            className="form-input"
          />
        </div>

        {/* Product Brand */}
        <div className="form-field">
          <label className="form-label">
            Product Brand{' '}
            <span className="form-label-optional">(optional)</span>
          </label>
          <input
            type="text"
            value={brand}
            onChange={(e) => setBrand(e.target.value)}
            placeholder="e.g., Horizon, Ferrero, or Unbranded"
            className="form-input"
          />
        </div>

        {/* Barcode / QR Code */}
        <div className="form-field">
          <label className="form-label">
            Barcode / QR Code{' '}
            <span className="form-label-optional">(optional)</span>
          </label>
          <input
            type="text"
            value={barcode}
            onChange={(e) => setBarcode(e.target.value)}
            placeholder="Scanned or manual code"
            className="form-input form-input--mono"
          />
        </div>

        {/* Category */}
        <div className="form-field">
          <label className="form-label">Category</label>
          <select
            value={category}
            onChange={(e) => setCategory(e.target.value)}
            className="form-select"
          >
            {categories.map((cat) => (
              <option key={cat} value={cat}>
                {cat}
              </option>
            ))}
          </select>
        </div>

        {/* Quantity & Unit */}
        <div className="form-grid--2-inline">
          <div className="form-field">
            <label className="form-label">Quantity</label>
            <input
              type="number"
              step="0.1"
              min="0.1"
              value={quantity}
              onChange={(e) => setQuantity(e.target.value)}
              className="form-input"
            />
          </div>
          <div className="form-field">
            <label className="form-label">Unit</label>
            <select
              value={unit}
              onChange={(e) => setUnit(e.target.value)}
              className="form-select"
            >
              <option value="pcs">pcs</option>
              <option value="pack">pack</option>
              <option value="loaf">loaf</option>
              <option value="bottle">bottle</option>
              <option value="carton">carton</option>
              <option value="can">can</option>
              <option value="bag">bag</option>
              <option value="kg">kg</option>
              <option value="lb">lb</option>
            </select>
          </div>
        </div>
      </div>

      {/* Expiry Date Section (with Scanned Expiry badge & separate Camera Expiry Scan) */}
      <div className="form-panel">
        <label className="form-toggle-row">
          <div className="form-panel-heading">
            <div className="form-panel-icon form-panel-icon--accent">
              <InfinityIcon className="icon-md" />
            </div>
            <div>
              <span className="form-panel-title">Product does not expire</span>
              <span className="form-panel-hint">
                Enable for non-perishables like pure honey, salt, sugar, or vinegar
              </span>
            </div>
          </div>
          <input
            type="checkbox"
            checked={doesNotExpire}
            onChange={(e) => {
              setDoesNotExpire(e.target.checked);
              if (e.target.checked) {
                setShowInlineExpiryScanner(false);
              }
            }}
            className="form-checkbox"
          />
        </label>

        {!doesNotExpire && (
          <div className="form-panel-divider">
            <div className="form-label-row">
              <div className="form-label-group">
                <label className="form-label">
                  {hasBarcode
                    ? 'Package Expiry Date *'
                    : 'Expiry / Best-Before Date *'}
                </label>
                {expiryScanned && expiryDate && (
                  <span className="form-scanned-badge">
                    <CalendarCheck className="icon-xs" />
                    Scanned Expiry Date
                  </span>
                )}
              </div>

              <button
                type="button"
                onClick={() => {
                  if (onRescanExpiry) {
                    onRescanExpiry();
                  } else {
                    setShowInlineExpiryScanner((prev) => !prev);
                  }
                }}
                className="form-btn form-btn--primary form-btn--sm"
              >
                <ScanLine className="icon-sm" />
                {expiryScanned
                  ? 'Rescan Expiry Date'
                  : 'Scan Expiry Date on Camera'}
              </button>
            </div>

            {showInlineExpiryScanner && (
              <div className="form-inline-scanner">
                <ExpiryDateScanner
                  compact={true}
                  onExpiryScanned={(isoDate) => {
                    setExpiryDate(isoDate);
                    setExpiryScanned(true);
                    setShowInlineExpiryScanner(false);
                  }}
                  onSkipToManual={() => setShowInlineExpiryScanner(false)}
                />
              </div>
            )}

            <input
              type="date"
              required={!doesNotExpire}
              value={expiryDate}
              onChange={(e) => {
                setExpiryDate(e.target.value);
                setExpiryScanned(false);
              }}
              className="form-input"
            />

            {/* Show quick shelf-life presets only when not using a scanned barcode expiry */}
            {!hasBarcode && (
              <div className="preset-chips">
                {[
                  { label: '+2 days', days: 2 },
                  { label: '+5 days', days: 5 },
                  { label: '+1 week', days: 7 },
                  { label: '+2 weeks', days: 14 },
                  { label: '+1 month', days: 30 },
                ].map((preset) => (
                  <button
                    key={preset.label}
                    type="button"
                    onClick={() => {
                      setExpiryDate(addDaysISO(preset.days));
                      setExpiryScanned(false);
                    }}
                    className="preset-chip"
                  >
                    {preset.label}
                  </button>
                ))}
              </div>
            )}
          </div>
        )}
      </div>

      {/* Dedicated Storage Instructions Section (for ALL items: branded/unbranded, barcoded/not, expiring/non-expiring) */}
      <div className="form-panel">
        <div className="form-panel-header">
          <div className="form-panel-heading">
            <div className="form-panel-icon form-panel-icon--info">
              <Package className="icon-md" />
            </div>
            <div>
              <span className="form-panel-title">
                Storage Location & Instructions
              </span>
              <span className="form-panel-hint">
                Applies to all items (branded or unbranded, expiring or non-expiring)
              </span>
            </div>
          </div>

          <button
            type="button"
            onClick={handleSuggestStorageInstructions}
            disabled={suggestingStorage}
            className="form-link-action form-link-action--loading"
          >
            {suggestingStorage ? (
              <>
                <Loader2 className="icon-sm icon-spin" />
                {brand.trim()
                  ? `Fetching ${brand.trim()} storage standard...`
                  : 'Fetching storage guidance...'}
              </>
            ) : (
              <>
                <Sparkles className="icon-sm" />
                Suggest recommended instructions
              </>
            )}
          </button>
        </div>

        <div className="form-grid--3">
          <div className="form-field">
            <label className="form-label">Where Stored</label>
            <select
              value={storageLocation}
              onChange={(e) =>
                setStorageLocation(e.target.value as StorageLocation)
              }
              className="form-select"
            >
              <option value="fridge">Refrigerator (Fridge)</option>
              <option value="freezer">Freezer</option>
              <option value="pantry">Pantry / Cupboard</option>
              <option value="counter">Countertop</option>
            </select>
          </div>

          <div className="form-field form-field--span-2">
            <label className="form-label">Storage Instructions</label>
            <textarea
              rows={2}
              value={storageInstructions}
              onChange={(e) => setStorageInstructions(e.target.value)}
              placeholder="e.g., Keep refrigerated at ≤4°C after opening; store sealed away from moisture..."
              className="form-textarea"
            />
          </div>
        </div>
      </div>

      {/* Additional Notes */}
      <div className="form-field">
        <label className="form-label">
          Additional Notes{' '}
          <span className="form-label-optional">(optional)</span>
        </label>
        <input
          type="text"
          value={notes}
          onChange={(e) => setNotes(e.target.value)}
          placeholder="e.g., Bought 2-for-1, opened today..."
          className="form-input"
        />
      </div>

      <div className="form-actions">
        <button
          type="button"
          onClick={onCancel}
          className="form-btn form-btn--secondary"
        >
          Cancel
        </button>
        <button
          type="submit"
          disabled={saving}
          className="form-btn form-btn--primary"
        >
          {saving ? 'Saving...' : submitLabel}
        </button>
      </div>
    </form>
  );
};
