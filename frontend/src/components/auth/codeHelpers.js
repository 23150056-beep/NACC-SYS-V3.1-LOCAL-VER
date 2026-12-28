import { useEffect, useState } from 'react';

/* Pieces the sign-up and sign-in pages share, so the two emailed-code flows
 * look and behave as one: the step indicator, the resend countdown and the
 * Gmail shape check. */

// How long "Send a new code" stays locked. The server allows one a minute.
export const RESEND_WAIT_SECONDS = 60;

// Mirror of accounts/gmail.py normalise's shape rule, so the form can say what
// is wrong before a round trip. The server stays the authority.
export function looksLikeGmail(raw) {
  const v = String(raw || '').trim().toLowerCase();
  const at = v.lastIndexOf('@');
  if (at < 1) return false;
  const domain = v.slice(at + 1);
  if (domain !== 'gmail.com' && domain !== 'googlemail.com') return false;
  const local = v.slice(0, at).split('+')[0].replace(/\./g, '');
  return /^[a-z0-9]{6,30}$/.test(local);
}

export const GMAIL_PROBLEM = 'Use a Gmail address (name@gmail.com).';

/** Counts down from `start` once a second; `restart()` begins again. */
export function useCountdown() {
  const [left, setLeft] = useState(0);
  useEffect(() => {
    if (left <= 0) return undefined;
    const t = setTimeout(() => setLeft((n) => n - 1), 1000);
    return () => clearTimeout(t);
  }, [left]);
  return [left, (n = RESEND_WAIT_SECONDS) => setLeft(n)];
}

// Digits only, six at most: a pasted "123 456" or "123-456" still works.
export const cleanCode = (v) => String(v || '').replace(/\D/g, '').slice(0, 6);

export const linkButtonStyle = {
  background: 'none', border: 'none', padding: 0, cursor: 'pointer',
  fontFamily: 'var(--font-sans)', fontSize: 13, fontWeight: 700, color: 'var(--blue-600)',
};

// A main button on the card. It grows when large text needs a second line.
export const authButton = { height: 'auto', minHeight: 'var(--auth-btn)', whiteSpace: 'normal' };
