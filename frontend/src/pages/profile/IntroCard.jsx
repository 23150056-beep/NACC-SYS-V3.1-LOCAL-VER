import { Card, RoleAccessPanel } from '../../ui';
import { exactDate, shortDate, timeAgo } from '../../utils/time';
import { Fact } from './shared';
import { signInOf } from '../users/accountTiles';

const SIGN_IN_WORDS = {
  password: 'Your password',
  both: 'A 6-digit code emailed to this address, or your password',
  code: 'A 6-digit code emailed to this address',
};

/* Who the account is and how it signs in. Read-only: the name, email and role
 * are set by an administrator. For Staff and Psychologists it sits on the
 * Overview; the ISA has no Overview, so it sits on their Profile tab. */
export default function IntroCard({ user }) {
  const role = user?.role_name;
  return (
    <Card eyebrow="Account" title="Intro" padding="20px">
      <div style={{ display: 'flex', flexDirection: 'column', gap: 14, marginTop: 4 }}>
        <Fact icon="mail" label="Email" mono>{user?.email}</Fact>
        <Fact icon="phone" label="Contact number">{user?.contact_details}</Fact>
        <Fact icon={user && signInOf(user) === 'code' ? 'mail' : 'key-round'} label="Signs in with">
          {user && SIGN_IN_WORDS[signInOf(user)]}
          {user?.google_linked && (
            <span style={{ display: 'block', fontSize: 12, color: 'var(--text-muted)' }}>
              A Google account is linked. The sign-in page has no Google button.
            </span>
          )}
        </Fact>
        <Fact icon="clock" label="Last sign-in">
          {user?.last_login
            ? <span title={exactDate(user.last_login)}>{timeAgo(user.last_login)}</span>
            : null}
        </Fact>
        <Fact icon="history" label="Member since">
          {user?.created_at ? shortDate(user.created_at) : null}
        </Fact>
      </div>
      {role && (
        <div style={{ marginTop: 16 }}>
          <RoleAccessPanel to={role} />
        </div>
      )}
      <div style={{ fontSize: 12, lineHeight: 1.55, color: 'var(--text-faint)', marginTop: 12 }}>
        Your name, email and role are set by an administrator. Ask them if
        any of this is wrong.
      </div>
    </Card>
  );
}
