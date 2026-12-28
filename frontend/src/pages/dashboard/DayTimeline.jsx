import { agencyParts } from '../../utils/time';
import { initialsOf } from '../../utils/child';

const hourLabel = (h) => `${h % 12 || 12} ${h < 12 ? 'AM' : 'PM'}`;

/* The day as a line with a mark for now. A picture only: the list under it
 * says the same and is what can be pressed, so it is hidden from screen
 * readers. Sessions at the same time stack into rows. */
export default function DayTimeline({ sessions, now }) {
  const p = agencyParts(now);
  const nowMin = p.hour * 60 + p.minute;
  const from = Math.min(8, ...sessions.map((s) => Math.floor(s.start_min / 60)));
  const to = Math.max(18, ...sessions.map((s) => Math.ceil(s.end_min / 60)));
  const pos = (min) => ((min - from * 60) / ((to - from) * 60)) * 100;
  const lanes = [];
  const placed = sessions.map((s) => {
    let lane = lanes.findIndex((end) => end <= s.start_min);
    if (lane < 0) lane = lanes.length;
    lanes[lane] = s.end_min;
    return { ...s, lane };
  });
  const marks = [];
  for (let h = from; h <= to; h += 2) marks.push(h);
  return (
    <div className="dash-timeline" aria-hidden="true">
      <div className="dash-timeline-track" style={{ height: lanes.length * 24 }}>
        {placed.map((s) => (
          <span
            key={s.id} className={`dash-block is-${s.state}`}
            style={{ left: `${pos(s.start_min)}%`, width: `${pos(s.end_min) - pos(s.start_min)}%`, top: s.lane * 24 }}
          >
            {s.child_name ? initialsOf(s.child_name) : '#'}
          </span>
        ))}
        {nowMin >= from * 60 && nowMin <= to * 60 && (
          <span className="dash-now" style={{ left: `${pos(nowMin)}%` }} />
        )}
      </div>
      <div className="dash-timeline-axis">
        {marks.map((h) => (
          <span key={h} style={{ left: `${pos(h * 60)}%` }}
                className={h === from ? 'is-first' : h === to ? 'is-last' : undefined}>
            {hourLabel(h)}
          </span>
        ))}
      </div>
    </div>
  );
}
