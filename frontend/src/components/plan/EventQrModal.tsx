import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import QRCode from 'qrcode';
import {
  Check,
  CheckCircle2,
  Copy,
  Download,
  ExternalLink,
  MessageCircle,
  QrCode,
  Send,
} from 'lucide-react';
import type { Family } from '../../api/client';
import { Modal } from '../ui/Modal';

interface EventQrModalProps {
  open: boolean;
  onClose: () => void;
  eventId: string;
  eventName: string;
  families?: Family[];
}

export function EventQrModal({
  open,
  onClose,
  eventId,
  eventName,
  families = [],
}: EventQrModalProps) {
  const [qrDataUrl, setQrDataUrl] = useState<string>('');
  const [copiedLink, setCopiedLink] = useState(false);
  const [copiedCode, setCopiedCode] = useState(false);
  const [sentFamilyIds, setSentFamilyIds] = useState<Set<string>>(new Set());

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

  const handleCopyLink = async () => {
    try {
      await navigator.clipboard.writeText(attendUrl);
      setCopiedLink(true);
      window.setTimeout(() => setCopiedLink(false), 2000);
    } catch {
      // ignore clipboard errors
    }
  };

  const handleCopyCode = async () => {
    try {
      await navigator.clipboard.writeText(eventId);
      setCopiedCode(true);
      window.setTimeout(() => setCopiedCode(false), 2000);
    } catch {
      // ignore clipboard errors
    }
  };

  const buildWhatsAppHref = (familyName?: string) => {
    const greeting = familyName ? `Namaste ${familyName} family!` : 'Namaste!';
    const text = `${greeting} You are warmly invited to ${eventName}. Scan the QR or open ${attendUrl} (Event code: ${eventId}) to RSVP, add your family members & accessibility needs, and view your seating arrangement.`;
    return `https://wa.me/?text=${encodeURIComponent(text)}`;
  };

  const handleSendAllInvites = () => {
    setSentFamilyIds(new Set(families.map((f) => f.id)));
  };

  return (
    <Modal
      open={open}
      onClose={onClose}
      title="Guest QR Check-In"
      description={`Share this QR code or event code via WhatsApp so guests can RSVP, add their family & wheelchair needs, and see their seating arrangement.`}
      maxWidthClassName="max-w-lg"
    >
      <div className="space-y-4">
        <div className="flex flex-col items-center rounded-2xl border border-stone-200 bg-ivory p-5 text-center">
          {qrDataUrl ? (
            <img
              src={qrDataUrl}
              alt={`QR code for ${eventName}`}
              className="h-44 w-44 rounded-xl border border-stone-200 bg-white p-2 shadow-xs"
            />
          ) : (
            <div className="flex h-44 w-44 items-center justify-center rounded-xl border border-stone-200 bg-white text-stone-400">
              <QrCode className="h-10 w-10" aria-hidden="true" />
            </div>
          )}

          <div className="mt-3 flex flex-wrap items-center justify-center gap-2">
            <span className="text-xs font-medium text-stone-600">Event code:</span>
            <code className="rounded-lg bg-white px-2.5 py-1 font-mono text-xs font-bold text-burgundy-800 ring-1 ring-burgundy-200">
              {eventId}
            </code>
            <button
              type="button"
              onClick={() => void handleCopyCode()}
              className="inline-flex items-center gap-1 rounded-lg border border-stone-300 bg-white px-2.5 py-1 text-xs font-medium text-stone-700 hover:bg-stone-50"
            >
              {copiedCode ? (
                <Check className="h-3 w-3 text-emerald-600" aria-hidden="true" />
              ) : (
                <Copy className="h-3 w-3" aria-hidden="true" />
              )}
              <span>{copiedCode ? 'Copied' : 'Copy code'}</span>
            </button>
          </div>

          <p className="mt-2 max-w-full truncate rounded-lg bg-white px-3 py-1.5 font-mono text-xs text-stone-600 ring-1 ring-stone-200">
            {attendUrl}
          </p>

          <div className="mt-4 flex flex-wrap justify-center gap-2">
            <button
              type="button"
              onClick={() => void handleCopyLink()}
              className="inline-flex items-center gap-1.5 rounded-xl border border-stone-300 bg-white px-3 py-2 text-xs font-semibold text-stone-700 hover:bg-stone-50"
            >
              {copiedLink ? (
                <Check className="h-3.5 w-3.5 text-emerald-600" aria-hidden="true" />
              ) : (
                <Copy className="h-3.5 w-3.5" aria-hidden="true" />
              )}
              <span>{copiedLink ? 'Copied link' : 'Copy link'}</span>
            </button>

            {qrDataUrl && (
              <a
                href={qrDataUrl}
                download={`shaadi-qr-${eventId}.png`}
                className="inline-flex items-center gap-1.5 rounded-xl border border-stone-300 bg-white px-3 py-2 text-xs font-semibold text-stone-700 hover:bg-stone-50"
              >
                <Download className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Download PNG</span>
              </a>
            )}

            <a
              href={buildWhatsAppHref()}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1.5 rounded-xl border border-emerald-300 bg-emerald-50 px-3 py-2 text-xs font-semibold text-emerald-800 hover:bg-emerald-100"
            >
              <MessageCircle className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Share on WhatsApp</span>
            </a>

            <Link
              to={attendPath}
              onClick={onClose}
              className="inline-flex items-center gap-1.5 rounded-xl bg-burgundy-700 px-3.5 py-2 text-xs font-semibold text-white hover:bg-burgundy-800"
            >
              <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Open Guest Dashboard</span>
            </Link>
          </div>
        </div>

        {/* Automated WhatsApp Invite Dispatch for Guest List */}
        {families.length > 0 && (
          <div className="rounded-2xl border border-stone-200 bg-white p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h3 className="text-xs font-bold uppercase tracking-wide text-stone-800">
                  Automated WhatsApp Invites ({sentFamilyIds.size}/{families.length} sent)
                </h3>
                <p className="text-[11px] text-stone-600">
                  Send QR invites to every family in your guest list so they can confirm members &amp;
                  wheelchair needs.
                </p>
              </div>
              <button
                type="button"
                onClick={handleSendAllInvites}
                className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-700 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-800"
              >
                <Send className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Send all invites</span>
              </button>
            </div>

            <ul className="mt-3 max-h-36 space-y-1.5 overflow-y-auto pr-1 text-xs">
              {families.map((fam) => {
                const isSent = sentFamilyIds.has(fam.id);
                return (
                  <li
                    key={fam.id}
                    className="flex items-center justify-between rounded-lg border border-stone-100 bg-ivory/60 px-3 py-1.5"
                  >
                    <span className="font-medium text-stone-800">
                      {fam.name} ({fam.members.length})
                    </span>
                    {isSent ? (
                      <span className="inline-flex items-center gap-1 font-semibold text-emerald-700">
                        <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                        Invite queued
                      </span>
                    ) : (
                      <a
                        href={buildWhatsAppHref(fam.name)}
                        target="_blank"
                        rel="noreferrer"
                        onClick={() =>
                          setSentFamilyIds((prev) => new Set(prev).add(fam.id))
                        }
                        className="font-semibold text-emerald-700 hover:underline"
                      >
                        Send via WhatsApp →
                      </a>
                    )}
                  </li>
                );
              })}
            </ul>
          </div>
        )}
      </div>
    </Modal>
  );
}
