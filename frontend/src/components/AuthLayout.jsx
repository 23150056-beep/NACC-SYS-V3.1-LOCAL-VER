import { useEffect, useMemo } from 'react';
import { Link } from 'react-router-dom';
import { embraceUrl, useEmbraceView } from '../utils/embraceArt';
import { useTheme } from '../utils/theme';
import ThemeToggle from './ThemeToggle';
import '../pages/login/login.css';

/* The page the sign-in, set-up and new-password screens sit on: the drawing,
 * the agency's name straight on the sky, and one glass card for the form. From
 * 1100px wide the card sits inside the drawing's heart. Styles are in
 * pages/login/login.css.
 */

export default function AuthLayout({ heading, subheading, children, footer = null, title = null, homeLink = false }) {
  const { viewBox, sun } = useEmbraceView();
  const dark = useTheme() === 'dark';
  const art = useMemo(() => ({ backgroundImage: embraceUrl(viewBox, dark), backgroundSize: '100% 100%' }), [viewBox, dark]);
  // These are the only two screens reached before the app shell mounts, so
  // nothing else is setting the tab title — without this both read whatever
  // index.html says, and a browser with several tabs open shows two identical
  // ones.
  useEffect(() => {
    if (!title) return undefined;
    const previous = document.title;
    document.title = `${title} · NACC RACCO I`;
    return () => { document.title = previous; };
  }, [title]);

  const name = (
    <>
      <img src="/racco-seal.webp" alt={homeLink ? '' : 'NACC seal'} width="84" height="84" className="racco-auth-seal" />
      <div className="racco-auth-name">
        <div className="racco-auth-org">NACC &ndash; RACCO 1{homeLink && <span className="racco-sr-only"> home</span>}</div>
        <div className="racco-auth-office" aria-hidden={homeLink || undefined}>Regional Alternative Child Care Office I</div>
      </div>
    </>
  );

  return (
    <div className="racco-sky-wash racco-auth-wash racco-scroll" style={{ ...art, '--sun-x': `${sun.x}px`, '--sun-y': `${sun.y}px` }}>
      <ThemeToggle className="racco-auth-theme" />
      <div className="racco-auth-stage">
        <section className="racco-auth-brand" aria-label="About NACC">
          {homeLink
            ? <Link to="/" className="racco-auth-home">{name}</Link>
            : name}
          <p className="racco-auth-motto">Every child in our care is known by name, not by number.</p>
          <p className="racco-auth-about">
            Child case management and counseling support for the children in RACCO I&rsquo;s care.
          </p>
        </section>

        <main className="racco-auth-card">
          <h1 className="racco-auth-title">{heading}</h1>
          {subheading && <p className="racco-auth-sub">{subheading}</p>}
          {children}
          {footer && <div className="racco-auth-foot">{footer}</div>}
        </main>
      </div>
    </div>
  );
}
