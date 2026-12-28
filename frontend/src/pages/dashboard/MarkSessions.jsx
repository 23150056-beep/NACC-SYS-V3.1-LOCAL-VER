import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import api from '../../api/client';
import { useAuth } from '../../context/AuthContext';
import { useCensus } from '../../context/CensusContext';
import { useNotice } from '../../context/ConfirmContext';
import { useToast } from '../../context/ToastContext';
import { Icon, IconChip } from '../../ui';
import { agencyToday, weekdayDateTime } from '../../utils/time';
import { PURPOSE_LABEL, caseRef, initialsOf, scheduleName } from '../../utils/child';
import useOutcomeConfirm from '../schedule/OutcomeConfirm';
import { canRecordOutcome, isUnmarked } from '../schedule/scheduleHelpers';
import { cardStyle } from './consoleParts';

const PREVIEW = 3;

/* A psychologist's own sessions that have ended and nobody marked, by the
 * Calendar's rule, so its To mark tab counts the same ones. Held or Missed asks
 * the same question the Calendar's card does, through the same confirmation. */
export default function MarkSessions() {
  const { user } = useAuth();
  const { stats, loaded, failed } = useCensus();
  const navigate = useNavigate();
  const notice = useNotice();
  const toast = useToast();
  const [rows, setRows] = useState([]);
  const [unread, setUnread] = useState(false);
  const [all, setAll] = useState(false);
  const seq = useRef(0);
  const held = useRef(null);
  const heading = useRef(null);
  // The row that was pressed goes once its session is marked, and the focus
  // with it: it moves to the card's heading, or the greeting after the last one.
  const acted = useRef(false);
  const catchFocus = useCallback(() => {
    if (!acted.current || document.activeElement !== document.body) return;
    acted.current = false;
    (heading.current || document.querySelector('.dash-head h1'))?.focus({ preventScroll: !!heading.current });
  }, []);
  useEffect(() => { catchFocus(); }, [rows, catchFocus]);

  const load = useCallback(() => {
    const mine = ++seq.current;
    return api.get(`/appointments/?to=${agencyToday()}`)
      .then((r) => {
        if (mine !== seq.current) return;
        const now = new Date();
        setUnread(false);
        setRows(r.data
          .filter((a) => isUnmarked(a, now) && canRecordOutcome(a, user, user?.role_name))
          .sort((a, b) => new Date(b.start) - new Date(a.start)));
      })
      .catch(() => { if (mine === seq.current) setUnread(true); });
  }, [user]);
  // The list is long, so it is read again only when the refreshed figures say
  // the unmarked sessions changed, not at every refresh.
  const changed = useMemo(() => JSON.stringify([
    (stats.care_gaps || []).filter((g) => g.type === 'session_unmarked').map((g) => [g.child_id, g.message]),
    (stats.today_schedule || []).map((a) => [a.id, a.status, a.time]),
  ]), [stats.care_gaps, stats.today_schedule]);
  const ready = loaded || failed;
  useEffect(() => { if (ready) load(); }, [load, ready, changed]);

  const offerNext = async () => {
    const a = held.current;
    held.current = null;
    if (!a) return;
    if (!['session', 'follow_up'].includes(a.purpose) || a.name_hidden) return;
    const choice = await notice({
      title: 'Marked as held',
      description: `Would you like to book the next session for ${scheduleName(a)}?`,
      confirmLabel: 'Not now',
      actions: [{ value: 'book', label: 'Book the next session' }],
    });
    if (choice === 'book') navigate(`/schedule?book=1&child=${a.child}&purpose=follow_up${a.pre_assessment ? `&pre_assessment=${a.pre_assessment}` : ''}`);
    else setTimeout(catchFocus);
  };

  const outcome = useOutcomeConfirm({
    load,
    onDone: offerNext,
    // Called only when the server recorded it.
    tellIfNoText: (answer) => {
      acted.current = true;
      if (answer?.status === 'completed') held.current = answer;
      if (answer?.custodian_text === 'limit') {
        toast.warning(`No text was sent to the custodian: ${answer.custodian_text_detail || 'a limit on texts was reached.'} Phone them instead.`);
      }
    },
  });

  // Showing nothing would read as nothing to mark.
  if (rows.length === 0 && unread) {
    return (
      <div role="status" className="racco-glass" style={{ ...cardStyle, padding: '11px 14px', display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
        <span style={{ flex: 1, minWidth: 200 }}>Could not check for sessions to mark.</span>
        <button type="button" className="dash-btn racco-btn" onClick={load}>Try again</button>
        {outcome.dialog}
      </div>
    );
  }
  if (rows.length === 0) return outcome.dialog || null;
  const shown = all ? rows : rows.slice(0, PREVIEW);
  return (
    <div className="racco-glass" style={{ ...cardStyle, border: '1px solid var(--warning-100)' }}>
      <div style={{ padding: '11px 14px', display: 'flex', alignItems: 'center', gap: 10, borderBottom: '1px solid var(--divider)', background: 'var(--warning-50)' }}>
        <IconChip icon="clipboard-check" tone="warning" />
        <h2 ref={heading} tabIndex={-1} style={{ flex: 1, fontFamily: 'var(--font-sans)', fontWeight: 800, fontSize: 15, color: 'var(--text-strong)' }}>
          {rows.length} {rows.length === 1 ? 'session' : 'sessions'} to mark
        </h2>
        {rows.length > PREVIEW && (
          <button type="button" className="dash-btn racco-btn" onClick={() => setAll((v) => !v)} aria-expanded={all}>
            {all ? 'Show fewer' : `Show all ${rows.length}`}
          </button>
        )}
      </div>
      <div className="dash-list">
        {shown.map((a) => {
          const when = weekdayDateTime(a.start);
          return (
            <div key={a.id} className="dash-row">
              <span className="dash-avatar" aria-hidden="true">{initialsOf(scheduleName(a))}</span>
              <div className="dash-main">
                <button type="button" className="dash-name racco-btn" onClick={() => navigate(`/schedule?appointment=${a.id}`)}>
                  {scheduleName(a)} <span className="dash-ref">{caseRef(a.child)}</span>
                </button>
                <div className="dash-line">{when} · {PURPOSE_LABEL[a.purpose] || a.purpose}</div>
              </div>
              <div className="dash-buttons" role="group" aria-label={`Was the session with ${scheduleName(a)} on ${when} held?`}>
                <button type="button" className="dash-btn is-primary racco-btn" onClick={() => outcome.ask(a, 'complete')}>
                  <Icon name="check" size={14} />Held
                </button>
                <button type="button" className="dash-btn racco-btn" onClick={() => outcome.ask(a, 'no_show')}>Missed</button>
              </div>
            </div>
          );
        })}
      </div>
      {outcome.dialog}
    </div>
  );
}
