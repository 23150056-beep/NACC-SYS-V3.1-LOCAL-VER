import { Icon } from '../ui';
import { saveTheme, useTheme } from '../utils/theme';

/* The sun or moon button outside the signed-in header: the public pages and the
 * account menu. Its name stays the same; aria-pressed carries the state. */
export default function ThemeToggle({ className }) {
  const dark = useTheme() === 'dark';
  return (
    <button
      type="button" className={className} aria-label="Dark mode" aria-pressed={dark}
      title={dark ? 'Switch to light mode' : 'Switch to dark mode'}
      onClick={() => saveTheme(dark ? 'light' : 'dark')}
    >
      <Icon name={dark ? 'sun' : 'moon'} size={19} />
    </button>
  );
}
