import PreferredSession from './PreferredSession';

/* The "ask the psychologist again" part of the reopen dialog (20 Dec 2026).
 *
 * `who` is { id, name } for a record that names the psychologist who had the
 * case, `{ id: null, name: '' }` where the dialog came from the intake
 * takeover and only the server knows, and null where there is known to be
 * none (then nothing is shown). The suggested session is a wish, exactly as on
 * the Assignment step - it books nothing.
 */
export default function ReopenAsk({ who, value, onChange, disabled }) {
  if (!who) return null;
  const label = who.name
    ? `Ask ${who.name} to take the case again`
    : 'Ask the psychologist who had the case to take it again';
  return (
    <div style={{ marginTop: 12 }}>
      <label style={{ display: 'flex', gap: 9, alignItems: 'flex-start', fontSize: 13.5, color: 'var(--text-strong)', cursor: 'pointer' }}>
        <input
          type="checkbox" checked={value.ask} aria-disabled={disabled || undefined}
          onChange={(e) => { if (!disabled) onChange({ ...value, ask: e.target.checked }); }}
          style={{ marginTop: 3, accentColor: 'var(--blue-600)' }}
        />
        <span>{label}</span>
      </label>
      {value.ask && who.id && (
        <PreferredSession
          key={who.id}
          psychologist={who.id}
          psychologistName={who.name}
          childId={null}
          start={value.start} duration={value.duration}
          onChange={({ start, duration }) => onChange({ ...value, start, duration })}
        />
      )}
    </div>
  );
}
