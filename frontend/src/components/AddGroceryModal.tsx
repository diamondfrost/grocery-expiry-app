import React, { useState } from 'react';
import {
  CheckCircle2,
  ChevronRight,
  Edit3,
  QrCode,
  ScanLine,
  Sparkles,
  X,
} from 'lucide-react';
import { api } from '../api';
import type {
  BarcodeLookupResponse,
  GroceryItemCreatePayload,
  ShelfLifeEntry,
  StorageLocation,
  VisionCandidate,
} from '../types';
import { BarcodeScanner } from './BarcodeScanner';
import { ExpiryDateScanner } from './ExpiryDateScanner';
import { ItemForm, type ItemFormInitialValues } from './ItemForm';
import { UnbrandedDetector } from './UnbrandedDetector';

export type AddModalTab = 'barcode' | 'unbranded' | 'manual';
type BarcodeFlowStep = 'scan_barcode' | 'scan_expiry' | 'review';

interface AddGroceryModalProps {
  initialTab: AddModalTab;
  categories: string[];
  onClose: () => void;
  onItemCreated: () => void;
}

function addDaysISO(days: number): string {
  const d = new Date();
  d.setDate(d.getDate() + days);
  const yyyy = d.getFullYear();
  const mm = String(d.getMonth() + 1).padStart(2, '0');
  const dd = String(d.getDate()).padStart(2, '0');
  return `${yyyy}-${mm}-${dd}`;
}

function escapeRegExp(value: string): string {
  return value.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

function cleanProductName(
  rawName?: string | null,
  barcode?: string | null
): string {
  if (!rawName) return '';
  let cleaned = rawName.trim();
  if (!cleaned) return '';

  const trimmedBarcode = barcode?.trim() ?? '';

  let prev = '';
  while (cleaned !== prev) {
    prev = cleaned;

    cleaned = cleaned
      .replace(
        /^(?:(?:bar\s*code|barcode|qr(?:\s*code)?|ean(?:-?13|-?8)?|upc(?:-?[ae])?|gtin)\s*[:#-]?\s*|code\s*[:#-]\s*)/i,
        ''
      )
      .trim();

    if (trimmedBarcode.length >= 4) {
      const escapedCode = escapeRegExp(trimmedBarcode);
      const exactCodePattern = new RegExp(
        `^[(\\[]?${escapedCode}[)\\]]?(?:\\s*[-–—:|•/]+\\s*|\\s+|$)`,
        'i'
      );
      cleaned = cleaned.replace(exactCodePattern, '').trim();
    }

    cleaned = cleaned
      .replace(/^[(\[]?\d{8,14}[)\]]?(?:\s*[-–—:|•/]+\s*|\s+|$)/, '')
      .trim();

    cleaned = cleaned.replace(/^[-–—:|•/]+\s*/, '').trim();
  }

  return cleaned;
}

export const AddGroceryModal: React.FC<AddGroceryModalProps> = ({
  initialTab,
  categories,
  onClose,
  onItemCreated,
}) => {
  const [activeTab, setActiveTab] = useState<AddModalTab>(initialTab);

  // Two-step scan state inside the Barcode / QR flow
  const [barcodeStep, setBarcodeStep] =
    useState<BarcodeFlowStep>('scan_barcode');
  const [isLookingUpCode, setIsLookingUpCode] = useState(false);
  const [scannedProduct, setScannedProduct] =
    useState<BarcodeLookupResponse | null>(null);

  const [formInitialValues, setFormInitialValues] = useState<
    ItemFormInitialValues | undefined
  >(undefined);

  // Step 1 complete -> advance to Step 2 (Scan Expiry Date)
  const handleCodeDetected = async (code: string) => {
    setIsLookingUpCode(true);
    try {
      const result = await api.lookupBarcodeOrQr(code);
      const cleanedName = cleanProductName(result.name, result.code);
      const normalizedResult: BarcodeLookupResponse = {
        ...result,
        name: cleanedName || null,
      };
      setScannedProduct(normalizedResult);

      if (normalizedResult.does_not_expire) {
        // Non-expiring catalog item -> go straight to review with storage instructions
        setFormInitialValues({
          barcode: normalizedResult.code,
          code_type: normalizedResult.code_type,
          name: cleanedName,
          brand: normalizedResult.brand ?? '',
          category: normalizedResult.category ?? 'Other',
          storage_location: normalizedResult.storage_location,
          storage_instructions: normalizedResult.storage_instructions,
          does_not_expire: true,
          expiry_date: null,
          expiry_scanned: false,
          image_url: normalizedResult.image_url,
          bannerMessage:
            normalizedResult.message ??
            (cleanedName
              ? `Found "${cleanedName}" (marked as non-expiring). Review storage instructions and save!`
              : 'Product marked as non-expiring. Enter Product Name and review storage instructions below!'),
          bannerTone: 'success',
        });
        setBarcodeStep('review');
      } else if (normalizedResult.embedded_expiry_date) {
        // QR code already embedded an explicit expiry date -> treat as scanned & go to review (rescan still available)
        setFormInitialValues({
          barcode: normalizedResult.code,
          code_type: normalizedResult.code_type,
          name: cleanedName,
          brand: normalizedResult.brand ?? '',
          category: normalizedResult.category ?? 'Other',
          storage_location: normalizedResult.storage_location,
          storage_instructions: normalizedResult.storage_instructions,
          does_not_expire: false,
          expiry_date: normalizedResult.embedded_expiry_date,
          expiry_scanned: true,
          image_url: normalizedResult.image_url,
          bannerMessage: `Scanned ${normalizedResult.code_type.toUpperCase()} & embedded expiry date (${
            normalizedResult.embedded_expiry_date
          }). Review storage instructions and save!`,
          bannerTone: 'success',
        });
        setBarcodeStep('review');
      } else {
        // Standard barcode flow -> move immediately to Step 2: Scan Package Expiry Date!
        setBarcodeStep('scan_expiry');
      }
    } catch {
      const fallback: BarcodeLookupResponse = {
        found: false,
        code,
        code_type: 'barcode',
        name: null,
        brand: null,
        category: 'Other',
        storage_location: 'pantry',
        storage_instructions:
          'Store in a cool, dry place and follow package storage instructions once opened.',
        image_url: null,
        embedded_expiry_date: null,
        does_not_expire: false,
        source: null,
        message: null,
      };
      setScannedProduct(fallback);
      setBarcodeStep('scan_expiry');
    } finally {
      setIsLookingUpCode(false);
    }
  };

  // Step 2 complete -> advance to Step 3 (Review Details & Storage Instructions)
  const finalizeBarcodeToReview = (opts: {
    expiryDate: string | null;
    expiryScanned: boolean;
    doesNotExpire: boolean;
    rawLabelText?: string | null;
  }) => {
    const prod = scannedProduct;
    if (!prod) return;

    const cleanedName = cleanProductName(prod.name, prod.code);
    const hasRecognizedProduct = prod.found && Boolean(cleanedName);

    let bannerMessage = '';
    let bannerTone: 'success' | 'warning' | 'info' = 'success';

    if (hasRecognizedProduct) {
      if (opts.doesNotExpire) {
        bannerMessage = `Barcode matched "${cleanedName}" and marked as Does Not Expire. Confirm storage instructions below.`;
      } else if (opts.expiryScanned && opts.expiryDate) {
        bannerMessage = `Scanned barcode for "${cleanedName}" and package expiry date (${opts.expiryDate}${
          opts.rawLabelText ? ` from "${opts.rawLabelText}"` : ''
        }). Confirm storage instructions and save!`;
      } else {
        bannerMessage = `Barcode matched "${cleanedName}". Select the package expiry date and confirm storage instructions below.`;
        bannerTone = 'info';
      }
    } else {
      bannerTone = 'warning';
      bannerMessage = opts.expiryScanned
        ? `Scanned barcode and expiry date (${opts.expiryDate}). Enter Product Name, Brand & Storage Instructions below—we'll remember this product for future scans!`
        : `This barcode isn't in the catalog yet. Enter Product Name, Brand, Expiry Date & Storage Instructions below.`;
    }

    setFormInitialValues({
      barcode: prod.code,
      code_type: prod.code_type,
      name: hasRecognizedProduct ? cleanedName : '',
      brand: prod.brand ?? '',
      category: prod.category ?? 'Other',
      storage_location: prod.storage_location,
      storage_instructions: prod.storage_instructions ?? '',
      does_not_expire: opts.doesNotExpire,
      expiry_date: opts.expiryDate,
      expiry_scanned: opts.expiryScanned,
      image_url: prod.image_url,
      bannerMessage,
      bannerTone,
    });
    setBarcodeStep('review');
  };

  // Unbranded AI confirmation -> uses usual shelf life + storage instructions
  const handleConfirmVisionCandidate = (
    candidate: VisionCandidate,
    capturedImage: string | null
  ) => {
    const expDate =
      candidate.suggested_expiry_date ??
      (candidate.typical_shelf_life_days
        ? addDaysISO(candidate.typical_shelf_life_days)
        : addDaysISO(5));

    setFormInitialValues({
      barcode: null,
      code_type: 'unbranded',
      name: candidate.name,
      brand: 'Unbranded / Fresh',
      category: candidate.category,
      storage_location: candidate.recommended_storage,
      storage_instructions:
        candidate.tips ??
        'Store properly sealed and check freshness regularly.',
      does_not_expire: false,
      expiry_date: expDate,
      expiry_scanned: false,
      image_url: capturedImage,
      bannerMessage: `Confirmed unbranded "${candidate.name}"! Usual shelf life in ${
        candidate.recommended_storage
      } is ~${
        candidate.typical_shelf_life_days ?? 5
      } days. Review storage instructions and save.`,
      bannerTone: 'success',
    });
    setActiveTab('manual');
  };

  const handleSelectShelfLife = (
    entry: ShelfLifeEntry,
    chosenStorage: StorageLocation,
    days: number | null,
    customName?: string,
    capturedImage?: string | null
  ) => {
    const nonExp = entry.does_not_expire_option && days === null;
    setFormInitialValues({
      barcode: null,
      code_type: 'unbranded',
      name: customName || entry.name,
      brand: 'Unbranded / Fresh',
      category: entry.category,
      storage_location: chosenStorage,
      storage_instructions: entry.tips,
      does_not_expire: nonExp,
      expiry_date: nonExp ? null : addDaysISO(days ?? 5),
      expiry_scanned: false,
      image_url: capturedImage ?? null,
      bannerMessage: nonExp
        ? `"${entry.name}" marked as non-expiring. Review storage instructions below.`
        : `Applied usual shelf life for unbranded "${entry.name}" (~${days} days in ${chosenStorage}) and recommended storage instructions.`,
      bannerTone: 'info',
    });
    setActiveTab('manual');
  };

  const handleCreateSubmit = async (payload: GroceryItemCreatePayload) => {
    const cleanedName = cleanProductName(payload.name, payload.barcode);
    await api.createItem({
      ...payload,
      name: cleanedName || payload.name.trim(),
    });
    onItemCreated();
    onClose();
  };

  return (
    <div className="modal-backdrop">
      <div className="modal-dialog">
        {/* Header */}
        <div className="modal-header">
          <div>
            <h2 className="modal-title">Add Grocery Item</h2>
            <p className="modal-subtitle">
              Scan barcode then expiry date, detect unbranded items, or enter manually
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="modal-close-btn"
            aria-label="Close modal"
          >
            <X className="icon-lg" />
          </button>
        </div>

        {/* Mode Tabs */}
        <div className="modal-tabs">
          <button
            type="button"
            onClick={() => setActiveTab('barcode')}
            className={`modal-tab ${
              activeTab === 'barcode' ? 'modal-tab--active' : ''
            }`}
          >
            <QrCode className="icon-md" />
            <span>Barcode + Expiry</span>
          </button>
          <button
            type="button"
            onClick={() => setActiveTab('unbranded')}
            className={`modal-tab ${
              activeTab === 'unbranded' ? 'modal-tab--active' : ''
            }`}
          >
            <Sparkles className="icon-md" />
            <span>Unbranded AI</span>
          </button>
          <button
            type="button"
            onClick={() => {
              setFormInitialValues(undefined);
              setActiveTab('manual');
            }}
            className={`modal-tab ${
              activeTab === 'manual' ? 'modal-tab--active' : ''
            }`}
          >
            <Edit3 className="icon-md" />
            <span>Manual Entry</span>
          </button>
        </div>

        {/* Body */}
        <div className="modal-body">
          {activeTab === 'barcode' && (
            <>
              {/* 3-Step Stepper Indicator: 1. Scan Barcode -> 2. Scan Expiry Date -> 3. Confirm & Save */}
              <div className="stepper">
                <button
                  type="button"
                  onClick={() => setBarcodeStep('scan_barcode')}
                  className={`stepper-step ${
                    barcodeStep === 'scan_barcode' ? 'stepper-step--active' : ''
                  }`}
                >
                  <span
                    className={`stepper-badge ${
                      barcodeStep === 'scan_barcode'
                        ? 'stepper-badge--active'
                        : scannedProduct
                        ? 'stepper-badge--done'
                        : ''
                    }`}
                  >
                    1
                  </span>
                  <span>Scan Barcode</span>
                </button>

                <ChevronRight className="stepper-chevron" />

                <button
                  type="button"
                  disabled={!scannedProduct}
                  onClick={() => scannedProduct && setBarcodeStep('scan_expiry')}
                  className={`stepper-step ${
                    barcodeStep === 'scan_expiry' ? 'stepper-step--active' : ''
                  }`}
                >
                  <span
                    className={`stepper-badge ${
                      barcodeStep === 'scan_expiry'
                        ? 'stepper-badge--active'
                        : ''
                    }`}
                  >
                    2
                  </span>
                  <span>Scan Expiry Date</span>
                </button>

                <ChevronRight className="stepper-chevron" />

                <span
                  className={`stepper-step ${
                    barcodeStep === 'review'
                      ? 'stepper-step--active'
                      : 'stepper-step--muted'
                  }`}
                >
                  <span
                    className={`stepper-badge ${
                      barcodeStep === 'review' ? 'stepper-badge--active' : ''
                    }`}
                  >
                    3
                  </span>
                  <span>Review & Storage</span>
                </span>
              </div>

              {barcodeStep === 'scan_barcode' && (
                <BarcodeScanner
                  onCodeDetected={handleCodeDetected}
                  isLookingUp={isLookingUpCode}
                />
              )}

              {barcodeStep === 'scan_expiry' && scannedProduct && (
                <div className="modal-step-stack">
                  {/* Summary of Step 1 Scanned Barcode */}
                  <div className="modal-step-summary">
                    <div className="modal-step-summary-info">
                      <CheckCircle2 className="icon-lg icon-accent" />
                      <div className="modal-step-summary-text">
                        <p className="modal-step-summary-title">
                          {scannedProduct.found && scannedProduct.name
                            ? `${
                                scannedProduct.brand
                                  ? `${scannedProduct.brand} • `
                                  : ''
                              }${scannedProduct.name}`
                            : 'New Product Scanned'}
                        </p>
                        <p className="modal-step-summary-desc">
                          <ScanLine className="icon-xs icon-accent" />
                          Step 2: Now scan the printed expiry / best-before date on the package
                        </p>
                      </div>
                    </div>
                    <button
                      type="button"
                      onClick={() => setBarcodeStep('scan_barcode')}
                      className="modal-link-btn"
                    >
                      Rescan Barcode
                    </button>
                  </div>

                  <ExpiryDateScanner
                    onExpiryScanned={(isoDate, rawText) =>
                      finalizeBarcodeToReview({
                        expiryDate: isoDate,
                        expiryScanned: true,
                        doesNotExpire: false,
                        rawLabelText: rawText,
                      })
                    }
                    onDoesNotExpire={() =>
                      finalizeBarcodeToReview({
                        expiryDate: null,
                        expiryScanned: false,
                        doesNotExpire: true,
                      })
                    }
                    onSkipToManual={() =>
                      finalizeBarcodeToReview({
                        expiryDate: '',
                        expiryScanned: false,
                        doesNotExpire: false,
                      })
                    }
                  />
                </div>
              )}

              {barcodeStep === 'review' && (
                <ItemForm
                  initialValues={formInitialValues}
                  categories={categories}
                  isBarcodedFlow={true}
                  onRescanExpiry={() => setBarcodeStep('scan_expiry')}
                  onSubmit={handleCreateSubmit}
                  onCancel={onClose}
                />
              )}
            </>
          )}

          {activeTab === 'unbranded' && (
            <UnbrandedDetector
              onConfirmCandidate={handleConfirmVisionCandidate}
              onSelectShelfLifeEntry={handleSelectShelfLife}
            />
          )}

          {activeTab === 'manual' && (
            <ItemForm
              initialValues={formInitialValues}
              categories={categories}
              onSubmit={handleCreateSubmit}
              onCancel={onClose}
            />
          )}
        </div>
      </div>
    </div>
  );
};
