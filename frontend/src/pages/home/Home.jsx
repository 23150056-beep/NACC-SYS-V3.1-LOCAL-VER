import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { getAgencyContact } from '../../api/agency';
import { Icon } from '../../ui';
import { embraceSvg, paintEmbrace, useEmbraceView } from '../../utils/embraceArt';
import { useTheme } from '../../utils/theme';
import ThemeToggle from '../../components/ThemeToggle';
import './home.css';

const CARE = [
  { id: 'adoption', icon: 'heart', title: 'Adoption',
    text: 'A child joins a new family for good, with someone beside them at every step.' },
  { id: 'foster', icon: 'home', title: 'Foster care',
    text: 'A child stays with a caring family for a time, until it is safe to go home or a permanent family is found.' },
  { id: 'kinship', icon: 'users', title: 'Kinship care',
    text: 'A child lives with relatives, close to the people they already know.' },
  { id: 'residential', icon: 'building-2', title: 'Residential care',
    text: 'A child is looked after day and night in a care home while the next step is prepared.' },
];

// The artwork with the sun apart, so it can rise, and each ribbon behind a
// mask that draws it along its own highlight line. Without animation every
// part is simply there.
function animatedArt() {
  const [glow, sun] = embraceSvg.match(/<circle[^>]*\/>/g);
  const [red, redLine, blue, blueLine] = embraceSvg.match(/<path[^>]*\/>/g).slice(-4);
  const mask = (id, line) => `<mask id="${id}" maskUnits="userSpaceOnUse" x="-200" y="-700" width="1840" height="2700">`
    + `<path class="home-draw" d="${line.match(/ d="([^"]*)"/)[1]}" fill="none" stroke="#fff" stroke-width="190" `
    + 'stroke-linecap="round" stroke-linejoin="round" pathLength="1"/></mask>';
  return `${embraceSvg.slice(0, embraceSvg.indexOf('<circle'))}`
    + `<g class="home-sun"><g class="home-glow">${glow}</g>${sun}</g>`
    + `<defs>${mask('home-red', redLine)}${mask('home-blue', blueLine)}</defs>`
    + `<g mask="url(#home-red)">${red}${redLine}</g><g mask="url(#home-blue)">${blue}${blueLine}</g></svg>`;
}

// Asked once as the page opens, so it is usually there before it is wanted.
function useContact() {
  const [state, setState] = useState({ status: 'loading' });
  const asked = useRef(false);
  const load = useCallback(() => {
    setState({ status: 'loading' });
    getAgencyContact()
      .then((data) => setState({ status: 'ok', data }))
      .catch(() => setState({ status: 'error' }));
  }, []);
  useEffect(() => {
    if (asked.current) return;
    asked.current = true;
    load();
  }, [load]);
  return { state, load };
}

function ContactBody({ state, onRetry }) {
  const rows = state.status === 'ok'
    ? [['Address', state.data.office_address], ['Contact', state.data.contact_details]]
      .filter(([, value]) => value?.trim())
    : [];
  return (
    <>
      <div role="status">
        {state.status === 'loading' && <p>Loading…</p>}
        {state.status === 'error' && <p>Could not load the contact details. Try again.</p>}
        {state.status === 'ok' && !rows.length && <p>The office has not added its contact details yet.</p>}
      </div>
      {state.status === 'error' && (
        <button type="button" className="home-retry" onClick={onRetry}>Try again</button>
      )}
      {rows.length > 0 && (
        <dl>
          {rows.map(([label, value]) => (
            <div key={label}><dt>{label}</dt><dd>{value}</dd></div>
          ))}
        </dl>
      )}
      <p className="home-private">
        <Icon name="lock" size={18} />
        <span>Children&rsquo;s records are private. Only authorised staff can open them.</span>
      </p>
    </>
  );
}

export default function Home() {
  const { viewBox, sun } = useEmbraceView();
  const art = useMemo(() => ({ __html: animatedArt() }), []);
  const artRef = useRef(null);
  useLayoutEffect(() => { artRef.current.firstChild.setAttribute('viewBox', viewBox); }, [viewBox]);
  const dark = useTheme() === 'dark';
  useLayoutEffect(() => { paintEmbrace(artRef.current.firstChild, dark); }, [dark]);

  // 'contact', one of the care ids, or null. `shown` keeps the words on the
  // card while it fades out.
  const [open, setOpen] = useState(null);
  const [shown, setShown] = useState('contact');
  const opener = useRef(null);
  const card = useRef(null);
  const heading = useRef(null);
  const { state, load } = useContact();

  useEffect(() => {
    const previous = document.title;
    document.title = 'Home · NACC RACCO I';
    return () => { document.title = previous; };
  }, []);

  const close = useCallback(() => {
    setOpen(null);
    opener.current?.focus({ preventScroll: true });
  }, []);

  const toggle = (id) => (e) => {
    if (open === id) { close(); return; }
    opener.current = e.currentTarget;
    setShown(id);
    setOpen(id);
    if (id === 'contact' && state.status === 'error') load();
  };

  useEffect(() => {
    if (!open) return undefined;
    heading.current?.focus({ preventScroll: true });
    const onKey = (e) => { if (e.key === 'Escape') close(); };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [open, close]);

  // On the page, not the document: Safari on a phone sends no click to the
  // document for a tap on plain words or the drawing. composedPath, because
  // "Try again" leaves the card as it is pressed.
  const onPageClick = (e) => {
    if (!open) return;
    const path = e.nativeEvent.composedPath();
    if (path.includes(card.current) || path.some((n) => n.hasAttribute?.('aria-controls'))) return;
    close();
  };

  const disclosure = (id) => ({
    type: 'button', 'aria-expanded': open === id, 'aria-controls': 'home-card', onClick: toggle(id),
  });
  const care = CARE.find((c) => c.id === shown);

  return (
    <div className="home racco-scroll" onClick={onPageClick}>
      <div ref={artRef} className="home-art" aria-hidden="true" dangerouslySetInnerHTML={art} />
      <div className="home-page">
        <header className="home-bar home-glass">
          <img src="/racco-seal.webp" alt="NACC seal" width="42" height="42" />
          <div className="home-name">
            NACC &ndash; RACCO 1
            <small>Regional Alternative Child Care Office I</small>
          </div>
          <button className="home-contact" {...disclosure('contact')}>Contact</button>
          <ThemeToggle className="home-theme" />
        </header>
        <main className="home-hero">
          <div className="home-words">
            <h1>Known by name, not by number.</h1>
            <p>We care for children in Region I until each one has a safe and loving family.</p>
            <Link to="/login" className="home-signin">
              Sign in <Icon name="arrow-right" size={20} />
            </Link>
          </div>
        </main>
        <nav className="home-care home-glass" aria-label="How we care for children">
          {CARE.map((c) => (
            <button key={c.id} {...disclosure(c.id)}>
              <Icon name={c.icon} size={22} />
              {c.title}
            </button>
          ))}
        </nav>
        <section
          ref={card}
          id="home-card"
          className={`home-card${open ? ' is-open' : ''}`}
          aria-labelledby="home-card-title"
          style={{ '--sun-x': `${sun.x}px`, '--sun-y': `${sun.y}px` }}
        >
          {care && <div className="home-card-icon"><Icon name={care.icon} size={26} /></div>}
          <h2 id="home-card-title" ref={heading} tabIndex={-1}>{care ? care.title : 'Contact us'}</h2>
          {/* After the heading, so it is the next Tab stop once the card has the focus. */}
          <button type="button" className="home-close" aria-label="Close" onClick={close}>
            <Icon name="x" size={22} />
          </button>
          {care ? <p>{care.text}</p> : <ContactBody state={state} onRetry={() => { heading.current?.focus(); load(); }} />}
        </section>
      </div>
    </div>
  );
}
