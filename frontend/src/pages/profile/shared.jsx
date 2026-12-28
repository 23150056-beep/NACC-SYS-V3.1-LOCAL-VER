import { Icon } from '../../ui';

/* One row of a settings page: what the section is for on the left, the card
 * with its fields on the right. The description column is why a person can
 * find "where do I change X" by reading down the left edge alone. Both stack
 * under 900px (index.css .racco-settings-row). */
export function SettingsRow({ title, description, children }) {
  return (
    <section className="racco-settings-row" aria-label={title}>
      <div className="racco-settings-desc">
        <h2 style={{ fontFamily: 'var(--font-sans)', fontSize: 15, fontWeight: 800,
                     color: 'var(--text-strong)', margin: 0 }}>{title}</h2>
        {description && (
          <p style={{ margin: '5px 0 0', fontSize: 12.5, lineHeight: 1.55, color: 'var(--text-muted)' }}>
            {description}
          </p>
        )}
      </div>
      <div style={{ minWidth: 0 }}>{children}</div>
    </section>
  );
}

/* One row of the Intro card. Renders the dash rather than collapsing when a
 * value is missing: "not recorded" is information, and a row that disappears
 * makes two accounts look structurally different when they are not. */
export function Fact({ icon, label, children, mono = false }) {
  return (
    <div style={{ display: 'flex', alignItems: 'flex-start', gap: 11 }}>
      <span style={{ display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
                     width: 30, height: 30, flex: 'none', borderRadius: 'var(--radius-sm)',
                     background: 'var(--blue-50)', color: 'var(--blue-600)' }}>
        <Icon name={icon} size={15} />
      </span>
      <div style={{ minWidth: 0, flex: 1 }}>
        <div style={{ fontSize: 11, fontWeight: 800, letterSpacing: '0.05em',
                      textTransform: 'uppercase', color: 'var(--text-faint)' }}>{label}</div>
        <div className={mono ? 'racco-mono' : undefined}
             style={{ fontSize: mono ? 12.5 : 13.5, color: 'var(--text-body)',
                      lineHeight: 1.5, overflowWrap: 'anywhere' }}>
          {children || <span style={{ color: 'var(--text-faint)' }}>Not recorded</span>}
        </div>
      </div>
    </div>
  );
}

/* A stat that fits three-up in a column, so StatCard's roomier padding would
 * push the row past the fold on a laptop. */
export function StatTile({ icon, tone, value, label, hint }) {
  const colors = { brand: 'var(--blue-600)', amber: 'var(--amber-600)', success: 'var(--success-600)' };
  const soft = { brand: 'var(--blue-50)', amber: 'var(--amber-50)', success: 'var(--success-50)' };
  return (
    <div className="racco-glass" style={{ background: 'var(--surface)', border: '1px solid var(--border)',
                  borderRadius: 'var(--radius-lg)', boxShadow: 'var(--shadow-sm)',
                  padding: '16px 18px', display: 'flex', flexDirection: 'column', gap: 6 }}>
      <span style={{ display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
                     width: 30, height: 30, borderRadius: 'var(--radius-sm)',
                     background: soft[tone], color: colors[tone] }}>
        <Icon name={icon} size={16} />
      </span>
      <span style={{ fontFamily: 'var(--font-display)', fontWeight: 800, fontSize: 27,
                     lineHeight: 1, color: 'var(--text-strong)', fontVariantNumeric: 'tabular-nums' }}>
        {value}
      </span>
      <span style={{ fontSize: 12.5, fontWeight: 700, color: 'var(--text-body)', lineHeight: 1.35 }}>
        {label}
      </span>
      <span style={{ fontSize: 11.5, color: 'var(--text-faint)', lineHeight: 1.4 }}>{hint}</span>
    </div>
  );
}