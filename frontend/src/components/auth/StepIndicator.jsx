import { Icon } from '../../ui';

/** "1 Email - 2 Code - 3 Done", the current one marked for assistive tech. */
export default function StepIndicator({ steps, current }) {
  return (
    <ol aria-label="Progress"
        style={{ display: 'flex', gap: 6, flexWrap: 'wrap', listStyle: 'none', margin: 0, padding: 0 }}>
      {steps.map((label, i) => {
        const n = i + 1;
        const on = n === current;
        const past = n < current;
        return (
          <li key={label} aria-current={on ? 'step' : undefined}
              style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontFamily: 'var(--font-sans)',
                       fontSize: 12.5, fontWeight: on ? 800 : 600,
                       color: on ? 'var(--text-strong)' : 'var(--text-muted)' }}>
            <span aria-hidden="true"
                  style={{ display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
                           width: 20, height: 20, borderRadius: '50%', fontSize: 11, fontWeight: 800,
                           background: on ? 'var(--blue-600)' : past ? 'var(--success-500)' : 'var(--ink-100)',
                           color: on || past ? '#fff' : 'var(--text-muted)' }}>
              {past ? <Icon name="check" size={12} /> : n}
            </span>
            {label}
            {n < steps.length && <span aria-hidden="true" style={{ color: 'var(--ink-300)' }}>-</span>}
          </li>
        );
      })}
    </ol>
  );
}
