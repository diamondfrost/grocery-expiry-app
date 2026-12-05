import React, { useEffect, useRef, useState } from 'react';
import {
  Camera,
  CheckCircle2,
  HelpCircle,
  ImageUp,
  Loader2,
  RefreshCw,
  Search,
  Sparkles,
  XCircle,
} from 'lucide-react';
import { api } from '../api';
import type {
  ClientPrediction,
  ShelfLifeEntry,
  StorageLocation,
  VisionCandidate,
  VisionDetectResponse,
} from '../types';

interface UnbrandedDetectorProps {
  onConfirmCandidate: (
    candidate: VisionCandidate,
    capturedImage: string | null
  ) => void;
  onSelectShelfLifeEntry: (
    entry: ShelfLifeEntry,
    chosenStorage: StorageLocation,
    days: number | null,
    customName?: string,
    capturedImage?: string | null
  ) => void;
}

// Lazy singleton for TensorFlow.js MobileNet so we only load it once when needed
let mobilenetPromise: Promise<{
  classify: (
    img: HTMLVideoElement | HTMLImageElement | HTMLCanvasElement,
    topk?: number
  ) => Promise<Array<{ className: string; probability: number }>>;
}> | null = null;

async function getMobileNetModel() {
  if (!mobilenetPromise) {
    mobilenetPromise = (async () => {
      const tf = await import('@tensorflow/tfjs');
      await tf.ready();
      const mobilenet = await import('@tensorflow-models/mobilenet');
      return mobilenet.load({ version: 2, alpha: 1.0 });
    })();
  }
  return mobilenetPromise;
}

export const UnbrandedDetector: React.FC<UnbrandedDetectorProps> = ({
  onConfirmCandidate,
  onSelectShelfLifeEntry,
}) => {
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const streamRef = useRef<MediaStream | null>(null);

  const [cameraReady, setCameraReady] = useState(false);
  const [cameraError, setCameraError] = useState<string | null>(null);
  const [capturedImage, setCapturedImage] = useState<string | null>(null);
  const [isDetecting, setIsDetecting] = useState(false);
  const [detectionResult, setDetectionResult] =
    useState<VisionDetectResponse | null>(null);

  // Manual rejection / shelf-life search state
  const [showShelfLifeSearch, setShowShelfLifeSearch] = useState(false);
  const [searchQuery, setSearchQuery] = useState('');
  const [storagePref, setStoragePref] = useState<StorageLocation>('fridge');
  const [shelfResults, setShelfResults] = useState<ShelfLifeEntry[]>([]);
  const [isSearchingShelf, setIsSearchingShelf] = useState(false);

  const stopCamera = () => {
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((t) => t.stop());
      streamRef.current = null;
    }
    setCameraReady(false);
  };

  const startCamera = async () => {
    setCameraError(null);
    setCapturedImage(null);
    setDetectionResult(null);
    try {
      stopCamera();
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: 'environment', width: { ideal: 960 } },
        audio: false,
      });
      streamRef.current = stream;
      if (videoRef.current) {
        videoRef.current.srcObject = stream;
        await videoRef.current.play();
      }
      setCameraReady(true);
    } catch (err) {
      setCameraError(
        err instanceof Error
          ? `Camera unavailable (${err.message}). Upload a photo or search usual shelf life below.`
          : 'Could not open camera. Upload a photo or search usual shelf life below.'
      );
    }
  };

  useEffect(() => {
    startCamera();
    return () => stopCamera();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const runDetectionOnCanvas = async (canvas: HTMLCanvasElement) => {
    setIsDetecting(true);
    setDetectionResult(null);
    setShowShelfLifeSearch(false);

    const dataUrl = canvas.toDataURL('image/jpeg', 0.82);
    setCapturedImage(dataUrl);
    stopCamera();

    let clientPredictions: ClientPrediction[] = [];
    try {
      const model = await getMobileNetModel();
      const rawPreds = await model.classify(canvas, 5);
      clientPredictions = rawPreds.map((p) => ({
        label: p.className,
        confidence: p.probability,
      }));
    } catch {
      // Even if WebGL/TFJS fails on a device, backend Gemini Vision or manual shelf-life search works
    }

    try {
      const response = await api.detectUnbranded(dataUrl, clientPredictions);
      setDetectionResult(response);
      if (!response.detected) {
        setShowShelfLifeSearch(true);
      }
    } catch (err) {
      setDetectionResult({
        detected: false,
        engine: 'fallback',
        primary: null,
        alternatives: [],
        message:
          err instanceof Error
            ? err.message
            : 'Detection failed. Search usual shelf life manually below.',
      });
      setShowShelfLifeSearch(true);
    } finally {
      setIsDetecting(false);
    }
  };

  const handleCaptureFrame = async () => {
    const video = videoRef.current;
    if (!video || !video.videoWidth) return;
    const canvas = document.createElement('canvas');
    const scale = Math.min(1, 720 / video.videoWidth);
    canvas.width = Math.round(video.videoWidth * scale);
    canvas.height = Math.round(video.videoHeight * scale);
    const ctx = canvas.getContext('2d');
    if (!ctx) return;
    ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
    await runDetectionOnCanvas(canvas);
  };

  const handlePhotoUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const img = new Image();
    const objectUrl = URL.createObjectURL(file);
    img.onload = async () => {
      const canvas = document.createElement('canvas');
      const scale = Math.min(1, 720 / img.width);
      canvas.width = Math.round(img.width * scale);
      canvas.height = Math.round(img.height * scale);
      const ctx = canvas.getContext('2d');
      if (ctx) {
        ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
        await runDetectionOnCanvas(canvas);
      }
      URL.revokeObjectURL(objectUrl);
    };
    img.src = objectUrl;
    e.target.value = '';
  };

  // Run shelf-life search whenever user types in the manual shelf-life lookup
  useEffect(() => {
    if (!showShelfLifeSearch) return;
    let active = true;
    setIsSearchingShelf(true);
    const timer = setTimeout(async () => {
      try {
        const res = await api.searchShelfLife(searchQuery, storagePref);
        if (active) {
          setShelfResults(res.results);
        }
      } catch {
        // ignore
      } finally {
        if (active) setIsSearchingShelf(false);
      }
    }, 180);
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [searchQuery, storagePref, showShelfLifeSearch]);

  const getDaysForEntry = (
    entry: ShelfLifeEntry,
    loc: StorageLocation
  ): number | null => {
    const map: Record<StorageLocation, number | null> = {
      fridge: entry.fridge_days,
      freezer: entry.freezer_days,
      pantry: entry.pantry_days,
      counter: entry.counter_days,
    };
    return map[loc] ?? map[entry.recommended_storage] ?? null;
  };

  return (
    <div className="scanner-stack">
      {/* Camera / Captured Preview */}
      <div className="scanner-viewport">
        {capturedImage ? (
          <img
            src={capturedImage}
            alt="Captured grocery item"
            className="scanner-media"
          />
        ) : (
          <video
            ref={videoRef}
            playsInline
            muted
            className="scanner-media"
          />
        )}

        {!capturedImage && !cameraReady && (
          <div className="scanner-overlay">
            <Camera className="icon-hero icon-muted" />
            <p className="scanner-overlay-text">
              {cameraError || 'Point your camera at produce, bread, meat, or any unbranded item.'}
            </p>
            <button
              type="button"
              onClick={startCamera}
              className="form-btn form-btn--primary"
            >
              Retry Camera
            </button>
          </div>
        )}

        {isDetecting && (
          <div className="scanner-overlay scanner-overlay--loading">
            <Loader2 className="icon-2xl icon-accent-bright icon-spin" />
            <span className="scanner-overlay-status">
              Identifying grocery item & usual shelf life...
            </span>
          </div>
        )}
      </div>

      {/* Capture / Retake / Upload actions */}
      <div className="scanner-actions">
        {!capturedImage ? (
          <button
            type="button"
            disabled={!cameraReady || isDetecting}
            onClick={handleCaptureFrame}
            className="form-btn form-btn--primary form-btn--lg scanner-btn-grow"
          >
            <Sparkles className="icon-md" />
            Detect Item on Camera
          </button>
        ) : (
          <button
            type="button"
            onClick={startCamera}
            className="form-btn form-btn--secondary form-btn--lg"
          >
            <RefreshCw className="icon-md" />
            Retake Photo
          </button>
        )}

        <label className="form-btn form-btn--secondary form-btn--lg">
          <ImageUp className="icon-md icon-accent" />
          Upload Item Photo
          <input
            type="file"
            accept="image/*"
            onChange={handlePhotoUpload}
            className="scanner-hidden"
          />
        </label>

        {!showShelfLifeSearch && (
          <button
            type="button"
            onClick={() => setShowShelfLifeSearch(true)}
            className="form-btn form-btn--ghost-accent form-btn--lg"
          >
            <Search className="icon-md" />
            Search Shelf Life Manually
          </button>
        )}
      </div>

      {/* Confirmation Prompt Card when item is detected */}
      {detectionResult?.detected && detectionResult.primary && (
        <div className="scanner-result-card">
          <div className="scanner-result-header">
            <div>
              <span className="scanner-result-eyebrow">
                <HelpCircle className="icon-sm" />
                Confirm Detected Item ({Math.round(detectionResult.primary.confidence * 100)}% match)
              </span>
              <h4 className="scanner-result-title scanner-result-title--md">
                Is this {detectionResult.primary.name}?
              </h4>
              <p className="scanner-result-meta">
                Category: <strong>{detectionResult.primary.category}</strong> • Recommended:{' '}
                <strong className="scanner-result-meta--capitalize">
                  {detectionResult.primary.recommended_storage}
                </strong>{' '}
                {detectionResult.primary.typical_shelf_life_days
                  ? `(~${detectionResult.primary.typical_shelf_life_days} days shelf life)`
                  : ''}
              </p>
            </div>
            <span className="scanner-engine-pill">
              {detectionResult.engine === 'gemini-2.5-flash'
                ? 'Gemini Vision'
                : 'Local Camera ML'}
            </span>
          </div>

          {detectionResult.primary.tips && (
            <p className="scanner-tip-box">
              💡 {detectionResult.primary.tips}
            </p>
          )}

          <div className="scanner-actions">
            <button
              type="button"
              onClick={() =>
                onConfirmCandidate(detectionResult.primary!, capturedImage)
              }
              className="form-btn form-btn--primary"
            >
              <CheckCircle2 className="icon-md" />
              Yes, Confirm & Set Expiry
            </button>
            <button
              type="button"
              onClick={() => {
                setShowShelfLifeSearch(true);
                setSearchQuery('');
              }}
              className="form-btn form-btn--secondary"
            >
              <XCircle className="icon-md icon-danger" />
              No, Enter Manually & Search Shelf Life
            </button>
          </div>

          {detectionResult.alternatives.length > 0 && (
            <div className="scanner-result-alts">
              <p className="scanner-demo-label">
                Or did you mean one of these?
              </p>
              <div className="preset-chips">
                {detectionResult.alternatives.map((alt) => (
                  <button
                    key={alt.name}
                    type="button"
                    onClick={() => onConfirmCandidate(alt, capturedImage)}
                    className="preset-chip"
                  >
                    {alt.name}{' '}
                    {alt.typical_shelf_life_days
                      ? `(~${alt.typical_shelf_life_days}d)`
                      : ''}
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>
      )}

      {/* Not detected notice */}
      {detectionResult && !detectionResult.detected && (
        <div className="form-banner form-banner--warning">
          {detectionResult.message}
        </div>
      )}

      {/* Manual Item Entry + Usual Shelf-Life Lookup */}
      {showShelfLifeSearch && (
        <div className="shelf-panel">
          <div>
            <h4 className="shelf-panel-title">
              Enter Unbranded Item & Find Usual Shelf Life
            </h4>
            <p className="shelf-panel-subtitle">
              Search items like bread, chicken, ground beef, milk, strawberries, eggs, etc.
            </p>
          </div>

          <div className="shelf-search-row">
            <div className="shelf-search-input-wrap">
              <Search className="shelf-search-icon" />
              <input
                type="text"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Type item (e.g., sourdough bread, raw chicken, apples)..."
                className="form-input shelf-search-input"
                autoFocus
              />
            </div>

            <select
              value={storagePref}
              onChange={(e) => setStoragePref(e.target.value as StorageLocation)}
              className="form-select shelf-storage-select"
            >
              <option value="fridge">Fridge</option>
              <option value="counter">Counter</option>
              <option value="pantry">Pantry</option>
              <option value="freezer">Freezer</option>
            </select>
          </div>

          {isSearchingShelf ? (
            <div className="shelf-loading">
              <Loader2 className="icon-sm icon-spin" />
              Searching shelf life guide...
            </div>
          ) : (
            <div className="shelf-list">
              {shelfResults.map((entry) => {
                const days = getDaysForEntry(entry, storagePref);
                return (
                  <div key={entry.id} className="shelf-item">
                    <div className="shelf-item-info">
                      <div className="shelf-item-header">
                        <span className="shelf-item-name">{entry.name}</span>
                        <span className="shelf-item-cat">{entry.category}</span>
                      </div>
                      <div className="shelf-item-days">
                        {entry.counter_days && (
                          <span>Counter: ~{entry.counter_days}d</span>
                        )}
                        {entry.fridge_days && (
                          <span>Fridge: ~{entry.fridge_days}d</span>
                        )}
                        {entry.pantry_days && (
                          <span>Pantry: ~{entry.pantry_days}d</span>
                        )}
                        {entry.freezer_days && (
                          <span>Freezer: ~{entry.freezer_days}d</span>
                        )}
                        {entry.does_not_expire_option && (
                          <span className="shelf-item-nonexp">
                            Can be non-expiring
                          </span>
                        )}
                      </div>
                    </div>

                    <button
                      type="button"
                      onClick={() =>
                        onSelectShelfLifeEntry(
                          entry,
                          days !== null ? storagePref : entry.recommended_storage,
                          days,
                          searchQuery.trim() || undefined,
                          capturedImage
                        )
                      }
                      className="form-btn form-btn--primary form-btn--sm scanner-btn-shrink-none"
                    >
                      {days !== null
                        ? `Use (~${days}d)`
                        : entry.does_not_expire_option
                        ? 'Use (No Expiry)'
                        : 'Select'}
                    </button>
                  </div>
                );
              })}

              {searchQuery.trim() && (
                <button
                  type="button"
                  onClick={() =>
                    onConfirmCandidate(
                      {
                        name: searchQuery.trim(),
                        category: 'Other',
                        confidence: 1,
                        recommended_storage: storagePref,
                        typical_shelf_life_days: 7,
                        suggested_expiry_date: null,
                        tips: null,
                      },
                      capturedImage
                    )
                  }
                  className="shelf-custom-btn"
                >
                  Continue with custom item <strong>"{searchQuery.trim()}"</strong> and enter expiry date manually →
                </button>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
};
