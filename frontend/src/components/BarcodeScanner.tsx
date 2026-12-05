import React, { useEffect, useRef, useState } from 'react';
import { Html5Qrcode, Html5QrcodeSupportedFormats } from 'html5-qrcode';
import {
  Camera,
  CameraOff,
  Flashlight,
  FlashlightOff,
  ImageUp,
  Loader2,
  QrCode,
  Search,
} from 'lucide-react';

interface BarcodeScannerProps {
  onCodeDetected: (code: string) => void;
  isLookingUp: boolean;
}

const SUPPORTED_FORMATS = [
  Html5QrcodeSupportedFormats.EAN_13,
  Html5QrcodeSupportedFormats.EAN_8,
  Html5QrcodeSupportedFormats.UPC_A,
  Html5QrcodeSupportedFormats.UPC_E,
  Html5QrcodeSupportedFormats.CODE_128,
  Html5QrcodeSupportedFormats.CODE_39,
  Html5QrcodeSupportedFormats.CODABAR,
  Html5QrcodeSupportedFormats.ITF,
  Html5QrcodeSupportedFormats.QR_CODE,
  Html5QrcodeSupportedFormats.DATA_MATRIX,
  Html5QrcodeSupportedFormats.RSS_14,
];

const DEMO_CODES = [
  { label: 'Pokka Ice Lemon Tea (SG)', code: '8888196131110' },
  { label: 'Ruffles Chips (SG/UPC)', code: '0028400097581' },
  { label: 'Nutella (EAN-13)', code: '3017620422003' },
  { label: 'Organic Milk (UPC)', code: '0021130126026' },
  {
    label: 'Smart QR (JSON)',
    code: '{"name":"Artisan Sourdough","brand":" Tartine ","category":"Bakery & Bread","expiry":"2026-12-11"}',
  },
];

interface ExtendedTrackCapabilities extends MediaTrackCapabilities {
  focusMode?: string[];
  torch?: boolean;
}

interface ExtendedConstraintSet extends MediaTrackConstraintSet {
  focusMode?: string;
  torch?: boolean;
}

function loadImageFromFile(file: File): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const objectUrl = URL.createObjectURL(file);
    const img = new Image();
    img.onload = () => {
      URL.revokeObjectURL(objectUrl);
      resolve(img);
    };
    img.onerror = (err) => {
      URL.revokeObjectURL(objectUrl);
      reject(err);
    };
    img.src = objectUrl;
  });
}

function canvasToImageFile(canvas: HTMLCanvasElement, filename: string): Promise<File> {
  return new Promise((resolve, reject) => {
    canvas.toBlob(
      (blob) => {
        if (!blob) {
          reject(new Error('Failed to encode processed barcode image'));
          return;
        }
        resolve(new File([blob], filename, { type: 'image/png' }));
      },
      'image/png'
    );
  });
}

/**
 * Contrast-stretch (2nd–98th percentile luminance) + 3x3 sharpening pass
 * to rescue glossy, crinkled, or low-contrast barcode photos.
 */
function buildEnhancedBarcodeCanvas(img: HTMLImageElement): HTMLCanvasElement {
  const maxDim = 1600;
  const scale = Math.min(1.5, maxDim / Math.max(img.width, img.height, 1));
  const width = Math.max(1, Math.round(img.width * scale));
  const height = Math.max(1, Math.round(img.height * scale));

  const canvas = document.createElement('canvas');
  canvas.width = width;
  canvas.height = height;
  const ctx = canvas.getContext('2d');
  if (!ctx) return canvas;

  ctx.imageSmoothingEnabled = true;
  ctx.imageSmoothingQuality = 'high';
  ctx.drawImage(img, 0, 0, width, height);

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
  return canvas;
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

export const BarcodeScanner: React.FC<BarcodeScannerProps> = ({
  onCodeDetected,
  isLookingUp,
}) => {
  const scannerRef = useRef<Html5Qrcode | null>(null);
  const hasScannedRef = useRef(false);
  const [cameraActive, setCameraActive] = useState(false);
  const [cameraError, setCameraError] = useState<string | null>(null);
  const [manualCode, setManualCode] = useState('');
  const [startingCamera, setStartingCamera] = useState(false);
  const [scanningPhoto, setScanningPhoto] = useState(false);
  const [torchSupported, setTorchSupported] = useState(false);
  const [torchOn, setTorchOn] = useState(false);

  const stopScanner = async () => {
    const instance = scannerRef.current;
    if (!instance) return;
    try {
      if (instance.isScanning) {
        await instance.stop();
      }
      instance.clear();
    } catch {
      // ignore cleanup race
    }
    scannerRef.current = null;
    setCameraActive(false);
    setTorchSupported(false);
    setTorchOn(false);
  };

  const configureTrackFeatures = async (html5QrCode: Html5Qrcode) => {
    try {
      const capabilities =
        html5QrCode.getRunningTrackCapabilities() as ExtendedTrackCapabilities;

      if (capabilities?.torch) {
        setTorchSupported(true);
      }

      if (
        Array.isArray(capabilities?.focusMode) &&
        capabilities.focusMode.includes('continuous')
      ) {
        const focusConstraint: ExtendedConstraintSet = {
          focusMode: 'continuous',
        };
        await html5QrCode.applyVideoConstraints({
          advanced: [focusConstraint],
        } as MediaTrackConstraints);
      }
    } catch {
      // Some browsers/webcams do not expose track capabilities or continuous focus
    }
  };

  const handleToggleTorch = async () => {
    const instance = scannerRef.current;
    if (!instance || !torchSupported) return;
    const nextState = !torchOn;
    try {
      const torchConstraint: ExtendedConstraintSet = { torch: nextState };
      await instance.applyVideoConstraints({
        advanced: [torchConstraint],
      } as MediaTrackConstraints);
      setTorchOn(nextState);
    } catch {
      setTorchSupported(false);
      setTorchOn(false);
    }
  };

  const startScanner = async () => {
    setCameraError(null);
    setStartingCamera(true);
    setTorchSupported(false);
    setTorchOn(false);
    hasScannedRef.current = false;

    try {
      await stopScanner();
      const html5QrCode = new Html5Qrcode('barcode-reader', {
        formatsToSupport: SUPPORTED_FORMATS,
        verbose: false,
        experimentalFeatures: {
          useBarCodeDetectorIfSupported: true,
        },
      });
      scannerRef.current = html5QrCode;

      await html5QrCode.start(
        { facingMode: 'environment' },
        {
          fps: 15,
          qrbox: (w: number, h: number) => ({
            width: Math.min(Math.round(w * 0.85), 380),
            height: Math.min(Math.round(h * 0.55), 210),
          }),
          disableFlip: false,
          videoConstraints: {
            facingMode: 'environment',
            width: { ideal: 1280 },
            height: { ideal: 720 },
          },
        },
        (decodedText) => {
          if (hasScannedRef.current) return;
          hasScannedRef.current = true;
          stopScanner().finally(() => {
            onCodeDetected(decodedText);
          });
        },
        () => {
          // frame without barcode — ignore
        }
      );
      setCameraActive(true);
      await configureTrackFeatures(html5QrCode);
    } catch (err) {
      setCameraError(
        err instanceof Error
          ? `Camera unavailable: ${err.message}. You can upload a barcode image or type a code below.`
          : 'Unable to access camera. Please grant camera permission or upload an image.'
      );
    } finally {
      setStartingCamera(false);
    }
  };

  useEffect(() => {
    startScanner();
    return () => {
      stopScanner();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleFileUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setCameraError(null);
    setScanningPhoto(true);

    const tempScanner = new Html5Qrcode('barcode-file-reader', {
      formatsToSupport: SUPPORTED_FORMATS,
      verbose: false,
      experimentalFeatures: {
        useBarCodeDetectorIfSupported: true,
      },
    });

    try {
      await stopScanner();

      // Pass 1: Direct scan of the uploaded image
      let decoded: string | null = null;
      try {
        decoded = await tempScanner.scanFile(file, false);
      } catch {
        // Fall through to contrast-enhanced & rotated retries
      }

      // Pass 2 & 3: Contrast-stretched + sharpened canvas (0° and 90° rotated)
      if (!decoded) {
        const img = await loadImageFromFile(file);
        const enhancedCanvas = buildEnhancedBarcodeCanvas(img);

        try {
          const enhancedFile = await canvasToImageFile(
            enhancedCanvas,
            'barcode-enhanced.png'
          );
          decoded = await tempScanner.scanFile(enhancedFile, false);
        } catch {
          // Try 90° clockwise rotation for vertical/sideways barcodes (e.g. cans/bags)
        }

        if (!decoded) {
          const rotatedCanvas = rotateCanvas90Clockwise(enhancedCanvas);
          const rotatedFile = await canvasToImageFile(
            rotatedCanvas,
            'barcode-rotated-90.png'
          );
          decoded = await tempScanner.scanFile(rotatedFile, false);
        }
      }

      if (decoded) {
        onCodeDetected(decoded);
      } else {
        setCameraError(
          'No readable barcode or QR code was found in that image. Try clearer lighting or enter the code manually.'
        );
      }
    } catch {
      setCameraError(
        'No readable barcode or QR code was found in that image. Try clearer lighting or enter the code manually.'
      );
    } finally {
      try {
        tempScanner.clear();
      } catch {
        // ignore cleanup error
      }
      setScanningPhoto(false);
      e.target.value = '';
    }
  };

  const handleManualLookup = (e: React.FormEvent) => {
    e.preventDefault();
    if (!manualCode.trim()) return;
    stopScanner().finally(() => onCodeDetected(manualCode.trim()));
  };

  const showBusyOverlay = startingCamera || isLookingUp || scanningPhoto;

  return (
    <div className="scanner-stack">
      <div className="scanner-viewport">
        <div id="barcode-reader" className="scanner-reader-slot" />
        <div id="barcode-file-reader" className="scanner-hidden" />

        {!cameraActive && !showBusyOverlay && (
          <div className="scanner-overlay">
            <CameraOff className="icon-hero icon-muted" />
            <p className="scanner-overlay-text">
              {cameraError || 'Camera is paused.'}
            </p>
            <button
              type="button"
              onClick={startScanner}
              className="form-btn form-btn--primary"
            >
              <Camera className="icon-md" />
              Start Camera
            </button>
          </div>
        )}

        {showBusyOverlay && (
          <div className="scanner-overlay scanner-overlay--loading">
            <Loader2 className="icon-2xl icon-accent-bright icon-spin" />
            <span className="scanner-overlay-status">
              {isLookingUp
                ? 'Looking up product code...'
                : scanningPhoto
                ? 'Scanning photo for barcode...'
                : 'Starting camera...'}
            </span>
          </div>
        )}

        {cameraActive && !showBusyOverlay && (
          <div className="scanner-hud">
            <span className="scanner-hud-label">
              <QrCode className="icon-sm icon-accent-bright" />
              Point at any Barcode (EAN/UPC/Code128) or QR Code
            </span>
            <div className="scanner-hud-actions">
              {torchSupported && (
                <button
                  type="button"
                  onClick={handleToggleTorch}
                  className={`scanner-hud-btn ${
                    torchOn ? 'scanner-hud-btn--torch-on' : ''
                  }`}
                  title={torchOn ? 'Turn off flashlight' : 'Turn on flashlight'}
                >
                  {torchOn ? (
                    <Flashlight className="icon-sm" />
                  ) : (
                    <FlashlightOff className="icon-sm" />
                  )}
                  <span>{torchOn ? 'Light On' : 'Light'}</span>
                </button>
              )}
              <button
                type="button"
                onClick={stopScanner}
                className="scanner-hud-btn scanner-hud-btn--underline"
              >
                Pause
              </button>
            </div>
          </div>
        )}
      </div>

      {/* Upload barcode image or type code */}
      <div className="scanner-actions--bar">
        <label className="form-btn form-btn--secondary scanner-btn-shrink-none">
          <ImageUp className="icon-md icon-accent" />
          Scan from Photo
          <input
            type="file"
            accept="image/*"
            onChange={handleFileUpload}
            className="scanner-hidden"
          />
        </label>

        <form onSubmit={handleManualLookup} className="scanner-manual-form">
          <input
            type="text"
            value={manualCode}
            onChange={(e) => setManualCode(e.target.value)}
            placeholder="Or type barcode / QR payload..."
            className="form-input"
          />
          <button
            type="submit"
            disabled={!manualCode.trim() || isLookingUp}
            className="form-btn form-btn--dark scanner-btn-shrink-none"
          >
            <Search className="icon-md" />
            Lookup
          </button>
        </form>
      </div>

      {/* Quick demo codes for instant testing */}
      <div className="scanner-demo-section">
        <p className="scanner-demo-label">Quick test codes:</p>
        <div className="preset-chips">
          {DEMO_CODES.map((demo) => (
            <button
              key={demo.label}
              type="button"
              onClick={() => {
                stopScanner().finally(() => onCodeDetected(demo.code));
              }}
              className="preset-chip"
            >
              {demo.label}
            </button>
          ))}
        </div>
      </div>
    </div>
  );
};
