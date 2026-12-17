import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import QRCode from 'qrcode';
import { Check, Copy, Download, ExternalLink, QrCode } from 'lucide-react';
import { Modal } from '../ui/Modal';

interface EventQrModalProps {
  open: boolean;
  onClose: () => void;
  eventId: string;
  eventName: string;
}

export function EventQrModal({ open, onClose, eventId, eventName }: EventQrModalProps) {
  const [qrDataUrl, setQrDataUrl] = useState<string>('');
  const [copied, setCopied] = useState(false);

  const attendPath = `/attend/${eventId}`;
  const attendUrl =
    typeof window !== 'undefined' ? `${window.location.origin}${attendPath}` : attendPath;

  useEffect(() => {
    if (!open) return;
    let cancelled = false;
    void QRCode.toDataURL(attendUrl, {
      width: 240,
      margin: 2,
      color: {
        dark: '#5e1d2f',
        light: '#ffffff',
      },
    }).then((url) => {
      if (!cancelled) setQrDataUrl(url);
    });
    return () => {
      cancelled = true;
    };
  }, [open, attendUrl]);

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(attendUrl);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      // ignore clipboard errors
    }
  };

  return (
    <Modal
      open={open}
      onClose={onClose}
      title="Guest QR Check-In"
      description={`Guests scan this QR code to open ${eventName}'s live timetable, hall directory, and seat finder — no login required.`}
    >
      <div className="flex flex-col items-center rounded-2xl border border-stone-200 bg-ivory p-5 text-center">
        {qrDataUrl ? (
          <img
            src={qrDataUrl}
            alt={`QR code for ${eventName}`}
            className="h-52 w-52 rounded-xl border border-stone-200 bg-white p-2 shadow-xs"
          />
        ) : (
          <div className="flex h-52 w-52 items-center justify-center rounded-xl border border-stone-200 bg-white text-stone-400">
            <QrCode className="h-10 w-10" aria-hidden="true" />
          </div>
        )}

        <p className="mt-3 max-w-full truncate rounded-lg bg-white px-3 py-1.5 font-mono text-xs text-stone-600 ring-1 ring-stone-200">
          {attendUrl}
        </p>

        <div className="mt-4 flex flex-wrap justify-center gap-2">
          <button
            type="button"
            onClick={() => void handleCopy()}
            className="inline-flex items-center gap-1.5 rounded-xl border border-stone-300 bg-white px-3.5 py-2 text-xs font-semibold text-stone-700 hover:bg-stone-50"
          >
            {copied ? (
              <Check className="h-3.5 w-3.5 text-emerald-600" aria-hidden="true" />
            ) : (
              <Copy className="h-3.5 w-3.5" aria-hidden="true" />
            )}
            <span>{copied ? 'Copied link' : 'Copy link'}</span>
          </button>

          {qrDataUrl && (
            <a
              href={qrDataUrl}
              download={`shaadi-qr-${eventId}.png`}
              className="inline-flex items-center gap-1.5 rounded-xl border border-stone-300 bg-white px-3.5 py-2 text-xs font-semibold text-stone-700 hover:bg-stone-50"
            >
              <Download className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Download PNG</span>
            </a>
          )}

          <Link
            to={attendPath}
            onClick={onClose}
            className="inline-flex items-center gap-1.5 rounded-xl bg-burgundy-700 px-4 py-2 text-xs font-semibold text-white hover:bg-burgundy-800"
          >
            <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Open Guest Dashboard</span>
          </Link>
        </div>
      </div>
    </Modal>
  );
}
