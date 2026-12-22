import { useCallback, useEffect, useRef, useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import { useToast } from '../context/ToastContext';
import { useConfirm } from '../context/ConfirmContext';
import { useActivity } from '../context/ActivityContext';
import { useLayout } from '../context/LayoutContext';
import { useAssistant } from '../context/AssistantContext';
import { useCensus } from '../context/CensusContext';
import api from '../api/client';
import {
  Alert, Button, FormField, Icon, PasswordInput, ConfirmDialog, RoleAccessPanel, ROLE_META, roleLabel,
} from '../ui';
import { SEES_EVERY_RECORD, SOCIAL_WORK } from '../config/roles';
import { screenIdFor, screensFor, tabIsActive, topTabsFor } from '../config/nav';
import { ACTION_META, eventDestination, eventText } from '../utils/activity';
import UserAvatar from './UserAvatar';
import { timeAgo } from '../utils/time';
import { initialsOf } from '../utils/child';
import GlobalSearch from './GlobalSearch';
import './header-phone.css';

// The header's initials chip keeps its amber when there is no picture.
const AMBER_CHIP = { background: 'var(--amber-400)', color: 'var(--amber-900)', fontWeight: 800 };

/* The chrome, on deep navy, 56px tall, identical on every screen.
 *
 * Left to right: who this office is, one search box, the handful of places
 * people actually go, then the things that are about YOU rather than about the
 * casework — notifications, help, your own account. That order is not a
 * preference; it is the order almost every application the staff already use
 * puts them in, and borrowing it is the entire point.
 *
 * The old header carried the screen's title and subtitle. Those moved into the
 * screens themselves, where a title can sit next to the buttons that act on
 * it, and the space they freed is what the tab strip now occupies.
 */

const NOTIF_TABS = [
  { key: 'all', label: 'All' },
  { key: 'record', label: 'Records' },
  { key: 'user', label: 'Users' },
  { key: 'security', label: 'Security' },
];

const EMPTY_PW = { current_password: '', new_password: '', confirm: '' };

/* One popover shape for the three things that hang off the right of the bar.
 * `onClose` fires on an outside click or Escape — every one of them needs it,
 * and three copies of the same effect is how they drift. */
function Popover({ open, onClose, width, children, label }) {
  const ref = useRef(null);
  const { phone } = useLayout();
  useEffect(() => {
    if (!open) return undefined;
    const onDoc = (e) => { if (ref.current && !ref.current.contains(e.target)) onClose(); };
    const onKey = (e) => {
      if (e.key !== 'Escape') return;
      // Back to the trigger (the first button here), unless the focus has
      // already gone somewhere else on the page.
      const at = document.activeElement;
      if (at === document.body || ref.current?.contains(at)) ref.current?.querySelector('button')?.focus();
      onClose();
    };
    document.addEventListener('mousedown', onDoc);
    document.addEventListener('keydown', onKey);
    return () => { document.removeEventListener('mousedown', onDoc); document.removeEventListener('keydown', onKey); };
  }, [open, onClose]);

  return (
    <div ref={ref} style={{ position: 'relative', flex: 'none' }}>
      {children[0]}
      {open && (
        <div
          role="group"
          aria-label={label}
          style={{
            // On a phone the menu hangs from the bar's foot at the screen's own
            // edges: anchored to its button it ran off the left of a 320 screen.
            ...(phone
              ? { position: 'fixed', top: 'calc(var(--topbar-h) + 4px)', right: 8, width: `min(${width}px, calc(100vw - 16px))` }
              : { position: 'absolute', top: 46, right: 0, width }),
            background: 'var(--surface)', border: '1px solid var(--border)',
            borderRadius: 'var(--radius-card)', boxShadow: 'var(--shadow-xl)',
            overflow: 'hidden', zIndex: 60, animation: 'racco-pop-in var(--dur-base) var(--ease-out)',
          }}
        >
          {children[1]}
        </div>
      )}
    </div>
  );
}

function UtilityButton({ icon, label, on, badge = 0, onClick, ...rest }) {
  return (
    <button
      type="button" onClick={onClick} title={label} aria-label={label} aria-expanded={on} {...rest}
      style={{
        position: 'relative', width: 38, height: 38, borderRadius: '50%', border: 'none',
        background: on ? 'rgba(255,255,255,0.22)' : 'var(--chrome-fill)', color: 'var(--chrome-ink)',
        display: 'flex', alignItems: 'center', justifyContent: 'center', cursor: 'pointer',
        transition: 'background var(--dur-fast) var(--ease-out)',
      }}
      onMouseEnter={(e) => { e.currentTarget.style.background = 'rgba(255,255,255,0.22)'; }}
      onMouseLeave={(e) => { e.currentTarget.style.background = on ? 'rgba(255,255,255,0.22)' : 'var(--chrome-fill)'; }}
    >
      <Icon name={icon} size={19} />
      {badge > 0 && (
        <span className="racco-mono" style={{ position: 'absolute', top: -2, right: -2, minWidth: 17, height: 17, padding: '0 4px', borderRadius: 'var(--radius-pill)', background: 'var(--red-500)', color: '#fff', fontSize: 10, fontWeight: 800, display: 'inline-flex', alignItems: 'center', justifyContent: 'center', border: '2px solid var(--chrome)' }}>
          {badge}
        </span>
      )}
    </button>
  );
}

/* The assistant's header door (owner's brief, Oct 2026): a button beside the
 * bell and the shortcut Ctrl+/, both toggling the same panel the floating
 * launcher does. The shortcut is the plain chord only (Ctrl+Shift+/ and
 * Ctrl+Alt+/ belong to the browser and to AltGr keyboards) and is ignored while
 * a modal drawer or dialog owns the keyboard - the same rule as Ctrl K - except
 * the assistant's own panel, which is modal below 640px and must be able to
 * close itself. A one-time hint points at the button; it is remembered per
 * person in localStorage as a flag and nothing else, and a browser that will
 * not store it simply never shows the hint. */
const hintKey = (userId) => `nacc-hint:assistant:${userId}`;

function AssistantDoor({ showButton, onOpen }) {
  const { user } = useAuth();
  const { open, toggleAssistant, caps, enabled } = useAssistant();
  const [hint, setHint] = useState(false);
  const userId = user?.id;

  useEffect(() => {
    const onKey = (e) => {
      if (!(e.ctrlKey || e.metaKey) || e.shiftKey || e.altKey || e.key !== '/') return;
      e.preventDefault();
      if (document.querySelector('[aria-modal="true"]:not(#assistant-panel)')) return;
      if (!open) onOpen();
      toggleAssistant();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, onOpen, toggleAssistant]);

  const dismiss = useCallback(() => {
    setHint(false);
    try { localStorage.setItem(hintKey(userId), '1'); } catch { /* not remembered: shown again */ }
  }, [userId]);

  // Shown once the answer is in and the assistant is on - a hint pointing at a
  // switched-off assistant is noise - and never after it has been used.
  useEffect(() => {
    if (!userId || !showButton || !caps || !enabled) { setHint(false); return; }
    try { setHint(!localStorage.getItem(hintKey(userId))); } catch { setHint(false); }
  }, [userId, showButton, caps, enabled]);
  useEffect(() => { if (open && hint) dismiss(); }, [open, hint, dismiss]);

  if (!showButton) return null;
  return (
    <div style={{ position: 'relative', flex: 'none' }}>
      <UtilityButton
        icon="sparkles" label="Assistant" on={open}
        aria-controls="assistant-panel" aria-keyshortcuts="Control+/ Meta+/"
        title="Assistant (Ctrl+/)"
        onClick={() => { if (!open) onOpen(); toggleAssistant(); }}
      />
      {hint && (
        <div
          role="note" aria-label="Tip: the assistant"
          onKeyDown={(e) => { if (e.key === 'Escape') dismiss(); }}
          style={{
            position: 'absolute', top: 46, right: 0, width: 262, zIndex: 62, padding: '12px 14px',
            background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: 'var(--radius-card)',
            boxShadow: 'var(--shadow-xl)', animation: 'racco-pop-in var(--dur-base) var(--ease-out)',
          }}
        >
          <div style={{ fontWeight: 800, fontSize: 13, color: 'var(--text-strong)' }}>Ask the assistant</div>
          <p style={{ margin: '4px 0 10px', fontSize: 12.5, lineHeight: 1.55, color: 'var(--text-body)' }}>
            Look up your caseload in a sentence. Press <span className="racco-mono" style={{ fontWeight: 600, border: '1px solid var(--border)', borderRadius: 'var(--radius-xs)', padding: '0 5px' }}>Ctrl /</span> or
            this button, from any screen.
          </p>
          <Button size="sm" variant="secondary" onClick={dismiss}>Got it</Button>
        </div>
      )}
    </div>
  );
}

function MenuRow({ icon, label, sub, tone = 'neutral', onClick }) {
  return (
    <button
      type="button" onClick={onClick}
      style={{
        width: '100%', display: 'flex', alignItems: 'center', gap: 11, padding: '8px 9px',
        borderRadius: 'var(--radius-sm)', border: 'none', background: 'transparent',
        cursor: 'pointer', textAlign: 'left', fontFamily: 'var(--font-sans)',
      }}
      onMouseEnter={(e) => { e.currentTarget.style.background = 'var(--ink-50)'; }}
      onMouseLeave={(e) => { e.currentTarget.style.background = 'transparent'; }}
    >
      <span style={{ display: 'inline-flex', alignItems: 'center', justifyContent: 'center', width: 32, height: 32, borderRadius: '50%', flex: 'none', background: tone === 'danger' ? 'var(--red-50)' : 'var(--ink-50)', color: tone === 'danger' ? 'var(--red-700)' : 'var(--text-body)' }}>
        <Icon name={icon} size={17} />
      </span>
      <span style={{ flex: 1, minWidth: 0 }}>
        <span style={{ display: 'block', fontWeight: 700, fontSize: 13, color: tone === 'danger' ? 'var(--red-700)' : 'var(--text-strong)' }}>{label}</span>
        {sub && <span style={{ display: 'block', fontSize: 11, color: 'var(--text-faint)' }}>{sub}</span>}
      </span>
    </button>
  );
}

export default function AppHeader() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const toast = useToast();
  const confirm = useConfirm();
  const layout = useLayout();
  const { pendingAssignments } = useCensus();
  const { events, unreadCount, markSeen } = useActivity();

  const role = user?.role_name || 'Staff';
  const name = user?.fullname || user?.username || 'User';
  const firstName = name.split(' ')[0];
  const screenId = screenIdFor(location.pathname);

  const tabs = topTabsFor(role);
  // Everything the tab strip does not carry. Only offered when the rail is
  // gone — otherwise the rail is already showing all of it, and a menu
  // duplicating the thing next to it is just noise.
  /* Under 480 the six tabs do not fit beside the logo, the search icon, the bell
   * and the avatar, and they drew over their neighbours. The ones that do not
   * fit go to "More" instead. 206px is what the other four controls and the
   * gaps cost; each tab may shrink to 32px, and More is one more of them. */
  const phoneTabs = layout.phone
    ? Math.max(1, Math.floor((layout.width - 206 - 32) / 34)) : tabs.length;
  /* From 480 to 899 (the rail is gone, "More" exists) the strip has what is left
   * after the logo, the search pill, the bell and the avatar - and at 480-~700
   * that is less than six tabs at their 36px minimum, so they drew over the
   * pill and the bell. Whatever does not fit goes to "More", as under 480.
   * When everything fits (with More as wide as it has always been) nothing here
   * changes. The strip is centred and may spill `SPILL`px in all before it
   * touches a neighbour (the two 16px gaps, 4px kept clear each side), which is
   * how six tabs have always sat at 640 for a Social Worker. Once tabs are
   * dropped, More shrinks to a tab's 36px to leave the room to them. */
  const SPILL = 24;
  const hasRoomFor = (n, moreW) => {
    const more = screensFor(role).length > n;
    const cluster = 90; // bell 38 + gap 8 + avatar 44, below 1024px
    const avail = layout.width - 32 - 34 - layout.searchWidth - cluster - 3 * 16;
    return n * 36 + Math.max(0, n - 1) * 4 + (more ? 4 + moreW : 0) <= avail + SPILL;
  };
  let tabCount = phoneTabs;
  let moreWidth = layout.phone ? 32 : layout.tabWidth;
  if (!layout.phone && !layout.leftRailOn && !hasRoomFor(tabs.length, layout.tabWidth)) {
    moreWidth = 36;
    tabCount = tabs.length;
    while (tabCount > 1 && !hasRoomFor(tabCount, 36)) tabCount -= 1;
  }
  const shownTabs = tabs.slice(0, tabCount);
  const overflow = screensFor(role).filter((s) => !shownTabs.some((t) => t.id === s.id));

  const [searchOpen, setSearchOpen] = useState(false);
  const [notifOpen, setNotifOpen] = useState(false);
  const [helpOpen, setHelpOpen] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const [moreOpen, setMoreOpen] = useState(false);
  const [notifTab, setNotifTab] = useState('all');
  const [logoutOpen, setLogoutOpen] = useState(false);
  const accountRef = useRef(null);

  // Self-service password change — every role, not just administrators.
  const [pwOpen, setPwOpen] = useState(false);
  const [pw, setPw] = useState(EMPTY_PW);
  const [pwError, setPwError] = useState('');
  const [pwBusy, setPwBusy] = useState(false);

  // Only one of these may be open at a time; two popovers overlapping in a
  // 56px bar is unreadable.
  const openOnly = (which) => {
    setSearchOpen(which === 'search');
    setNotifOpen(which === 'notif');
    setHelpOpen(which === 'help');
    setMenuOpen(which === 'menu');
    setMoreOpen(which === 'more');
  };

  // Navigating away closes whatever was hanging open. Written out rather than
  // calling openOnly so the dependency list stays honest.
  useEffect(() => {
    setSearchOpen(false); setNotifOpen(false); setHelpOpen(false);
    setMenuOpen(false); setMoreOpen(false);
  }, [location.pathname]);

  const shownEvents = events.filter((e) => notifTab === 'all' || e.category === notifTab);
  // The ISA reads every category; a social worker and the RACC Officer the
  // records one (the server scopes the Officer to it); a psychologist only what
  // was addressed to them.
  const notifTabs = role === 'Administrator' ? NOTIF_TABS
    : SOCIAL_WORK.includes(role) ? NOTIF_TABS.filter((t) => ['all', 'record'].includes(t.key))
      : NOTIF_TABS.filter((t) => t.key === 'all');

  const openPw = () => { setPw(EMPTY_PW); setPwError(''); setPwOpen(true); openOnly(null); };

  const submitPw = async (e) => {
    e.preventDefault();
    setPwError('');
    if (pw.new_password.length < 8) { setPwError('New password must be at least 8 characters.'); return; }
    if (pw.new_password !== pw.confirm) { setPwError('Passwords do not match.'); return; }
    if (!(await confirm({
      description: 'Your password changes now. Every session signed in with the old one ends, '
        + 'this one included, and you sign in again with the new password.',
      confirmLabel: 'Yes, change it',
    }))) return;
    setPwBusy(true);
    try {
      const { data } = await api.post('/auth/change-password/', {
        current_password: pw.current_password, new_password: pw.new_password,
      });
      setPwOpen(false);
      // Same rule as the forced-change gate, and for the same reason: the
      // session this was changed from no longer authenticates.
      if (data?.reauthenticate) {
        toast.success('Password changed. Please sign in with your new password.');
        logout();
        return;
      }
      toast.success('Password changed.');
    } catch (err) {
      const data = err.response?.data || {};
      const msg = data.current_password || data.new_password || data.non_field_errors || data.detail
        || 'Could not change the password.';
      setPwError(Array.isArray(msg) ? msg[0] : msg);
    } finally {
      setPwBusy(false);
    }
  };

  // Records carries the psychologist's unanswered assignment requests.
  const badgeFor = (id) => (id === 'records' ? pendingAssignments : 0);
  const overflowWaiting = overflow.reduce((n, s) => n + badgeFor(s.id), 0);
  const roleDot = (ROLE_META[role] || ROLE_META.Staff).color;
  const roleShort = ROLE_META[role]?.short || roleLabel(role);
  // The account button's accessible name starts with the text it shows. A
  // nameless account's first name is its email address, which is left out.
  const accountText = [
    !user?.photo_version && (initialsOf(user?.fullname || user?.username || user?.email || 'User') || '?').toUpperCase(),
    layout.identityOn && !firstName.includes('@') && firstName,
    layout.identityOn && roleShort,
  ].filter(Boolean).join(' ');
  const accountLabel = accountText ? `${accountText}, your account` : 'Your account';

  return (
    <header
      style={{
        height: 'var(--topbar-h)', flex: 'none', background: 'var(--chrome)',
        display: 'flex', alignItems: 'center', gap: layout.phone ? 6 : 16, padding: layout.phone ? '0 10px' : '0 16px',
        position: 'relative', zIndex: 30,
      }}
    >
      {/* Brand. Its width tracks the rail so the two line up down the page —
          but it must not reserve a 234px column once the rail is gone. */}
      <div style={{ width: layout.brandWidth, flex: 'none', display: 'flex', alignItems: 'center', gap: 10, minWidth: 0 }}>
        <img
          src="/racco-seal.webp" alt="" aria-hidden="true" width="34" height="34"
          style={{ width: 34, height: 34, borderRadius: '50%', objectFit: 'cover', flex: 'none', boxShadow: '0 0 0 2px rgba(255,255,255,0.18)' }}
        />
        {layout.brandTextOn && (
          <div style={{ lineHeight: 1.05, minWidth: 0 }}>
            <div style={{ fontFamily: 'var(--font-display)', fontWeight: 800, fontSize: 14, color: 'var(--chrome-ink)', whiteSpace: 'nowrap' }}>NACC &ndash; RACCO 1</div>
            <div style={{ fontFamily: 'var(--font-sans)', fontWeight: 700, fontSize: 8.5, letterSpacing: '0.1em', textTransform: 'uppercase', color: 'var(--chrome-ink-dim)', whiteSpace: 'nowrap' }}>Child Care · Region I</div>
          </div>
        )}
      </div>

      <GlobalSearch open={searchOpen} onOpenChange={(v) => openOnly(v ? 'search' : null)} />

      {/* Tabs. Icon-only and centred, with the label as the tooltip: five or
          six destinations is few enough to learn by position, and labels here
          cost the width the search box needs. They give up width before they
          spill: under 1180 the strip has less room than six tabs at full
          width, and centred overflow ran out under the search box on its left
          (the clear button sat beneath the first tab) and the bell on its right. */}
      <nav aria-label="Primary" style={{ flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center', gap: layout.phone ? 2 : 4, minWidth: 0 }}>
        {shownTabs.map((t) => {
          const on = tabIsActive(t.id, screenId, role);
          const badge = badgeFor(t.id);
          return (
            <button
              key={t.id} type="button" title={t.label} aria-label={t.label} aria-current={on ? 'page' : undefined}
              onClick={() => navigate(t.to)}
              style={{
                position: 'relative', width: layout.tabWidth, minWidth: layout.phone ? 32 : 36, height: 44, border: 'none',
                borderRadius: 'var(--radius-sm)', background: on ? 'rgba(255,255,255,0.12)' : 'transparent',
                cursor: 'pointer', display: 'flex', alignItems: 'center', justifyContent: 'center',
                color: on ? 'var(--chrome-ink)' : 'var(--chrome-ink-soft)', flex: '0 1 auto',
                transition: 'background var(--dur-fast) var(--ease-out), color var(--dur-fast) var(--ease-out)',
              }}
              onMouseEnter={(e) => { if (!on) e.currentTarget.style.background = 'rgba(255,255,255,0.08)'; }}
              onMouseLeave={(e) => { if (!on) e.currentTarget.style.background = 'transparent'; }}
            >
              <Icon name={t.icon} size={21} strokeWidth={on ? 2.2 : 1.9} />
              <span style={{ position: 'absolute', left: 14, right: 14, bottom: -6, height: 3, borderRadius: 3, background: on ? 'var(--amber-400)' : 'transparent' }} />
              {badge > 0 && (
                /* Hung off the icon's corner from the tab's OWN width (a
                   percentage), not layout.tabWidth: the strip shrinks the
                   tabs below that, and a badge placed for the wider tab sat
                   over most of the icon. Never nearer the edge than 2px, so
                   even three digits stay inside a 36px tab. */
                <span className="racco-mono" style={{ position: 'absolute', top: 4, right: 'max(2px, calc(50% - 23px))', minWidth: 16, height: 16, padding: '0 4px', borderRadius: 'var(--radius-pill)', background: 'var(--red-500)', color: '#fff', fontSize: 9.5, fontWeight: 800, display: 'inline-flex', alignItems: 'center', justifyContent: 'center', border: '2px solid var(--chrome)' }}>
                  {badge}
                </span>
              )}
            </button>
          );
        })}

        {/* Below 900px the rail is gone, so the destinations it was carrying
            have to arrive somewhere. Without this, Settings and Instruments
            are simply unreachable on a narrow window. */}
        {!layout.leftRailOn && overflow.length > 0 && (
          <Popover open={moreOpen} onClose={() => setMoreOpen(false)} width={272} label="More destinations">
            <button
              type="button" title="More" aria-label={overflowWaiting > 0 ? `More destinations, ${overflowWaiting} waiting` : 'More destinations'} aria-expanded={moreOpen}
              onClick={() => openOnly(moreOpen ? null : 'more')}
              style={{
                position: 'relative', width: moreWidth, height: 44, border: 'none', borderRadius: 'var(--radius-sm)',
                background: moreOpen ? 'rgba(255,255,255,0.12)' : 'transparent', cursor: 'pointer',
                display: 'flex', alignItems: 'center', justifyContent: 'center',
                color: moreOpen ? 'var(--chrome-ink)' : 'var(--chrome-ink-soft)', flex: 'none',
              }}
            >
              <Icon name="more-horizontal" size={21} />
              {overflowWaiting > 0 && (
                <span aria-hidden="true" className="racco-mono" data-testid="more-badge" style={{ position: 'absolute', top: 4, right: 'max(2px, calc(50% - 23px))', minWidth: 16, height: 16, padding: '0 4px', borderRadius: 'var(--radius-pill)', background: 'var(--red-500)', color: '#fff', fontSize: 9.5, fontWeight: 800, display: 'inline-flex', alignItems: 'center', justifyContent: 'center', border: '2px solid var(--chrome)' }}>
                  {overflowWaiting}
                </span>
              )}
            </button>
            <div style={{ padding: 6 }}>
              {overflow.map((s) => (
                <MenuRow
                  key={s.id} icon={s.icon} label={s.label}
                  sub={badgeFor(s.id) > 0 ? `${badgeFor(s.id)} waiting` : undefined}
                  onClick={() => { setMoreOpen(false); navigate(s.to); }}
                />
              ))}
            </div>
          </Popover>
        )}
      </nav>

      <div style={{ flex: 'none', display: 'flex', alignItems: 'center', gap: 8 }}>
        {/* The bell is not width-gated. Everything else in this cluster has a
            second door — help repeats what the profile menu says, the profile
            menu is the avatar itself — but an unread notification has no other
            route, and hiding it below 1024 meant a narrow window silently
            stopped telling anyone anything. */}
        <Popover open={notifOpen} onClose={() => setNotifOpen(false)} width={340} label="Notifications">
            <UtilityButton
              icon="bell" on={notifOpen} badge={unreadCount}
              label={`Notifications${unreadCount ? `, ${unreadCount} unread` : ''}`}
              onClick={() => { const next = !notifOpen; openOnly(next ? 'notif' : null); if (next) markSeen(); }}
            />
            <>
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', padding: '13px 16px', borderBottom: '1px solid var(--divider)' }}>
                <span style={{ fontFamily: 'var(--font-display)', fontWeight: 800, fontSize: 14, color: 'var(--text-strong)' }}>Notifications</span>
                <span className="racco-eyebrow" style={{ fontSize: 'var(--text-3xs)' }}>{unreadCount} new</span>
              </div>
              <div style={{ display: 'flex', gap: 4, padding: '8px 12px', borderBottom: '1px solid var(--divider)' }}>
                {notifTabs.map((t) => {
                  const on = notifTab === t.key;
                  return (
                    <button
                      key={t.key} type="button" onClick={() => setNotifTab(t.key)}
                      style={{ flex: 1, padding: '5px 6px', borderRadius: 'var(--radius-sm)', border: 'none', cursor: 'pointer', fontFamily: 'var(--font-sans)', fontWeight: 700, fontSize: 11.5, background: on ? 'var(--blue-50)' : 'transparent', color: on ? 'var(--blue-700)' : 'var(--text-muted)' }}
                    >
                      {t.label}
                    </button>
                  );
                })}
              </div>
              <div className="racco-scroll" style={{ maxHeight: 320, overflowY: 'auto' }}>
                {shownEvents.length === 0 ? (
                  <div style={{ padding: '24px 16px', textAlign: 'center', fontSize: 12.5, color: 'var(--text-faint)' }}>No activity yet.</div>
                ) : shownEvents.map((n, i) => {
                  const meta = ACTION_META[n.action] || ACTION_META.created;
                  return (
                    <button
                      key={n.id ?? i} type="button"
                      onClick={() => { setNotifOpen(false); navigate(eventDestination(n, role)); }}
                      style={{ width: '100%', textAlign: 'left', display: 'flex', gap: 11, padding: '11px 16px', borderBottom: i < shownEvents.length - 1 ? '1px solid var(--divider-row)' : 'none', border: 'none', background: 'transparent', cursor: 'pointer', fontFamily: 'var(--font-sans)' }}
                      onMouseEnter={(e) => { e.currentTarget.style.background = 'var(--blue-50)'; }}
                      onMouseLeave={(e) => { e.currentTarget.style.background = 'transparent'; }}
                    >
                      <span style={{ width: 26, height: 26, borderRadius: 'var(--radius-sm)', flex: 'none', display: 'inline-flex', alignItems: 'center', justifyContent: 'center', background: meta.bg, color: meta.color }}>
                        <Icon name={meta.icon} size={14} />
                      </span>
                      <span style={{ flex: 1, minWidth: 0 }}>
                        <span style={{ display: 'block', fontSize: 12.5, color: 'var(--text-strong)', fontWeight: 600, lineHeight: 1.4 }}>{eventText(n)}</span>
                        <span style={{ display: 'block', fontSize: 11, color: 'var(--text-faint)', marginTop: 2 }}>{n.actor_label} · {timeAgo(n.created_at)}</span>
                      </span>
                    </button>
                  );
                })}
              </div>
              <button
                type="button" className="racco-btn"
                onClick={() => { setNotifOpen(false); navigate('/activity'); }}
                style={{ width: '100%', padding: '9px 13px', textAlign: 'center', background: 'var(--ink-25)', border: 'none', borderTop: '1px solid var(--divider)', cursor: 'pointer', fontFamily: 'var(--font-sans)', fontWeight: 700, fontSize: 12, color: 'var(--blue-600)' }}
              >
                View full audit trail
              </button>
            </>
            </Popover>

        {/* A second door to the panel the floating launcher opens. Where the
            help button is hidden for room, so is this: the launcher stays. */}
        <AssistantDoor showButton={layout.utilityIconsOn} onOpen={() => openOnly(null)} />

        {layout.utilityIconsOn && (
          <Popover open={helpOpen} onClose={() => setHelpOpen(false)} width={318} label="Help">
              <UtilityButton icon="help-circle" label="Help" on={helpOpen} onClick={() => openOnly(helpOpen ? null : 'help')} />
              <div style={{ padding: 14, display: 'flex', flexDirection: 'column', gap: 12 }}>
                <div>
                  <div className="racco-eyebrow" style={{ fontSize: 'var(--text-3xs)', marginBottom: 6 }}>Shortcuts</div>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 9, fontSize: 12.5, color: 'var(--text-body)' }}>
                    <span className="racco-mono" style={{ fontSize: 11, fontWeight: 600, border: '1px solid var(--border)', borderRadius: 'var(--radius-xs)', padding: '1px 6px' }}>Ctrl K</span>
                    Search, or type an action: &ldquo;book&rdquo;, &ldquo;upload&rdquo;
                  </div>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 9, marginTop: 6, fontSize: 12.5, color: 'var(--text-body)' }}>
                    <span className="racco-mono" style={{ fontSize: 11, fontWeight: 600, border: '1px solid var(--border)', borderRadius: 'var(--radius-xs)', padding: '1px 6px' }}>Ctrl /</span>
                    Open or close the assistant
                  </div>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 9, marginTop: 6, fontSize: 12.5, color: 'var(--text-body)' }}>
                    <span className="racco-mono" style={{ fontSize: 11, fontWeight: 600, border: '1px solid var(--border)', borderRadius: 'var(--radius-xs)', padding: '1px 6px' }}>&rarr;</span>
                    On a child in the results: book, upload, edit
                  </div>
                </div>
                <RoleAccessPanel to={role} />
                <p style={{ fontSize: 11.5, lineHeight: 1.6, color: 'var(--text-muted)' }}>
                  Something missing that you expect to see? It is a role, not a fault &mdash; ask an
                  administrator to check what your account is assigned.
                </p>
              </div>
          </Popover>
        )}

        <Popover open={menuOpen} onClose={() => setMenuOpen(false)} width={290} label="Your account">
          <button
            ref={accountRef} type="button" onClick={() => openOnly(menuOpen ? null : 'menu')}
            aria-label={accountLabel} aria-expanded={menuOpen}
            style={{
              display: 'flex', alignItems: 'center', gap: 9, height: 38, padding: '0 10px 0 4px',
              border: 'none', borderRadius: 'var(--radius-pill)', background: 'var(--chrome-fill)',
              cursor: 'pointer', transition: 'background var(--dur-fast) var(--ease-out)',
            }}
            onMouseEnter={(e) => { e.currentTarget.style.background = 'rgba(255,255,255,0.22)'; }}
            onMouseLeave={(e) => { e.currentTarget.style.background = 'var(--chrome-fill)'; }}
          >
            <UserAvatar user={user} size={30} fallbackStyle={AMBER_CHIP} />
            {layout.identityOn && (
              <>
                {' '}
                <span style={{ lineHeight: 1.1, textAlign: 'left' }}>
                  <span style={{ display: 'block', fontFamily: 'var(--font-sans)', fontWeight: 700, fontSize: 12.5, color: 'var(--chrome-ink)', whiteSpace: 'nowrap' }}>{firstName}</span>
                  {' '}
                  <span style={{ display: 'block', fontFamily: 'var(--font-sans)', fontWeight: 700, fontSize: 9.5, letterSpacing: '0.06em', textTransform: 'uppercase', whiteSpace: 'nowrap', color: 'var(--chrome-ink-soft)' }}>{roleShort}</span>
                </span>
                <Icon name="chevron-down" size={17} style={{ color: 'var(--chrome-ink-soft)' }} />
              </>
            )}
          </button>
          <>
            <div style={{ padding: '12px 13px', display: 'flex', alignItems: 'center', gap: 11, borderBottom: '1px solid var(--divider)' }}>
              <UserAvatar user={user} size={42} fallbackStyle={AMBER_CHIP} />
              <span style={{ flex: 1, minWidth: 0 }}>
                <span style={{ display: 'block', fontWeight: 800, fontSize: 14, color: 'var(--text-strong)', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{name}</span>
                <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontWeight: 600, fontSize: 11.5, color: 'var(--text-muted)' }}>
                  <span style={{ width: 7, height: 7, borderRadius: '50%', background: roleDot }} />{roleLabel(role)}
                </span>
              </span>
            </div>
            <div style={{ padding: 6 }}>
              <MenuRow icon="user-circle" label="See your profile"
                       sub={SEES_EVERY_RECORD.includes(role) ? 'Contact details, mobile number for texts' : 'Name, contact number, signature'}
                       onClick={() => { setMenuOpen(false); navigate('/profile'); }} />
              {role === 'Administrator' && (
                <MenuRow icon="settings" label="Settings" sub="Agency, notifications, assistant" onClick={() => { setMenuOpen(false); navigate('/settings'); }} />
              )}
              <MenuRow icon="key-round" label="Change password" sub="Takes effect immediately" onClick={openPw} />
            </div>
            <div style={{ height: 1, background: 'var(--divider)' }} />
            <div style={{ padding: 6 }}>
              <MenuRow icon="log-out" label="Log out" tone="danger" onClick={() => { accountRef.current?.focus(); setMenuOpen(false); setLogoutOpen(true); }} />
            </div>
          </>
        </Popover>
      </div>

      {pwOpen && (
        <div onClick={() => setPwOpen(false)} style={{ position: 'fixed', inset: 0, background: 'rgba(14,19,29,0.4)', display: 'flex', alignItems: 'center', justifyContent: 'center', zIndex: 90, animation: 'racco-fade-in var(--dur-base) var(--ease-out)' }}>
          <form onSubmit={submitPw} onClick={(e) => e.stopPropagation()} style={{ width: 420, maxWidth: '92%', background: 'var(--surface)', borderRadius: 'var(--radius-xl)', boxShadow: 'var(--shadow-xl)', padding: 24, display: 'flex', flexDirection: 'column', gap: 16 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
              <div style={{ fontFamily: 'var(--font-display)', fontWeight: 800, fontSize: 17, color: 'var(--text-strong)' }}>Change Password</div>
              <button type="button" onClick={() => setPwOpen(false)} aria-label="Close" style={{ width: 30, height: 30, borderRadius: 'var(--radius-sm)', border: '1px solid var(--border)', background: 'var(--surface)', color: 'var(--text-muted)', cursor: 'pointer', display: 'inline-flex', alignItems: 'center', justifyContent: 'center' }}><Icon name="x" size={16} /></button>
            </div>
            {pwError && <Alert tone="danger" icon={<Icon name="alert-triangle" size={18} />}>{pwError}</Alert>}
            <FormField label="Current Password">
              <PasswordInput value={pw.current_password} onChange={(e) => setPw({ ...pw, current_password: e.target.value.replace(/\s/g, '') })} placeholder="••••••••" autoComplete="current-password" required autoFocus />
            </FormField>
            <FormField label="New Password">
              <PasswordInput value={pw.new_password} onChange={(e) => setPw({ ...pw, new_password: e.target.value.replace(/\s/g, '') })} placeholder="••••••••" leading={<Icon name="lock-keyhole" size={16} />} autoComplete="new-password" required />
            </FormField>
            <FormField label="Confirm New Password">
              <PasswordInput value={pw.confirm} onChange={(e) => setPw({ ...pw, confirm: e.target.value.replace(/\s/g, '') })} placeholder="••••••••" leading={<Icon name="lock-keyhole" size={16} />} autoComplete="new-password" required />
            </FormField>
            <Button type="submit" variant="primary" fullWidth disabled={pwBusy} iconLeft={<Icon name="check" size={16} />}>
              {pwBusy ? 'Updating…' : 'Update Password'}
            </Button>
          </form>
        </div>
      )}

      {logoutOpen && (
        <ConfirmDialog
          onClose={() => setLogoutOpen(false)}
          onConfirm={() => { setLogoutOpen(false); logout(); navigate('/login'); }}
          tone="warning" icon={<Icon name="log-out" size={19} />}
          title="Log out?"
          description="This signs you out of every tab in this browser that is signed in to your account. What is saved is kept; typing not yet saved in those tabs is lost."
          confirmLabel="Log out" cancelLabel="Stay signed in"
        />
      )}
    </header>
  );
}
