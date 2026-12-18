import { useEffect, useRef, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import { Badge, Icon, RoleBadge, PAGE } from '../ui';
import UserAvatar from '../components/UserAvatar';
import OverviewTab from './profile/OverviewTab';
import ProfileTab from './profile/ProfileTab';
import NotificationsTab from './profile/NotificationsTab';
import PhotoEditor from './profile/PhotoEditor';

/* Your own account: a compact header and three tabs.
 *
 * Overview is what you have been doing (read), Profile is what is yours and
 * written by you (picture, license, links), Notifications is how the system
 * reaches you. Reading and changing used to be interleaved in two columns, one
 * of them sticky, which hid the settings below the fold. The tab is kept in the
 * address (?tab=) so a link or a reload lands where it was; one that is
 * unknown, or not for this role, falls back to the default and is cleared.
 * Each tab holds its own state and stays mounted once opened, so an unsaved
 * edit survives a look at another tab.
 *
 * Everything on the Overview is REAL, from endpoints a Staff or Psychologist
 * account can already call: /api/activity/ (already scoped per role by the
 * server), /api/children/ (scoped to a psychologist's assigned children) and
 * /api/appointments/ (scoped to their own). Nothing new was needed on the
 * server to make this page worth opening.
 *
 * The "Links" card is the one thing on this page a person writes rather than
 * reads. It goes to /api/auth/me/profile/, which is bound to the caller and
 * takes no id — so there is no request shape that edits somebody else's. The
 * server normalises what gets typed (a full URL, a bare handle, an @handle
 * all mean the same thing) and refuses another site or a link to a post, so
 * the messages below come from it rather than being guessed at here.
 *
 * The "PRC license" card is the other thing a person writes, and only for a
 * social worker or a psychologist: the Social Case Study Report's signature
 * block prints the number and when it is valid until. An administrator is IT
 * support and has no license, so the server neither offers nor accepts it.
 *
 * There is no home address field. The earlier prototype had one; nothing in
 * the system reads a staff member's home address, and collecting personal
 * data with no purpose is what RA 10173 asks agencies not to do.
 */

const TABS = {
  overview: { label: 'Overview', icon: 'layout-dashboard' },
  profile: { label: 'Profile', icon: 'user-circle' },
  notifications: { label: 'Notifications', icon: 'bell' },
};

export default function MyProfile() {
  const { user } = useAuth();
  const role = user?.role_name;
  // The ISA has no Overview: its data would be the whole agency's and would
  // read as "yours" under those headings.
  const isAdmin = role === 'Administrator';
  const allowed = isAdmin ? ['profile', 'notifications'] : ['overview', 'profile', 'notifications'];
  const fallback = allowed[0];

  const [params, setParams] = useSearchParams();
  const asked = params.get('tab');
  const tab = allowed.includes(asked) ? asked : fallback;
  const [editing, setEditing] = useState(false);
  // A tab is mounted when first opened and kept, so it fetches only once.
  const [visited, setVisited] = useState(() => new Set([tab]));
  const tabRefs = useRef({});
  // 72px avatar on a phone, 96px otherwise (the cover shrinks to match, in CSS).
  const [small, setSmall] = useState(() => window.matchMedia?.('(max-width: 639px)').matches ?? false);
  useEffect(() => {
    const mq = window.matchMedia?.('(max-width: 639px)');
    if (!mq) return undefined;
    const on = () => setSmall(mq.matches);
    mq.addEventListener('change', on);
    return () => mq.removeEventListener('change', on);
  }, []);

  useEffect(() => {
    if (asked !== null && !allowed.includes(asked)) {
      setParams((p) => { const n = new URLSearchParams(p); n.delete('tab'); return n; }, { replace: true });
    }
  }, [asked, allowed.join(), setParams]);   // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    setVisited((v) => (v.has(tab) ? v : new Set(v).add(tab)));
  }, [tab]);

  const go = (id, focus = false) => {
    setParams((p) => { const n = new URLSearchParams(p); n.set('tab', id); return n; }, { replace: true });
    if (focus) tabRefs.current[id]?.focus();
  };

  // Left/Right/Home/End move between tabs (roving tabindex): one stop in the
  // Tab order, the arrows inside it.
  const onKeyDown = (e) => {
    const i = allowed.indexOf(tab);
    let next = null;
    if (e.key === 'ArrowRight') next = allowed[(i + 1) % allowed.length];
    else if (e.key === 'ArrowLeft') next = allowed[(i - 1 + allowed.length) % allowed.length];
    else if (e.key === 'Home') next = allowed[0];
    else if (e.key === 'End') next = allowed[allowed.length - 1];
    if (next) { e.preventDefault(); go(next, true); }
  };

  const panels = { overview: <OverviewTab />, profile: <ProfileTab onEditPhoto={() => setEditing(true)} />, notifications: <NotificationsTab /> };

  return (
    <div style={{ ...PAGE, maxWidth: 1080 }}>

      {/* ---------------------------- header ---------------------------- */}
      <div style={{ background: 'var(--surface)', border: '1px solid var(--border)',
                    borderRadius: 'var(--radius-lg)', boxShadow: 'var(--shadow-sm)',
                    overflow: 'hidden', marginBottom: 18 }}>
        {/* The same gradient as the sign-in page, so the account screen and the
            door you came through belong to one system. */}
        <div className="racco-profile-cover"
             style={{ position: 'relative',
                      background: 'linear-gradient(155deg, var(--blue-700), var(--blue-600) 60%, var(--blue-800))' }}>
          <div style={{ position: 'absolute', inset: 0,
                        background: 'radial-gradient(120% 120% at 100% 0%, rgba(255,172,42,0.24), transparent 55%)' }} />
        </div>
        {/* Only the avatar crosses the cover line, so the name never sits on
            the blue where it would be unreadable. */}
        <div className="racco-profile-head">
          <div className="racco-profile-avatar">
            <span style={{ display: 'inline-block', borderRadius: '50%', padding: 4, lineHeight: 0,
                           background: 'var(--surface)', boxShadow: 'var(--shadow-md)' }}>
              <UserAvatar user={user} size={small ? 72 : 96} tone="brand" />
            </span>
            <button type="button" className="racco-profile-camera racco-btn" aria-label="Change photo"
                    onClick={() => setEditing(true)}>
              <Icon name="camera" size={15} />
            </button>
          </div>
          <div style={{ display: 'flex', alignItems: 'flex-start', justifyContent: 'space-between',
                        gap: 12, flexWrap: 'wrap' }}>
            <div style={{ minWidth: 0 }}>
              <div style={{ fontFamily: 'var(--font-display)', fontWeight: 800, fontSize: 22,
                            lineHeight: 1.15, color: 'var(--text-strong)', overflowWrap: 'anywhere' }}>
                {user?.fullname || user?.username}
              </div>
              <div className="racco-mono" style={{ fontSize: 12.5, color: 'var(--text-muted)',
                                                   marginTop: 3, overflowWrap: 'anywhere' }}>
                {user?.email}
              </div>
            </div>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap', paddingTop: 3 }}>
              {role && <RoleBadge role={role} solid />}
              <Badge tone={user?.google_linked ? 'brand' : 'neutral'} size="sm">
                <Icon name={user?.google_linked ? 'badge-check' : 'key-round'} size={12} />
                {user?.google_linked ? 'Google' : 'Password'}
              </Badge>
            </div>
          </div>
        </div>

        <div role="tablist" aria-label="My profile" onKeyDown={onKeyDown} className="racco-profile-tabs">
          {allowed.map((id) => (
            <button key={id} type="button" role="tab" id={`profile-tab-${id}`}
                    ref={(el) => { tabRefs.current[id] = el; }}
                    aria-selected={tab === id} aria-controls={`profile-panel-${id}`}
                    tabIndex={tab === id ? 0 : -1}
                    className={`racco-profile-tab${tab === id ? ' is-on' : ''}`}
                    onClick={() => go(id)}>
              <Icon name={TABS[id].icon} size={15} />
              {TABS[id].label}
            </button>
          ))}
        </div>
      </div>

      {allowed.map((id) => (
        <div key={id} role="tabpanel" id={`profile-panel-${id}`} aria-labelledby={`profile-tab-${id}`}
             hidden={tab !== id} tabIndex={0} style={{ outline: 'none' }}>
          {visited.has(id) && panels[id]}
        </div>
      ))}

      <PhotoEditor open={editing} onClose={() => setEditing(false)} />
    </div>
  );
}
