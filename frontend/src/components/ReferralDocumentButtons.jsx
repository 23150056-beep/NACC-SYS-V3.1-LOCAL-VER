import { useRef, useState } from 'react';
import { Button, Icon, iconBtn } from '../ui';
import { useLayout } from '../context/LayoutContext';
import { useToast } from '../context/ToastContext';
import { downloadReferralDocument, REFERRAL_FORMATS } from '../utils/referralDocument';

/* "Download as Word" / "Download as PDF" for a case referral with typed details that is
 * already saved (typed only, or a file with details typed too). Icons alone under 640px. A press while one is working does
 * nothing (aria-disabled, never disabled, so the keyboard keeps its place). */
export default function ReferralDocumentButtons({ row }) {
  const layout = useLayout();
  const toast = useToast();
  const [busy, setBusy] = useState('');
  const working = useRef(false);
  const phone = layout.width < 640;
  if (!row || !row.referrer_name || !row.id) return null;

  const go = async (format) => {
    if (working.current) return;
    working.current = true; setBusy(format);
    try { await downloadReferralDocument(row, format); }
    catch (e) { toast.error(e.message); }
    finally { working.current = false; setBusy(''); }
  };

  return (
    <>
      {Object.entries(REFERRAL_FORMATS).map(([format, word]) => {
        const label = `Download as ${word}`;
        return phone ? (
          <button key={format} type="button" title={label} aria-label={label} aria-disabled={!!busy || undefined}
            onClick={() => go(format)} style={iconBtn('var(--text-body)', 44)} className="racco-no-print racco-btn">
            <Icon name={format === 'pdf' ? 'file-text' : 'file-down'} size={17} />
          </button>
        ) : (
          <Button key={format} variant="outline" size="sm" aria-disabled={!!busy || undefined} className="racco-no-print"
            onClick={() => go(format)} iconLeft={<Icon name={format === 'pdf' ? 'file-text' : 'file-down'} size={16} />}>
            {busy === format ? 'Preparing…' : label}
          </Button>
        );
      })}
    </>
  );
}
