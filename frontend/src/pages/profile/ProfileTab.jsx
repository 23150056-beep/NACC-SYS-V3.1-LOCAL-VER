import { useEffect, useMemo, useState } from 'react';
import { SEES_EVERY_RECORD } from '../../config/roles';
import { useAuth } from '../../context/AuthContext';
import { useToast } from '../../context/ToastContext';
import { useConfirm } from '../../context/ConfirmContext';
import { Card, Button, Input, FormField, Icon, Skeleton } from '../../ui';
import api from '../../api/client';
import UserAvatar from '../../components/UserAvatar';
import { SettingsRow } from './shared';
import IntroCard from './IntroCard';

const LINKS_EMPTY = { facebook: '', twitter: '', instagram: '' };
const EMPTY = LINKS_EMPTY;

// Short enough not to truncate in a 300px field. The note under the form is
// where "or just your username" is said, once, rather than three times.
const FIELDS = [
  ['facebook', 'Facebook', 'facebook', 'facebook.com/your.name'],
  ['twitter', 'X (Twitter)', 'twitter', 'x.com/yourhandle'],
  ['instagram', 'Instagram', 'instagram', 'instagram.com/yourhandle'],
];

/* What belongs to you and is written by you: your picture and the links on your
 * profile. There is no PRC license field: it was removed from the system. */
export default function ProfileTab({ onEditPhoto }) {
  const { user } = useAuth();
  const toast = useToast();
  const confirm = useConfirm();
  const role = user?.role_name;
  // The ISA and the RACC Officer have no Overview, so the account facts live here.
  const seesAll = SEES_EVERY_RECORD.includes(role);

  const [form, setForm] = useState(EMPTY);
  const [saved, setSaved] = useState(null);   // null until the server answers
  const [fieldErrors, setFieldErrors] = useState({});
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api.get('/auth/me/profile/')
      .then((r) => {
        const next = { ...EMPTY, ...r.data };
        setForm(next);
        setSaved(next);
      })
      // An account that has never saved still gets a row back, so a failure
      // here is the network rather than a missing profile. Show the empty
      // form; the save will report properly if it is still down.
      .catch(() => setSaved(EMPTY));
  }, []);

  const dirty = useMemo(
    () => !!saved && FIELDS.some(([k]) => (form[k] || '') !== (saved[k] || '')),
    [form, saved]);
  const hasLinks = useMemo(
    () => !!saved && FIELDS.some(([k]) => (saved[k] || '').trim()), [saved]);


  const write = async (payload, message) => {
    setBusy(true);
    setFieldErrors({});
    try {
      const { data } = await api.patch('/auth/me/profile/', payload);
      // Take back only what was sent.
      const taken = Object.fromEntries(Object.keys(payload).map((k) => [k, data[k] ?? '']));
      setForm((f) => ({ ...f, ...taken }));
      setSaved((s) => ({ ...s, ...taken }));
      toast.success(message);
    } catch (err) {
      const body = err.response?.data;
      if (body && typeof body === 'object' && !body.detail) {
        // The server rejected a value — "that looks like a link to a post"
        // and so on. Its wording is better than anything guessed at here.
        const mapped = {};
        Object.entries(body).forEach(([k, v]) => {
          mapped[k] = Array.isArray(v) ? v.join(' ') : String(v);
        });
        setFieldErrors(mapped);
      } else {
        toast.error(body?.detail || 'Could not save. Please try again.');
      }
    } finally {
      setBusy(false);
    }
  };

  const save = async (e) => {
    e.preventDefault();
    if (!(await confirm({ description: 'This saves the links on your profile.', confirmLabel: 'Yes, save the links' }))) return;
    write(Object.fromEntries(FIELDS.map(([k]) => [k, form[k]])), 'Links saved.');
  };
  const clear = async () => {
    if (!(await confirm({
      title: 'Remove all your links?', tone: 'warning', confirmLabel: 'Remove them',
      description: 'Every link on your profile is cleared. Are you sure you want to proceed?',
    }))) return;
    write(LINKS_EMPTY, 'Links removed.');
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 26 }}>
      <SettingsRow title="Profile picture"
                   description="Shown beside your name across NACC SYS: colleagues see it on the calendar, in records and in the user list. Any size of photo works: you crop it to a square before it is saved.">
        <Card padding="20px">
          <div style={{ display: 'flex', alignItems: 'center', gap: 18, flexWrap: 'wrap' }}>
            <UserAvatar user={user} size={96} tone="brand" />
            <div style={{ display: 'flex', flexDirection: 'column', gap: 9, alignItems: 'flex-start' }}>
              <Button type="button" variant="secondary" size="sm" onClick={onEditPhoto}
                      iconLeft={<Icon name="camera" size={15} />}>
                {user?.photo_version ? 'Change photo' : 'Add a photo'}
              </Button>
              <span style={{ fontSize: 12, lineHeight: 1.5, color: 'var(--text-faint)' }}>
                JPEG, PNG or WebP, any size.
              </span>
            </div>
          </div>
        </Card>
      </SettingsRow>

      {seesAll && (
        <SettingsRow title="Account" description="How you sign in and when. Set by the system, not editable here.">
          <IntroCard user={user} />
        </SettingsRow>
      )}

      <SettingsRow title="Links"
                   description="Optional. Where colleagues can find you; only you can see them.">
          <Card padding="20px">
            {saved === null ? (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 16, marginTop: 10 }}>
                {[0, 1, 2].map((i) => <Skeleton key={i} height={58} radius="var(--radius-md)" />)}
              </div>
            ) : (
              <form onSubmit={save} style={{ display: 'flex', flexDirection: 'column', gap: 13, marginTop: 6 }}>
                {FIELDS.map(([key, label, icon, placeholder]) => (
                  <FormField key={key} label={label} error={fieldErrors[key]}>
                    <Input
                      value={form[key]} placeholder={placeholder} disabled={busy}
                      invalid={!!fieldErrors[key]}
                      leading={<Icon name={icon} size={16} />}
                      onChange={(e) => {
                        setForm({ ...form, [key]: e.target.value });
                        setFieldErrors((fe) => ({ ...fe, [key]: undefined }));
                      }}
                    />
                  </FormField>
                ))}
                <div style={{ display: 'flex', alignItems: 'center', gap: 9, flexWrap: 'wrap' }}>
                  <Button type="submit" variant="primary" size="sm" disabled={!dirty || busy}
                          iconLeft={<Icon name="save" size={15} />}>
                    {busy ? 'Saving…' : dirty ? 'Save' : 'Saved'}
                  </Button>
                  {hasLinks && (
                    <Button type="button" variant="ghost" size="sm" onClick={clear} disabled={busy}
                            style={{ color: 'var(--red-600)' }}
                            iconLeft={<Icon name="trash-2" size={15} />}>
                      Remove
                    </Button>
                  )}
                </div>
              </form>
            )}
            <div style={{ fontSize: 12, lineHeight: 1.55, color: 'var(--text-faint)', marginTop: 13 }}>
              Optional, and only you can see them. Paste the link to your
              profile or just your username — either works. Remove takes them
              off your account for good.
            </div>
          </Card>
      </SettingsRow>
    </div>
  );
}
