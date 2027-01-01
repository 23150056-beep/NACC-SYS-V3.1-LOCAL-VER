import { Fragment, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import api from '../../api/client';
import { saveAssistantSettings } from '../../api/assistant';
import { testSmsDelivery } from '../../api/sms';
import { useAuth } from '../../context/AuthContext';
import { useConfirm, useNotice } from '../../context/ConfirmContext';
import { useToast } from '../../context/ToastContext';
import {
  Alert, Button, Icon, Input, Modal, ROLE_META, Skeleton, roleLabel,
} from '../../ui';
import { assistantSwitchConfirm } from '../../utils/assistantSwitch';
import { smsTestConfirm } from '../../utils/smsTestConfirm';
import { useOpenFromLink } from '../../utils/links';
import { useSingleFlight } from '../../utils/singleFlight';
import { plural } from './consoleParts';
import { TransferDrawer, useTransferDone } from './TransferDrawer';
import { PsychCaseloadDrawer, usePsychCaseloadDone } from './PsychCaseloadDrawer';
import UserAvatar from '../../components/UserAvatar';

/* The footer of the ISA's admin console: everything an administrator does
 * rather than reads, grouped under the queues it acts on.
 *
 *   Accounts  Add user · Reset a password · Transfer records · Move a psychologist's children
 *   System    Send test text · Assistant on/off · Agency details · Settings
 *
 * Four of them go to another page (Add user, Agency details,
 * Settings, and Reset a password once it has been told whose), and three finish
 * the job here:
 *  - Reset a password picks WHOSE, then hands over to Users (/users?reset=<id>),
 *    which asks the question and shows the one-time password. The temporary
 *    password is never on this screen.
 *  - Transfer records moves a social worker's active records to another, many at
 *    a time (POST /api/children/transfer/, children/transfer.py).
 *  - Send test text and Assistant on/off ask first (useConfirm), as Settings does
 *    for the same two things, call the same endpoints, and end with a dialog.
 *
 * It sits in the Needs-you-now card and is drawn whether or not the overview has
 * loaded: none of it needs the overview but the assistant's state, and a console
 * that failed to load is exactly when "Add user" and "Settings" are still wanted.
 */

const nameOf = (u) => u.fullname || u.username || u.email || '';

/* ------------------------- Reset a password: whose? ------------------------- */

// Who a password can be reset for: active accounts, and never the one signed in -
// the new password would end the ISA's own session mid-task. The server refuses
// every other status, so they are not offered.
function ResetPicker({ onClose }) {
  const navigate = useNavigate();
  const { user: me } = useAuth();
  const [people, setPeople] = useState(null); // null while loading
  const [failed, setFailed] = useState(false);
  const [q, setQ] = useState('');
  const searchBox = useRef(null);
  const list = useRef(null);

  const load = useCallback(() => {
    setPeople(null);
    setFailed(false);
    api.get('/users/')
      .then((r) => setPeople(r.data))
      .catch(() => { setPeople([]); setFailed(true); });
  }, []);
  useEffect(() => { load(); }, [load]);

  // The dialog puts the focus on its close button when it opens; this effect is
  // the parent's, so it runs after that and the cursor ends up where typing
  // starts.
  useEffect(() => { searchBox.current?.querySelector('input')?.focus(); }, []);

  const eligible = useMemo(
    () => (people || []).filter((u) => u.status === 'active' && u.id !== me?.id)
      .sort((a, b) => nameOf(a).localeCompare(nameOf(b))),
    [people, me],
  );
  const rows = useMemo(() => {
    const needle = q.trim().toLowerCase();
    if (!needle) return eligible;
    return eligible.filter((u) => [nameOf(u), u.email, u.role_name, roleLabel(u.role_name)]
      .some((v) => v && String(v).toLowerCase().includes(needle)));
  }, [eligible, q]);

  const pick = (u) => {
    navigate(`/users?reset=${u.id}`);
    onClose();
  };

  // The rows are ordinary buttons in the tab order; the arrow keys are the
  // shortcut between them and the search box.
  const buttons = () => Array.from(list.current?.querySelectorAll('button') || []);
  const toSearch = () => searchBox.current?.querySelector('input')?.focus();
  const onSearchKey = (e) => {
    if (e.key === 'ArrowDown' || e.key === 'Enter') {
      e.preventDefault();
      buttons()[0]?.focus();
    }
  };
  const onRowKey = (e, i) => {
    if (e.key === 'ArrowDown') { e.preventDefault(); buttons()[i + 1]?.focus(); }
    if (e.key === 'ArrowUp') { e.preventDefault(); if (i === 0) toSearch(); else buttons()[i - 1]?.focus(); }
  };

  return (
    <Modal
      open onClose={onClose} width={520} icon={<Icon name="key-round" size={19} />} tone="warning"
      title="Reset a password"
      subtitle="Pick the account. You are asked to confirm on the next screen."
      footer={<Button variant="ghost" onClick={onClose}>Cancel</Button>}
    >
      <div ref={searchBox}>
        <Input
          size="sm" value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={onSearchKey}
          aria-label="Search accounts" placeholder="Search name, email or role…" autoComplete="off"
          leading={<Icon name="search" size={16} />}
        />
      </div>
      <div aria-live="polite" style={{ fontWeight: 600, fontSize: 11.5, color: 'var(--text-muted)', marginTop: -4 }}>
        {people === null ? 'Loading the accounts…'
          : failed ? ''
            : `Showing ${rows.length} of ${eligible.length} active ${plural(eligible.length, 'account', 'accounts')}`}
      </div>
      {people === null ? (
        <div aria-hidden="true" style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          {[0, 1, 2, 3].map((i) => (
            <div key={i} style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
              <Skeleton width={28} height={28} radius="50%" />
              <div style={{ flex: 1, display: 'flex', flexDirection: 'column', gap: 5 }}>
                <Skeleton width="45%" height={11} />
                <Skeleton width="65%" height={9} />
              </div>
            </div>
          ))}
        </div>
      ) : failed ? (
        <Alert tone="danger" icon={<Icon name="wifi-off" size={18} />}>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 10, alignItems: 'flex-start' }}>
            <span>The accounts could not be loaded. Nothing has been changed.</span>
            <Button size="sm" variant="secondary" onClick={load} iconLeft={<Icon name="refresh-cw" size={15} />}>Try again</Button>
          </div>
        </Alert>
      ) : rows.length === 0 ? (
        <div style={{ fontSize: 13, lineHeight: 1.5, color: 'var(--text-muted)', padding: '6px 0' }}>
          {eligible.length === 0 ? 'There is no other active account to reset a password for.' : 'No account matches that. Try a name, an email or a role.'}
        </div>
      ) : (
        <ul
          ref={list} className="racco-scroll"
          style={{ listStyle: 'none', margin: 0, padding: 0, maxHeight: 'min(340px, 46vh)', overflowY: 'auto', border: '1px solid var(--border)', borderRadius: 'var(--radius-md)' }}
        >
          {rows.map((u, i) => (
            <li key={u.id} style={{ borderTop: i ? '1px solid var(--divider-row)' : 'none' }}>
              <button
                type="button" className="racco-pick-row" onClick={() => pick(u)} onKeyDown={(e) => onRowKey(e, i)}
                style={{ display: 'flex', alignItems: 'center', gap: 11, width: '100%', padding: '9px 12px', border: 'none', background: 'transparent', textAlign: 'left', cursor: 'pointer', fontFamily: 'var(--font-sans)' }}
              >
                <UserAvatar userId={u.id} name={nameOf(u)} size="sm" tone={ROLE_META[u.role_name]?.avatar || 'brand'} />
                <span style={{ flex: 1, minWidth: 0 }}>
                  <span style={{ display: 'block', fontWeight: 700, fontSize: 13, color: 'var(--text-strong)', overflowWrap: 'anywhere' }}>{nameOf(u)}</span>
                  <span className="racco-mono" style={{ display: 'block', fontSize: 11.5, color: 'var(--text-muted)', overflowWrap: 'anywhere' }}>{u.email}</span>
                </span>
                <span className="racco-pick-role" style={{ flex: 'none', fontWeight: 700, fontSize: 11.5, color: 'var(--text-muted)', textAlign: 'right' }}>{roleLabel(u.role_name)}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </Modal>
  );
}

/* ----------------------------------- footer ----------------------------------- */

export default function ConsoleActions({ narrow, assistant, onChanged }) {
  const navigate = useNavigate();
  const confirm = useConfirm();
  const notice = useNotice();
  const toast = useToast();
  const [panel, setPanel] = useState(null); // 'reset' | 'transfer' | null
  // /?do=transfer and /?do=caseload, with &from=<id> to pick the holder.
  const [from, setFrom] = useState(null);
  const openLinked = (name) => (q) => { setFrom(q.get('from')); setPanel(name); };
  useOpenFromLink('do', 'transfer', openLinked('transfer'), panel !== null, ['from']);
  useOpenFromLink('do', 'caseload', openLinked('caseload'), panel !== null, ['from']);
  const open = (name) => { setFrom(null); setPanel(name); };
  const [onceText, sendingText] = useSingleFlight();
  const [onceSwitch, switching] = useSingleFlight();

  // The assistant's own row in the overview says whether it is on. Until the
  // overview has answered it is not known, and the button says so.
  const known = !!assistant;
  const on = known && assistant.status !== 'off';

  const sendTestText = () => onceText(async () => {
    // One real text through the gateway, so it asks first. The key check beside
    // Text messages spends nothing.
    const yes = await confirm(smsTestConfirm());
    if (!yes) return;
    try {
      const answer = await testSmsDelivery();
      await notice({
        // With no gateway set up (the local copy) the server writes the text to
        // its log and still answers ok, so "sent" would say something untrue.
        title: !answer.ok ? 'The test text was not sent'
          : answer.provider === 'console' ? 'Test text written to the log' : 'Test text sent',
        description: answer.detail,
        icon: answer.ok ? undefined : 'alert-triangle',
        tone: answer.ok ? 'brand' : 'warning',
        details: [['Gateway', answer.provider], ['Sender', answer.sender], ['To', answer.recipient]],
      });
    } catch (err) {
      const said = err.response?.data?.detail;
      if (err.response?.status === 400 && said) {
        // No verified number of their own: the answer is where to add one.
        const go = await confirm({
          title: 'Add and verify your mobile number first',
          description: said,
          confirmLabel: 'Open my profile',
          cancelLabel: 'Not now',
          icon: 'smartphone',
        });
        if (go) navigate('/profile');
        return;
      }
      await notice({
        title: 'The test could not be run',
        description: said || (err.response ? `The server answered with an error (${err.response.status}).` : 'Could not reach the server.'),
        icon: 'alert-triangle',
        tone: 'warning',
      });
    }
  });

  const flipAssistant = () => onceSwitch(async () => {
    if (!known) {
      // The button is aria-disabled until the console has answered, but it still
      // takes the press: a reason in a title attribute is never seen by someone
      // on a keyboard or a phone. The toast is read out (ToastContext).
      toast.info('The console has not loaded, so it is not known whether the assistant is on. Press Try again above, then switch it.');
      return;
    }
    const next = !on;
    if (!(await confirm(assistantSwitchConfirm(next)))) return;
    try {
      await saveAssistantSettings({ enabled: next });
    } catch (err) {
      toast.error(err.response?.data?.detail || 'The assistant could not be switched. Nothing was changed.');
      return;
    }
    // The health row and this button read the same answer.
    onChanged();
    await notice({
      title: next ? 'The assistant is on' : 'The assistant is off',
      description: next
        ? 'The assistant is on for everyone in the agency.'
        : 'The assistant is off for everyone in the agency. Briefs, summaries, remark polishing and the chat panel stay off until it is turned on again.',
    });
  });

  // Called by the drawer once the server has moved the records: close it, then
  // the shared success path (TransferDrawer.jsx) reads the console again and
  // says what happened.
  const transferDone = useTransferDone(onChanged);
  const moved = async (done, fromName) => {
    setPanel(null);
    await transferDone(done, fromName);
  };

  const caseloadDone = usePsychCaseloadDone(onChanged);
  const asked = async (done) => {
    setPanel(null);
    await caseloadDone(done);
  };

  const groups = [
    {
      label: 'Accounts',
      items: [
        { key: 'add', label: 'Add user', icon: 'user-plus', run: () => navigate('/users?new=1') },
        { key: 'reset', label: 'Reset a password', icon: 'key-round', run: () => open('reset') },
        { key: 'transfer', label: 'Transfer records', icon: 'arrow-right-left', run: () => open('transfer') },
        { key: 'caseload', label: "Move a psychologist's children", icon: 'users', run: () => open('caseload') },
      ],
    },
    {
      label: 'System',
      items: [
        { key: 'text', label: 'Send test text', icon: 'message-square', busy: sendingText, run: sendTestText },
        {
          key: 'assistant', label: known ? `Assistant: ${on ? 'On' : 'Off'}` : 'Assistant on/off',
          icon: on ? 'toggle-right' : 'toggle-left', busy: switching, unsure: !known, run: flipAssistant,
          // The label says the state; the knob side and the colour say it two
          // other ways. Not `aria-pressed` as well: with a label that changes,
          // a screen reader would announce the state twice.
          tint: on ? 'var(--success-700)' : undefined,
          hint: known ? undefined : 'Reload the console to see whether the assistant is on.',
        },
        { key: 'agency', label: 'Agency details', icon: 'building-2', run: () => navigate('/settings?section=agency') },
        { key: 'settings', label: 'Settings', icon: 'settings', run: () => navigate('/settings') },
      ],
    },
  ];

  return (
    <>
      {/* One grid, so the label column is as wide as the longest label. The
          buttons are the outlined small ones the footer always had. A button
          that is working is aria-disabled, not disabled: a disabled button loses
          the keyboard focus, and whoever pressed Enter on it is left at the top
          of the page. */}
      <div style={{ padding: '11px 14px', background: 'var(--ink-25)', borderTop: '1px solid var(--divider)', display: 'grid', gridTemplateColumns: narrow ? 'minmax(0, 1fr)' : 'max-content minmax(0, 1fr)', columnGap: 14, rowGap: narrow ? 6 : 8, alignItems: 'start' }}>
        {groups.map((g, gi) => (
          <Fragment key={g.label}>
            {/* Level with the FIRST row of buttons (32px tall), not centred on the
                whole group: when the group wraps onto a second or third line the
                label stays with the line it names. */}
            <span className="racco-eyebrow" style={{ fontSize: 'var(--text-3xs)', marginTop: narrow && gi ? 4 : 0, ...(narrow ? null : { display: 'flex', alignItems: 'center', height: 32 }) }}>{g.label}</span>
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
              {g.items.map((a) => (
                <Button
                  key={a.key} size="sm" variant="secondary"
                  iconLeft={<Icon name={a.busy && a.key === 'text' ? 'refresh-cw' : a.icon} size={15} style={a.busy && a.key === 'text' ? { animation: 'racco-spin 0.8s linear infinite' } : a.tint ? { color: a.tint } : undefined} />}
                  onClick={a.busy ? undefined : a.run}
                  aria-disabled={a.busy || a.unsure || undefined} title={a.hint}
                  style={a.busy || a.unsure ? { cursor: 'default', opacity: 0.7 } : undefined}
                >
                  {a.label}
                </Button>
              ))}
            </div>
          </Fragment>
        ))}
      </div>
      {panel === 'reset' && <ResetPicker onClose={() => setPanel(null)} />}
      {panel === 'transfer' && <TransferDrawer initialFrom={from} onClose={() => setPanel(null)} onMoved={moved} />}
      {panel === 'caseload' && <PsychCaseloadDrawer initialFrom={from} onClose={() => setPanel(null)} onAsked={asked} />}
    </>
  );
}
