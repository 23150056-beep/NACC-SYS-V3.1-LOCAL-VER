import { Icon } from '../../ui';
import '../../pages/login/login.css';

/** "1 Email - 2 Code - 3 Set up", the current one marked for assistive tech. */
export default function StepIndicator({ steps, current }) {
  return (
    <ol aria-label="Progress" className="racco-steps">
      {steps.map((label, i) => {
        const n = i + 1;
        const past = n < current;
        return (
          <li key={label} aria-current={n === current ? 'step' : undefined}
              className={past ? 'is-past' : undefined}>
            <span aria-hidden="true" className="racco-steps-dot">
              {past ? <Icon name="check" size={13} /> : n}
            </span>
            {label}
          </li>
        );
      })}
    </ol>
  );
}
