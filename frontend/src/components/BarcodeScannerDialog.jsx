import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { Capacitor } from "@capacitor/core";
import {
  BarcodeFormat,
  BarcodeScanner,
} from "@capacitor-mlkit/barcode-scanning";
import { X } from "lucide-react";

const SCAN_FORMATS = [
  BarcodeFormat.QrCode,
  BarcodeFormat.Ean13,
  BarcodeFormat.Ean8,
  BarcodeFormat.UpcA,
  BarcodeFormat.UpcE,
  BarcodeFormat.Code128,
];

export default function BarcodeScannerDialog({ onClose, onDetected }) {
  const [error, setError] = useState("");
  const [manualCode, setManualCode] = useState("");
  const videoRef = useRef(null);
  const onDetectedRef = useRef(onDetected);
  const stopRef = useRef(null);
  const nativeScanner = Capacitor.isNativePlatform();

  useEffect(() => {
    onDetectedRef.current = onDetected;
  }, [onDetected]);

  useEffect(() => {
    let cancelled = false;
    let finished = false;
    let listener = null;
    let scannerStarted = false;

    const stopScanner = async () => {
      document.body.classList.remove("barcode-scanner-active");
      if (listener) {
        await listener.remove();
        listener = null;
      }
      if (scannerStarted) {
        await BarcodeScanner.stopScan();
        scannerStarted = false;
      }
    };
    stopRef.current = stopScanner;

    const startScanner = async () => {
      if (!nativeScanner) {
        await import("barcode-detector/polyfill");
      }

      const { supported } = await BarcodeScanner.isSupported();
      if (!supported) {
        throw new Error("This device does not support camera barcode scanning.");
      }

      const currentPermissions = await BarcodeScanner.checkPermissions();
      const permissions = currentPermissions.camera === "granted"
        ? currentPermissions
        : await BarcodeScanner.requestPermissions();
      if (!["granted", "limited"].includes(permissions.camera)) {
        throw new Error("Camera permission is required to scan a barcode.");
      }
      if (cancelled) return;

      if (nativeScanner) {
        document.body.classList.add("barcode-scanner-active");
      }

      listener = await BarcodeScanner.addListener(
        "barcodesScanned",
        ({ barcodes }) => {
          if (finished) return;
          const barcode = barcodes.find((item) => item.rawValue?.trim());
          if (!barcode) return;

          finished = true;
          stopScanner()
            .then(() => onDetectedRef.current(
              barcode.rawValue.trim(),
              barcode.format
            ))
            .catch((scanError) => {
              setError(scanError.message || "Unable to stop the scanner.");
            });
        }
      );

      scannerStarted = true;
      await BarcodeScanner.startScan({
        formats: SCAN_FORMATS,
        ...(nativeScanner ? {} : { videoElement: videoRef.current }),
      });
      if (cancelled) await stopScanner();
    };

    startScanner().catch((scanError) => {
      document.body.classList.remove("barcode-scanner-active");
      stopScanner().catch((cleanupError) => {
        console.error("Barcode scanner cleanup failed.", cleanupError);
      });
      setError(scanError.message || "Unable to start the barcode scanner.");
    });

    return () => {
      cancelled = true;
      stopScanner().catch((scanError) => {
        console.error("Barcode scanner cleanup failed.", scanError);
      });
      stopRef.current = null;
    };
  }, [nativeScanner]);

  const submitManualCode = async (event) => {
    event.preventDefault();
    const code = manualCode.trim();
    if (!code) return;

    try {
      await stopRef.current?.();
      onDetectedRef.current(code, null);
    } catch (scanError) {
      setError(scanError.message || "Unable to stop the barcode scanner.");
    }
  };

  return createPortal(
    <div
      className={`barcode-scanner-overlay flex min-h-dvh flex-col text-white ${
        nativeScanner ? "bg-transparent" : "bg-slate-950"
      }`}
    >
      {!nativeScanner && (
        <video
          ref={videoRef}
          autoPlay
          muted
          playsInline
          className="absolute inset-0 h-full w-full object-cover"
        />
      )}
      <div className="relative z-10 flex items-center justify-between p-4">
        <div>
          <h2 className="text-lg font-semibold">Scan product barcode</h2>
          <p className="text-sm text-slate-300">
            Point your camera at a barcode or QR code.
          </p>
        </div>
        <button
          type="button"
          onClick={onClose}
          aria-label="Close barcode scanner"
          className="rounded-full bg-white/15 p-2"
        >
          <X size={20} />
        </button>
      </div>
      <div className="relative z-10 mx-auto mt-16 h-48 w-72 max-w-[80vw] rounded-xl border-2 border-white/80">
        <div className="absolute inset-x-4 top-1/2 border-t-2 border-red-400" />
      </div>
      <div className="relative z-10 mt-auto space-y-3 bg-slate-950/90 p-4">
        {error && (
          <p role="alert" className="rounded-lg bg-red-900/80 p-3 text-sm">
            {error}
          </p>
        )}
        <form onSubmit={submitManualCode} className="flex gap-2">
          <input
            value={manualCode}
            onChange={(event) => setManualCode(event.target.value)}
            aria-label="Enter barcode manually"
            placeholder="Or enter barcode manually"
            className="min-w-0 flex-1 rounded-lg border border-slate-600 bg-slate-900 px-3 py-2.5 text-sm text-white"
          />
          <button
            type="submit"
            disabled={!manualCode.trim()}
            className="rounded-lg bg-blue-600 px-4 py-2.5 text-sm font-medium disabled:opacity-50"
          >
            Use code
          </button>
        </form>
      </div>
    </div>,
    document.body
  );
}
