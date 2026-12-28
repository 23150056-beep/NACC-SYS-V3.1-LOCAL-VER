import { useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { useAuth } from '../../context/AuthContext';
import { Card, Icon, Skeleton, EmptyState, hoverLift } from '../../ui';
import { eventText, eventDestination } from '../../utils/activity';
import { exactDate, timeAgo } from '../../utils/time';
import api, { getShared } from '../../api/client';
import { useChildren } from '../../context/ChildrenContext';
import { StatTile } from './shared';
import IntroCard from './IntroCard';

/* What you have been doing: three counts, the recent activity, and the facts of
 * the account. Everything here is real and already scoped by the server per
 * role (see the note in MyProfile.jsx). Not mounted for the ISA or the Officer, whose data
 * would be the whole agency's. */
export default function OverviewTab() {
  const { user } = useAuth();
  const role = user?.role_name;
  const isPsych = role === 'Psychologist';
  const { children: allChildren, loaded: childrenLoaded, revalidate: revalidateChildren } = useChildren();
  // null until the first answer, as before; the server's plain list leaves closed cases out.
  const [childrenFailed, setChildrenFailed] = useState(false);
  const children = useMemo(
    () => (childrenLoaded ? allChildren.filter((c) => c.status !== 'inactive') : (childrenFailed ? [] : null)),
    [childrenLoaded, childrenFailed, allChildren]);
  const [appointments, setAppointments] = useState(null);
  const [activity, setActivity] = useState(null);

  useEffect(() => {
    // Each fails independently: a psychologist with no caseload yet should
    // still get their activity, and vice versa.
    revalidateChildren().catch(() => setChildrenFailed(true));
    api.get('/appointments/').then((r) => setAppointments(r.data)).catch(() => setAppointments([]));
    getShared('/activity/').then((r) => setActivity(r.data)).catch(() => setActivity([]));
  }, [revalidateChildren]);

  const stats = useMemo(() => {
    if (children === null || appointments === null) return null;
    const active = children.filter((c) => c.status === 'active');
    const now = new Date();
    const weekEnd = new Date(now); weekEnd.setDate(now.getDate() + 7);
    const upcoming = appointments.filter((a) => {
      const at = new Date(a.scheduled_at || a.start || a.date);
      return a.status !== 'cancelled' && at >= now && at <= weekEnd;
    });
    const done = appointments.filter((a) => a.status === 'completed');
    return { active: active.length, upcoming: upcoming.length, done: done.length };
  }, [children, appointments]);

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 18 }}>
      <div>
          <div className="racco-eyebrow racco-on-wall" style={{ marginBottom: 10 }}>At a glance</div>
          <div className="racco-profile-stats">
            {stats === null ? (
              [0, 1, 2].map((i) => <Skeleton key={i} height={96} radius="var(--radius-lg)" />)
            ) : (
              <>
                <StatTile icon="folder-heart" tone="brand" value={stats.active}
                          label={isPsych ? 'Children assigned to you' : 'Active records'}
                          hint={isPsych ? 'Open cases you are responsible for' : 'Cases you can work on'} />
                <StatTile icon="calendar-clock" tone="amber" value={stats.upcoming}
                          label="Sessions in the next 7 days"
                          hint={isPsych ? 'Booked with you' : 'Across the office'} />
                <StatTile icon="check" tone="success" value={stats.done}
                          label="Sessions completed"
                          hint={isPsych ? 'Marked complete by you' : 'Marked complete'} />
              </>
            )}
          </div>
        </div>

      <div className="racco-overview-grid">
          <Card eyebrow="Your account" title="Recent activity" padding="0">
            {activity === null && (
              <div style={{ padding: 20, display: 'flex', flexDirection: 'column', gap: 12 }}>
                {[0, 1, 2, 3].map((i) => <Skeleton key={i} height={16} />)}
              </div>
            )}
            {activity !== null && activity.length === 0 && (
              <EmptyState
                icon={<Icon name="history" size={24} />}
                title="Nothing yet"
                description={isPsych
                  ? 'Assignments and updates on your cases will appear here.'
                  : 'Records you add or edit will appear here.'}
              />
            )}
            {activity !== null && activity.length > 0 && (
              <ul style={{ listStyle: 'none', margin: 0, padding: 0 }}>
                {activity.slice(0, 12).map((e) => (
                  <li key={e.id} style={{ borderTop: '1px solid var(--divider-row)' }}>
                    <Link
                      to={eventDestination(e, role)}
                      {...hoverLift({ lift: 0 })}
                      style={{ display: 'flex', gap: 12, padding: '13px 20px',
                               textDecoration: 'none', color: 'inherit', alignItems: 'flex-start' }}
                    >
                      <span style={{ display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
                                     width: 30, height: 30, flex: 'none', marginTop: 1,
                                     borderRadius: 'var(--radius-sm)',
                                     background: 'var(--ink-50)', color: 'var(--text-muted)' }}>
                        <Icon name={e.action === 'created' ? 'plus'
                          : e.action === 'archived' ? 'archive'
                            : e.action === 'login' ? 'log-in' : 'pencil'} size={14} />
                      </span>
                      <span style={{ flex: 1, minWidth: 0 }}>
                        <span style={{ display: 'block', fontSize: 13.5, fontWeight: 600,
                                       color: 'var(--text-strong)', overflowWrap: 'anywhere' }}>
                          {eventText(e)}
                        </span>
                        <span style={{ display: 'block', fontSize: 11.5, color: 'var(--text-faint)', marginTop: 2 }}
                              title={exactDate(e.created_at)}>
                          {e.actor_label} · {timeAgo(e.created_at)}
                        </span>
                      </span>
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        <IntroCard user={user} />
      </div>
    </div>
  );
}
