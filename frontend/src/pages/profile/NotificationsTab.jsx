import { useCallback, useEffect, useRef, useState } from 'react';
import { useToast } from '../../context/ToastContext';
import { useConfirm } from '../../context/ConfirmContext';
import { useAuth } from '../../context/AuthContext';
import { Card, Button, Input, FormField, Icon, Skeleton, Note, Switch } from '../../ui';
import { getMyPhone, requestPhoneCode, confirmPhoneCode, removeMyPhone } from '../../api/sms';
import { getMyEmailNotifications, saveMyEmailNotifications } from '../../api/email';
import HowYouSignIn from '../../components/auth/HowYouSignIn';
import { SettingsRow } from './shared';
import './notifications.css';

/* How you sign in, how NACC SYS reaches you: the mobile number for texts, and
 * which emails you get. Every role is offered whatever the server lists for it. */
export default function NotificationsTab() {
  const toast = useToast();
  const confirm = useConfirm();
  const { user } = useAuth();
  // Mobile number: 'idle' until they ask for a code, 'code' while a code is
  // outstanding. Kept separate from the links form — one is a text box, the
  // other is a two-step exchange with a handset.
  const [phone, setPhone] = useState(null);          // null until the server answers
  const [phoneInput, setPhoneInput] = useState('');
  const [phoneStage, setPhoneStage] = useState('idle');
  const [phoneCode, setPhoneCode] = useState('');
  const [phoneError, setPhoneError] = useState('');
  const [phoneBusy, setPhoneBusy] = useState(false);

  useEffect(() => {
    getMyPhone().then(setPhone).catch(() => setPhone({ phone: '', phone_verified: false }));
  }, []);

  const askForCode = async (e) => {
    e.preventDefault();
    if (!(await confirm({
      description: `A six-digit code will be texted to ${phoneInput}. Once it is confirmed, reminders are sent to that number.`,
      confirmLabel: 'Yes, send the code',
    }))) return;
    setPhoneBusy(true); setPhoneError('');
    try {
      const answer = await requestPhoneCode(phoneInput);
      if (answer.already_verified) {
        // Nothing was sent: this number is the one already confirmed.
        setPhoneStage('idle'); setPhoneInput('');
        toast.info(answer.detail);
        return;
      }
      setPhoneStage('code');
      // "unconfirmed": the gateway's answer was lost, so the code may still
      // arrive - the box for it opens either way.
      if (answer.unconfirmed) toast.info(answer.detail);
      else toast.success(answer.detail);
    } catch (err) {
      const body = err.response?.data;
      // The server's wording: it knows the difference between a landline and
      // a mistyped mobile, and between those and a gateway that refused.
      setPhoneError(body?.phone || body?.detail || 'Could not send the code.');
    } finally { setPhoneBusy(false); }
  };

  const confirmCode = async (e) => {
    e.preventDefault();
    setPhoneBusy(true); setPhoneError('');
    try {
      const data = await confirmPhoneCode(phoneCode);
      setPhone(data);
      setPhoneStage('idle'); setPhoneCode(''); setPhoneInput('');
      toast.success(data.detail);
    } catch (err) {
      setPhoneError(err.response?.data?.code || 'That code was not accepted.');
    } finally { setPhoneBusy(false); }
  };

  const dropPhone = async () => {
    if (!(await confirm({
      title: 'Remove your number?',
      description: 'Text notifications stop until a number is added and confirmed again. Are you sure you want to proceed?',
      confirmLabel: 'Remove the number', tone: 'warning',
    }))) return;
    setPhoneBusy(true); setPhoneError('');
    try {
      setPhone(await removeMyPhone());
      setPhoneStage('idle'); setPhoneInput(''); setPhoneCode('');
      toast.success('Number removed. Text notifications are off.');
    } catch { toast.error('Could not remove the number.'); }
    finally { setPhoneBusy(false); }
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 26 }}>
      <SettingsRow title="How you sign in"
                   description={user?.role_name === 'Administrator' ? 'Your password.' : 'An emailed code, and a password if you make one.'}>
        <HowYouSignIn />
      </SettingsRow>
      <SettingsRow title="Mobile number"
                   description="Text notifications go to a number you have confirmed with a code. Nothing is sent to one that is not confirmed.">
        {/* Text notifications. Separate card from the links because this
            one has consequences: a verified number starts receiving
            messages, and an unverified one silently receives nothing. The
            state has to be legible at a glance. */}
        <Card padding="20px">
          {phone === null ? (
            <div style={{ marginTop: 10 }}><Skeleton height={58} radius="var(--radius-md)" /></div>
          ) : phone.phone_verified && phoneStage === 'idle' ? (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 12, marginTop: 8 }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                <span style={{ display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
                               width: 34, height: 34, flex: 'none', borderRadius: 'var(--radius-sm)',
                               background: 'var(--success-50)', color: 'var(--success-600)' }}>
                  <Icon name="badge-check" size={17} />
                </span>
                <div style={{ minWidth: 0 }}>
                  <div className="racco-mono" style={{ fontSize: 14.5, fontWeight: 700, color: 'var(--text-strong)' }}>
                    {phone.phone_display || phone.phone}
                  </div>
                  <div style={{ fontSize: 12, color: 'var(--success-600)', fontWeight: 700 }}>
                    Verified — text notifications are on
                  </div>
                </div>
              </div>
              <div style={{ display: 'flex', gap: 9, flexWrap: 'wrap' }}>
                <Button type="button" variant="secondary" size="sm" disabled={phoneBusy}
                        onClick={() => { setPhoneStage('edit'); setPhoneInput(''); setPhoneError(''); }}
                        iconLeft={<Icon name="pencil" size={15} />}>Change</Button>
                <Button type="button" variant="ghost" size="sm" disabled={phoneBusy}
                        onClick={dropPhone} style={{ color: 'var(--red-600)' }}
                        iconLeft={<Icon name="trash-2" size={15} />}>Turn off</Button>
              </div>
            </div>
          ) : phoneStage === 'code' ? (
            <form onSubmit={confirmCode} style={{ display: 'flex', flexDirection: 'column', gap: 12, marginTop: 8 }}>
              <FormField label="Code from the text message" error={phoneError}>
                <Input value={phoneCode} onChange={(e) => { setPhoneCode(e.target.value); setPhoneError(''); }}
                       placeholder="123456" inputMode="numeric" autoComplete="one-time-code"
                       invalid={!!phoneError} disabled={phoneBusy}
                       leading={<Icon name="message-square" size={16} />} />
              </FormField>
              <div style={{ display: 'flex', gap: 9, flexWrap: 'wrap' }}>
                <Button type="submit" variant="primary" size="sm" disabled={phoneBusy || !phoneCode.trim()}
                        iconLeft={<Icon name="check" size={15} />}>
                  {phoneBusy ? 'Checking…' : 'Verify'}
                </Button>
                <Button type="button" variant="ghost" size="sm" disabled={phoneBusy}
                        onClick={() => { setPhoneStage('idle'); setPhoneCode(''); setPhoneError(''); }}>
                  Cancel
                </Button>
              </div>
            </form>
          ) : (
            <form onSubmit={askForCode} style={{ display: 'flex', flexDirection: 'column', gap: 12, marginTop: 8 }}>
              <FormField label="Mobile number" error={phoneError}
                         hint="We text a code to check it is yours before anything else is sent.">
                <Input value={phoneInput} onChange={(e) => { setPhoneInput(e.target.value); setPhoneError(''); }}
                       placeholder="0917 123 4567" inputMode="tel" autoComplete="tel"
                       invalid={!!phoneError} disabled={phoneBusy}
                       leading={<Icon name="phone" size={16} />} />
              </FormField>
              <div style={{ display: 'flex', gap: 9, flexWrap: 'wrap' }}>
                <Button type="submit" variant="primary" size="sm"
                        disabled={phoneBusy || !phoneInput.trim()}
                        iconLeft={<Icon name="send" size={15} />}>
                  {phoneBusy ? 'Sending…' : 'Send me a code'}
                </Button>
                {phoneStage === 'edit' && (
                  <Button type="button" variant="ghost" size="sm" disabled={phoneBusy}
                          onClick={() => { setPhoneStage('idle'); setPhoneError(''); }}>Cancel</Button>
                )}
              </div>
            </form>
          )}
          <div style={{ fontSize: 12, lineHeight: 1.55, color: 'var(--text-faint)', marginTop: 13 }}>
            Used for a new case assignment, a temporary password notice, and a
            reminder of the next day&rsquo;s sessions. Messages never contain a
            child&rsquo;s name, case details, or your password — they tell you
            to sign in.
          </div>
        </Card>
      </SettingsRow>
      <EmailRow />
    </div>
  );
}

/* The email switches get their own row, but only once the server says there is
 * something to switch: an empty list renders nothing at all, not an empty row
 * with a title and nothing beside it. */
function EmailRow() {
  const [any, setAny] = useState(true);
  const onEmpty = useCallback(() => setAny(false), []);
  return any ? (
    <SettingsRow title="Email notifications"
                 description="Choose which emails you receive. Each one tells you to sign in; none carries a child's name.">
      <EmailNotificationsCard onEmpty={onEmpty} />
    </SettingsRow>
  ) : null;
}

/* Which emails NACC SYS may send you, one switch each.
 *
 * The list, the wording and the on/off state all come from the server
 * (GET /auth/me/email-notifications/): the kinds depend on the role, and a key
 * is stored against the account. Each switch saves as it is flipped, sending
 * only its own key, one request at a time so two quick flips cannot overtake
 * each other. A save that fails puts the switch back and says so.
 *
 * It renders nothing when there is nothing to switch: an empty list, or a
 * server that has no such endpoint yet (an older release still serving during
 * a deploy), where a card that could only fail would be worse than no card.
 */
const NO_EMAIL_KINDS = { address: '', sending: true, kinds: [] };
// Switch draws its track 44px wide and puts 10px between it and the label, so
// a description indented by both lines up under the label's first letter.
const SWITCH_INDENT = 44 + 10;

// Headings for the switches. A key the page does not know yet goes under Other,
// so a new kind still shows.
const GROUPS = [
  ['Case requests', ['case_request', 'request_withdrawn']],
  ['Psychologist answers', ['case_accepted', 'case_declined']],
  ['My records', ['records_transferred', 'case_taken_over', 'case_closed', 'case_reopened', 'report_filed']],
  ['Sessions', ['my_calendar', 'session_unmarked', 'session_no_show', 'child_sessions',
    'child_session_unmarked', 'child_no_show', 'sessions_tomorrow']],
  ['New accounts', ['psychologist_to_verify', 'new_account']],
  ['Records', ['declined_unheld', 'weekly_unheld', 'isa_transfer']],
];

const grouped = (kinds) => {
  const known = new Set(GROUPS.flatMap(([, keys]) => keys));
  return [...GROUPS.map(([title, keys]) => [title, kinds.filter((k) => keys.includes(k.key))]),
    ['Other', kinds.filter((k) => !known.has(k.key))]].filter(([, list]) => list.length);
};

function EmailNotificationsCard({ onEmpty }) {
  const toast = useToast();
  const [mail, setMail] = useState(null);           // null until the server answers
  const [loadFailed, setLoadFailed] = useState(false);
  const [error, setError] = useState('');
  const queue = useRef(Promise.resolve());
  const saved = useRef({});        // key -> on/off as the server holds it
  const waiting = useRef({});      // key -> writes not answered yet
  const lastToast = useRef(null);

  const load = useCallback(() => {
    setLoadFailed(false);
    getMyEmailNotifications()
      .then((data) => {
        saved.current = Object.fromEntries((data.kinds || []).map((k) => [k.key, k.enabled]));
        setMail(data);
      })
      .catch((err) => {
        if (err.response?.status === 404) setMail(NO_EMAIL_KINDS);
        else setLoadFailed(true);
      });
  }, []);

  useEffect(() => { load(); }, [load]);
  // An Undo pressed after leaving would change the choice behind the next page's
  // switches, so it goes when the card does.
  const here = useRef(true);
  useEffect(() => {
    here.current = true;
    return () => { here.current = false; if (lastToast.current) toast.dismiss(lastToast.current); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const kinds = mail?.kinds;
  const nothingToSwitch = !!mail && !kinds?.length;
  useEffect(() => { if (nothingToSwitch) onEmpty?.(); }, [nothingToSwitch, onEmpty]);
  if (nothingToSwitch) return null;

  const show = (key, on) => setMail((m) => ({
    ...m, kinds: m.kinds.map((k) => (k.key === key ? { ...k, enabled: on } : k)),
  }));

  const flip = (kind, on, { undo = false } = {}) => {
    const { key, label } = kind;
    setError('');
    show(key, on);
    waiting.current[key] = (waiting.current[key] || 0) + 1;
    queue.current = queue.current.then(async () => {
      try {
        await saveMyEmailNotifications({ [key]: on });
        saved.current[key] = on;
        // Only the latest change keeps its Undo.
        if (lastToast.current) toast.dismiss(lastToast.current);
        lastToast.current = toast.success(
          <span>
            {label}: emails {on ? 'on' : 'off'}.{' '}
            {!undo && here.current && (
              <button type="button" className="racco-toast-undo" onClick={() => flip(kind, !on, { undo: true })}>
                Undo
              </button>
            )}
          </span>,
        );
      } catch (err) {
        const body = err.response?.data;
        const why = body?.enabled || body?.detail || 'Please try again.';
        const message = `"${label}" was not saved. ${why}`;
        setError(message);
        toast.error(message);
      } finally {
        waiting.current[key] -= 1;
        // A later flip of the same switch decides; otherwise show what is stored.
        if (!waiting.current[key]) show(key, saved.current[key]);
      }
    });
  };

  return (
    <Card padding="20px">
      {loadFailed ? (
        <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap', marginTop: 8 }}>
          <span role="alert" style={{ fontSize: 13, color: 'var(--text-muted)' }}>
            Could not load your email choices.
          </span>
          <Button type="button" variant="secondary" size="sm" onClick={load}
                  iconLeft={<Icon name="rotate-ccw" size={15} />}>Try again</Button>
        </div>
      ) : mail === null ? (
        <div style={{ marginTop: 10 }}><Skeleton height={58} radius="var(--radius-md)" /></div>
      ) : (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 12, marginTop: 8 }}>
          {mail.address && (
            <div style={{ fontSize: 13.5, color: 'var(--text-body)', overflowWrap: 'anywhere' }}>
              Sent to{' '}
              <span className="racco-mono" style={{ fontWeight: 700, color: 'var(--text-strong)' }}>
                {mail.address}
              </span>
              . Each change is saved as you make it.
            </div>
          )}
          {!mail.sending && (
            <Note icon="info" style={{ borderRadius: 'var(--radius-md)' }}>
              This copy of the system has no mail service set up, so no email is
              sent yet. Your choices are kept for when it is.
            </Note>
          )}
          {error && (
            <div role="alert" style={{ fontSize: 12.5, fontWeight: 600, color: 'var(--red-700)' }}>
              {error}
            </div>
          )}
          <div className="racco-mail-groups">
            {grouped(kinds).map(([title, list]) => (
              <section key={title} aria-label={title}>
                <h3 className="racco-mail-title">{title}</h3>
                {/* Each description is tied to its switch with aria-describedby,
                    so tabbing through the switches reads it out: the one on the
                    calendar switch says that turning it off also stops updates. */}
                <ul style={{ listStyle: 'none', margin: 0, padding: 0 }}>
                  {list.map((kind) => (
                    <li key={kind.key} className="racco-mail-item">
                      <Switch checked={kind.enabled} label={kind.label}
                              describedBy={`email-note-${kind.key}`}
                              onChange={(on) => flip(kind, on)} />
                      <div id={`email-note-${kind.key}`}
                           style={{ fontSize: 12, lineHeight: 1.55, color: 'var(--text-faint)',
                                    marginTop: 3, paddingLeft: SWITCH_INDENT }}>
                        {kind.description}
                      </div>
                    </li>
                  ))}
                </ul>
              </section>
            ))}
          </div>
        </div>
      )}
      <div style={{ fontSize: 12, lineHeight: 1.55, color: 'var(--text-faint)', marginTop: 13 }}>
        Emails never contain a child&rsquo;s name or case details &mdash; they
        tell you to sign in.
      </div>
    </Card>
  );
}
