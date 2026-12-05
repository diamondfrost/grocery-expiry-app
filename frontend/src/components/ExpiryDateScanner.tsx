import React, { useEffect, useRef, useState } from 'react';
import {
  CalendarCheck2,
  Camera,
  CheckCircle2,
  ImageUp,
  Infinity as InfinityIcon,
  Loader2,
  Maximize2,
  RefreshCw,
  RotateCw,
  ScanLine,
} from 'lucide-react';
import type Tesseract from 'tesseract.js';
import { api } from '../api';
import type { ExpiryScanResponse } from '../types';

interface ExpiryDateScannerProps {
  productSummary?: {
    name?: string | null;
    brand?: string | null;
    code?: string | null;
  };
  compact?: boolean;
  onExpiryScanned: (expiryDate: string, rawText?: string | null) => void;
  onDoesNotExpire?: () => void;
  onSkipToManual?: () => void;
}

const DEMO_LABELS = [
  { label: 'EXP 20 DEC 2026', text: 'BEST BEFORE / EXP 20 DEC 2026' },
  { label: 'BB 15/02/2027', text: 'MFG 15/08/2026 BB 15/02/2027' },
  { label: 'USE BY 2026-12-09', text: 'USE BY 2026-12-09 KEEP REFRIGERATED' },
];

const CLEAR_DATE_HINT_RE =
  /(?:20[2-4]\d[-./\s](?:0?[1-9]|1[0-2])[-./\s](?:0?[1-9]|[12]\d|3[01])|(?:0?[1-9]|[12]\d|3[01])[-./\s]*(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec|0ec|oec|n0v|0ct|fe8|5ep)[a-z]*[-.,/\s]*(?:20\d{2}|\d{2})|(?:0?[1-9]|[12]\d|3[01])[-./](?:0?[1-9]|[12]\d|3[01])[-./](?:20\d{2}|\d{2})|\b20[2-4]\d(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\b)/i;

function upscaleForOcr(source: HTMLCanvasElement): HTMLCanvasElement {
  const sw = source.width;
  const sh = source.height;
  const maxDim = Math.max(sw, sh);
  const minDim = Math.min(sw, sh);

  let scale = 1;
  if (maxDim < 700 || minDim < 280) {
    scale = Math.min(3, 1500 / Math.max(maxDim, 1));
  } else if (maxDim < 1100) {
    scale = Math.min(2, 1600 / Math.max(maxDim, 1));
  } else if (maxDim > 1800) {
    scale = 1800 / maxDim;
  }

  const tw = Math.max(1, Math.round(sw * scale));
  const th = Math.max(1, Math.round(sh * scale));

  const out = document.createElement('canvas');
  out.width = tw;
  out.height = th;
  const ctx = out.getContext('2d');
  if (!ctx) return source;
  ctx.imageSmoothingEnabled = true;
  ctx.imageSmoothingQuality = 'high';
  ctx.drawImage(source, 0, 0, tw, th);
  return out;
}

function buildAutoLeveledGrayscale(source: HTMLCanvasElement): {
  canvas: HTMLCanvasElement;
  gray: Uint8ClampedArray;
  width: number;
  height: number;
} {
  const width = source.width;
  const height = source.height;
  const out = document.createElement('canvas');
  out.width = width;
  out.height = height;
  const ctx = out.getContext('2d');
  if (!ctx) {
    return { canvas: source, gray: new Uint8ClampedArray(width * height), width, height };
  }

  ctx.drawImage(source, 0, 0);
  const imgData = ctx.getImageData(0, 0, width, height);
  const data = imgData.data;
  const pixelCount = width * height;
  const rawGray = new Uint8ClampedArray(pixelCount);
  const hist = new Uint32Array(256);

  for (let i = 0, p = 0; i < data.length; i += 4, p++) {
    const lum = Math.round(0.299 * data[i] + 0.587 * data[i + 1] + 0.114 * data[i + 2]);
    rawGray[p] = lum;
    hist[lum]++;
  }

  // Auto-level using 2nd and 98th percentile luminance to rescue dim/low-contrast labels
  const lowTarget = Math.floor(pixelCount * 0.02);
  const highTarget = Math.floor(pixelCount * 0.98);
  let acc = 0;
  let minVal = 0;
  let maxVal = 255;

  for (let i = 0; i < 256; i++) {
    acc += hist[i];
    if (acc >= lowTarget) {
      minVal = i;
      break;
    }
  }
  acc = 0;
  for (let i = 0; i < 256; i++) {
    acc += hist[i];
    if (acc >= highTarget) {
      maxVal = i;
      break;
    }
  }

  const range = Math.max(1, maxVal - minVal);
  const leveled = new Uint8ClampedArray(pixelCount);
  for (let p = 0; p < pixelCount; p++) {
    const stretched = ((rawGray[p] - minVal) * 255) / range;
    leveled[p] = stretched < 0 ? 0 : stretched > 255 ? 255 : Math.round(stretched);
  }

  // 3x3 sharpening pass to crisp up blurry / dot-matrix characters
  const sharpened = new Uint8ClampedArray(pixelCount);
  for (let y = 0; y < height; y++) {
    for (let x = 0; x < width; x++) {
      const idx = y * width + x;
      if (x === 0 || y === 0 || x === width - 1 || y === height - 1) {
        sharpened[idx] = leveled[idx];
        continue;
      }
      const val =
        5 * leveled[idx] -
        leveled[idx - 1] -
        leveled[idx + 1] -
        leveled[idx - width] -
        leveled[idx + width];
      sharpened[idx] = val < 0 ? 0 : val > 255 ? 255 : val;
    }
  }

  for (let i = 0, p = 0; i < data.length; i += 4, p++) {
    const v = sharpened[p];
    data[i] = v;
    data[i + 1] = v;
    data[i + 2] = v;
    data[i + 3] = 255;
  }
  ctx.putImageData(imgData, 0, 0);

  return { canvas: out, gray: sharpened, width, height };
}

function computeOtsuThreshold(gray: Uint8ClampedArray): number {
  const hist = new Uint32Array(256);
  const total = gray.length;
  for (let i = 0; i < total; i++) {
    hist[gray[i]]++;
  }

  let sum = 0;
  for (let i = 0; i < 256; i++) {
    sum += i * hist[i];
  }

  let sumB = 0;
  let wB = 0;
  let maxVariance = -1;
  let threshold = 128;

  for (let t = 0; t < 256; t++) {
    wB += hist[t];
    if (wB === 0) continue;
    const wF = total - wB;
    if (wF === 0) break;

    sumB += t * hist[t];
    const mB = sumB / wB;
    const mF = (sum - sumB) / wF;
    const diff = mB - mF;
    const betweenVar = wB * wF * diff * diff;
    if (betweenVar > maxVariance) {
      maxVariance = betweenVar;
      threshold = t;
    }
  }

  return threshold;
}

function buildBinarizedCanvas(
  gray: Uint8ClampedArray,
  width: number,
  height: number,
  invert: boolean
): HTMLCanvasElement {
  const out = document.createElement('canvas');
  out.width = width;
  out.height = height;
  const ctx = out.getContext('2d');
  if (!ctx) return out;

  const sourceGray = invert
    ? Uint8ClampedArray.from(gray, (v) => 255 - v)
    : gray;
  const threshold = computeOtsuThreshold(sourceGray);

  const imgData = ctx.createImageData(width, height);
  const data = imgData.data;
  for (let i = 0, p = 0; i < data.length; i += 4, p++) {
    const v = sourceGray[p] > threshold ? 255 : 0;
    data[i] = v;
    data[i + 1] = v;
    data[i + 2] = v;
    data[i + 3] = 255;
  }
  ctx.putImageData(imgData, 0, 0);
  return out;
}

function rotateCanvas90Clockwise(source: HTMLCanvasElement): HTMLCanvasElement {
  const out = document.createElement('canvas');
  out.width = source.height;
  out.height = source.width;
  const ctx = out.getContext('2d');
  if (!ctx) return source;
  ctx.translate(out.width / 2, out.height / 2);
  ctx.rotate(Math.PI / 2);
  ctx.drawImage(source, -source.width / 2, -source.height / 2);
  return out;
}

export const ExpiryDateScanner: React.FC<ExpiryDateScannerProps> = ({
  productSummary,
  compact = false,
  onExpiryScanned,
  onDoesNotExpire,
  onSkipToManual,
}) => {
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const lastCanvasRef = useRef<HTMLCanvasElement | null>(null);
  const workerRef = useRef<Tesseract.Worker | null>(null);

  const [cameraReady, setCameraReady] = useState(false);
  const [cameraError, setCameraError] = useState<string | null>(null);
  const [capturedImage, setCapturedImage] = useState<string | null>(null);
  const [fullFrame, setFullFrame] = useState(false);
  const [isScanning, setIsScanning] = useState(false);
  const [scanStage, setScanStage] = useState<string>('Reading printed expiry date from package...');
  const [scanResult, setScanResult] = useState<ExpiryScanResponse | null>(null);

  const stopCamera = () => {
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((t) => t.stop());
      streamRef.current = null;
    }
    setCameraReady(false);
  };

  const getOcrWorker = async (): Promise<Tesseract.Worker> => {
    if (workerRef.current) return workerRef.current;
    const TesseractMod = await import('tesseract.js');
    const worker = await TesseractMod.createWorker('eng');
    await worker.setParameters({
      tessedit_pageseg_mode: TesseractMod.PSM.SPARSE_TEXT,
      preserve_interword_spaces: '1',
      user_defined_dpi: '300',
    });
    workerRef.current = worker;
    return worker;
  };

  const startCamera = async () => {
    setCameraError(null);
    setCapturedImage(null);
    lastCanvasRef.current = null;
    setScanResult(null);
    try {
      stopCamera();
      const stream = await navigator.mediaDevices.getUserMedia({
        video: {
          facingMode: 'environment',
          width: { ideal: 1280 },
          height: { ideal: 720 },
        },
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
          ? `Camera unavailable (${err.message}). Upload a photo of the expiry date label or enter manually.`
          : 'Could not access camera. Upload a photo of the expiry label or enter manually.'
      );
    }
  };

  useEffect(() => {
    startCamera();
    return () => {
      stopCamera();
      if (workerRef.current) {
        void workerRef.current.terminate();
        workerRef.current = null;
      }
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const runOcrOnCanvas = async (canvas: HTMLCanvasElement) => {
    setIsScanning(true);
    setScanResult(null);
    setScanStage('Enhancing label & running OCR (Pass 1/3)...');

    lastCanvasRef.current = canvas;
    const dataUrl = canvas.toDataURL('image/jpeg', 0.92);
    setCapturedImage(dataUrl);
    stopCamera();

    const extractedTexts: string[] = [];
    const appendText = (txt?: string | null) => {
      const trimmed = (txt ?? '').trim();
      if (trimmed && !extractedTexts.includes(trimmed)) {
        extractedTexts.push(trimmed);
      }
    };

    try {
      const upscaled = upscaleForOcr(canvas);
      const { canvas: grayCanvas, gray, width, height } = buildAutoLeveledGrayscale(upscaled);
      const worker = await getOcrWorker();
      const TesseractMod = await import('tesseract.js');

      // Pass (a): Auto-leveled + sharpened grayscale (block mode for clean multi-line labels)
      await worker.setParameters({
        tessedit_pageseg_mode: TesseractMod.PSM.SINGLE_BLOCK,
        preserve_interword_spaces: '1',
      });
      const pass1 = await worker.recognize(grayCanvas);
      const text1 = pass1.data?.text ?? '';
      appendText(text1);

      let foundClearDate = CLEAR_DATE_HINT_RE.test(text1);

      // Pass (b): Otsu binarized threshold (sparse mode for dot-matrix / uneven packaging)
      if (!foundClearDate) {
        setScanStage('Boosting contrast for stamped text (Pass 2/3)...');
        const binaryCanvas = buildBinarizedCanvas(gray, width, height, false);
        await worker.setParameters({
          tessedit_pageseg_mode: TesseractMod.PSM.SPARSE_TEXT,
          preserve_interword_spaces: '1',
        });
        const pass2 = await worker.recognize(binaryCanvas);
        const text2 = pass2.data?.text ?? '';
        appendText(text2);
        foundClearDate = CLEAR_DATE_HINT_RE.test(text2);
      }

      // Pass (c): Inverted threshold pass (for light ink printed on dark bottles/cans)
      if (!foundClearDate) {
        setScanStage('Checking inverted contrast for dark labels (Pass 3/3)...');
        const invertedCanvas = buildBinarizedCanvas(gray, width, height, true);
        await worker.setParameters({
          tessedit_pageseg_mode: TesseractMod.PSM.SPARSE_TEXT,
          preserve_interword_spaces: '1',
        });
        const pass3 = await worker.recognize(invertedCanvas);
        appendText(pass3.data?.text ?? '');
      }
    } catch {
      // Backend Gemini Vision OCR or manual fallback still available if WASM OCR fails
    }

    const combinedOcrText = extractedTexts.length > 0 ? extractedTexts.join('\n') : null;
    setScanStage('Parsing expiry date...');

    try {
      const res = await api.scanExpiryDate(dataUrl, combinedOcrText);
      setScanResult(res);
    } catch (err) {
      setScanResult({
        detected: false,
        engine: 'error',
        expiry_date: null,
        raw_date_text: combinedOcrText,
        confidence: 0,
        candidates: [],
        message:
          err instanceof Error
            ? err.message
            : 'Failed to scan expiry date. Try retaking or enter manually.',
      });
    } finally {
      setIsScanning(false);
    }
  };

  const handleCaptureExpiry = async () => {
    const video = videoRef.current;
    if (!video || !video.videoWidth) return;

    const vw = video.videoWidth;
    const vh = video.videoHeight;

    // Crop focus band around center unless user toggled Full Frame
    const cropW = fullFrame ? vw : Math.round(vw * 0.82);
    const cropH = fullFrame ? vh : Math.round(vh * 0.45);
    const sx = fullFrame ? 0 : Math.round((vw - cropW) / 2);
    const sy = fullFrame ? 0 : Math.round((vh - cropH) / 2);

    const canvas = document.createElement('canvas');
    canvas.width = cropW;
    canvas.height = cropH;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;
    ctx.drawImage(video, sx, sy, cropW, cropH, 0, 0, cropW, cropH);
    await runOcrOnCanvas(canvas);
  };

  const handleRotateAndRescan = async () => {
    if (!lastCanvasRef.current || isScanning) return;
    const rotated = rotateCanvas90Clockwise(lastCanvasRef.current);
    await runOcrOnCanvas(rotated);
  };

  const handleUploadLabelPhoto = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const img = new Image();
    const objectUrl = URL.createObjectURL(file);
    img.onload = async () => {
      const canvas = document.createElement('canvas');
      const scale = Math.min(1, 1400 / Math.max(img.width, img.height));
      canvas.width = Math.max(1, Math.round(img.width * scale));
      canvas.height = Math.max(1, Math.round(img.height * scale));
      const ctx = canvas.getContext('2d');
      if (ctx) {
        ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
        await runOcrOnCanvas(canvas);
      }
      URL.revokeObjectURL(objectUrl);
    };
    img.src = objectUrl;
    e.target.value = '';
  };

  const handleSimulatedLabel = async (sampleText: string) => {
    setIsScanning(true);
    setScanStage('Reading printed expiry date from package...');
    stopCamera();
    try {
      const res = await api.scanExpiryDate(null, sampleText);
      setScanResult(res);
    } finally {
      setIsScanning(false);
    }
  };

  return (
    <div className="scanner-stack">
      {/* Product context banner when coming from Step 1 Barcode Scan */}
      {productSummary && (productSummary.name || productSummary.code) && (
        <div className="scanner-context-banner">
          <div>
            <span className="scanner-context-title">
              {productSummary.name
                ? `${productSummary.brand ? `${productSummary.brand} • ` : ''}${productSummary.name}`
                : `New Barcode: ${productSummary.code}`}
            </span>
            <p className="scanner-context-hint">
              Step 2: Point camera at the printed <strong>EXP / Best Before / Use By</strong> date on the package.
            </p>
          </div>
          {productSummary.code && (
            <span className="scanner-code-pill">{productSummary.code}</span>
          )}
        </div>
      )}

      {/* Camera Viewfinder with Expiry Date Framing Box */}
      <div
        className={`scanner-viewport ${
          compact ? 'scanner-viewport--compact' : ''
        }`}
      >
        {capturedImage ? (
          <img
            src={capturedImage}
            alt="Captured expiry label"
            className="scanner-media--contain"
          />
        ) : (
          <video
            ref={videoRef}
            playsInline
            muted
            className="scanner-media"
          />
        )}

        {/* Framing reticle overlay while live */}
        {cameraReady && !capturedImage && !isScanning && (
          <div className="scanner-reticle-layer">
            {fullFrame ? (
              <div className="scanner-reticle scanner-reticle--full">
                <span className="scanner-reticle-label">
                  Full Frame mode — entire view will be scanned
                </span>
              </div>
            ) : (
              <div className="scanner-reticle">
                <span className="scanner-reticle-label">
                  Align printed EXP / Best Before date inside box
                </span>
              </div>
            )}
          </div>
        )}

        {!capturedImage && !cameraReady && !isScanning && (
          <div className="scanner-overlay">
            <Camera className="icon-hero icon-muted" />
            <p className="scanner-overlay-text">
              {cameraError || 'Camera is paused.'}
            </p>
            <button
              type="button"
              onClick={startCamera}
              className="form-btn form-btn--primary"
            >
              Start Expiry Camera
            </button>
          </div>
        )}

        {isScanning && (
          <div className="scanner-overlay scanner-overlay--loading">
            <Loader2 className="icon-2xl icon-accent-bright icon-spin" />
            <span className="scanner-overlay-status">{scanStage}</span>
          </div>
        )}
      </div>

      {/* Capture / Rotate / Full Frame / Upload / Skip Controls */}
      <div className="scanner-actions">
        {!capturedImage ? (
          <>
            <button
              type="button"
              disabled={!cameraReady || isScanning}
              onClick={handleCaptureExpiry}
              className="form-btn form-btn--primary form-btn--lg scanner-btn-grow"
            >
              <ScanLine className="icon-md" />
              Scan Expiry Date
            </button>
            <button
              type="button"
              disabled={!cameraReady || isScanning}
              onClick={() => setFullFrame((prev) => !prev)}
              className={`form-btn form-btn--lg ${
                fullFrame ? 'form-btn--accent-soft' : 'form-btn--secondary'
              }`}
              title="Toggle between cropped center band and full camera frame"
            >
              <Maximize2 className="icon-md" />
              {fullFrame ? 'Full Frame: On' : 'Full Frame'}
            </button>
          </>
        ) : (
          <>
            <button
              type="button"
              onClick={startCamera}
              disabled={isScanning}
              className="form-btn form-btn--secondary form-btn--lg"
            >
              <RefreshCw className="icon-md" />
              Rescan Label
            </button>
            <button
              type="button"
              onClick={handleRotateAndRescan}
              disabled={isScanning || !lastCanvasRef.current}
              className="form-btn form-btn--accent-soft form-btn--lg"
              title="Rotate sideways or upside-down label 90° and scan again"
            >
              <RotateCw className="icon-md" />
              Rotate 90°
            </button>
          </>
        )}

        <label className="form-btn form-btn--secondary form-btn--lg">
          <ImageUp className="icon-md icon-accent" />
          Upload Date Photo
          <input
            type="file"
            accept="image/*"
            onChange={handleUploadLabelPhoto}
            className="scanner-hidden"
          />
        </label>

        {onDoesNotExpire && (
          <button
            type="button"
            onClick={() => {
              stopCamera();
              onDoesNotExpire();
            }}
            className="form-btn form-btn--indigo form-btn--lg"
          >
            <InfinityIcon className="icon-md" />
            Does Not Expire
          </button>
        )}

        {onSkipToManual && (
          <button
            type="button"
            onClick={() => {
              stopCamera();
              onSkipToManual();
            }}
            className="form-btn form-btn--ghost form-btn--lg"
          >
            Enter Date Manually →
          </button>
        )}
      </div>

      {/* Scanned Expiry Date Confirmation Card */}
      {scanResult?.detected && scanResult.expiry_date && (
        <div className="scanner-result-card">
          <div className="scanner-result-header">
            <div>
              <span className="scanner-result-eyebrow">
                <CalendarCheck2 className="icon-sm" />
                Scanned Package Expiry Date
              </span>
              <h4 className="scanner-result-title">
                {scanResult.expiry_date}
              </h4>
              {scanResult.raw_date_text && (
                <p className="scanner-result-meta">
                  Matched text:{' '}
                  <code className="scanner-code-inline">
                    {scanResult.raw_date_text}
                  </code>
                </p>
              )}
            </div>
            <span className="scanner-engine-pill">
              {scanResult.engine === 'gemini-2.5-flash'
                ? 'Gemini OCR'
                : 'Local Tesseract OCR'}
            </span>
          </div>

          <div className="scanner-actions">
            <button
              type="button"
              onClick={() =>
                onExpiryScanned(scanResult.expiry_date!, scanResult.raw_date_text)
              }
              className="form-btn form-btn--primary"
            >
              <CheckCircle2 className="icon-md" />
              Use Scanned Expiry ({scanResult.expiry_date})
            </button>

            {scanResult.candidates
              .filter((c) => c !== scanResult.expiry_date)
              .map((altDate) => (
                <button
                  key={altDate}
                  type="button"
                  onClick={() => onExpiryScanned(altDate, scanResult.raw_date_text)}
                  className="form-btn form-btn--secondary form-btn--sm"
                >
                  Use {altDate} instead
                </button>
              ))}
          </div>
        </div>
      )}

      {scanResult && !scanResult.detected && (
        <div className="form-banner form-banner--warning">
          {scanResult.message}
        </div>
      )}

      {/* Quick demo label texts for testing without a physical package */}
      <div className="scanner-demo-section">
        <p className="scanner-demo-label">Quick test expiry labels:</p>
        <div className="preset-chips">
          {DEMO_LABELS.map((demo) => (
            <button
              key={demo.label}
              type="button"
              onClick={() => handleSimulatedLabel(demo.text)}
              className="preset-chip preset-chip--mono"
            >
              {demo.label}
            </button>
          ))}
        </div>
      </div>
    </div>
  );
};
