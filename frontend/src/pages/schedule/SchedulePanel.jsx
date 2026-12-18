import { useRef } from 'react';


/* The panel's tab strip. `hasPanel` is false while the content shown is not in
   the tabpanel (the Calendar tab), so aria-controls never points at nothing. role="tablist" with roving focus: Left/Right (and
   Home/End) move between tabs and select them, as a tab strip does. `tabs` is
   [{ key, label, badge? }]; the content is the caller's, in a tabpanel. */
export function PanelTabs({ tabs, active, onSelect, idBase, hasPanel = true }) {
  const refs = useRef({});
  const onKey = (e) => {
    const i = tabs.findIndex((t) => t.key === active);
    let to = null;
    if (e.key === 'ArrowRight') to = (i + 1) % tabs.length;
    else if (e.key === 'ArrowLeft') to = (i - 1 + tabs.length) % tabs.length;
    else if (e.key === 'Home') to = 0;
    else if (e.key === 'End') to = tabs.length - 1;
    if (to == null) return;
    e.preventDefault();
    onSelect(tabs[to].key);
    refs.current[tabs[to].key]?.focus();
  };
  return (
    <div role="tablist" aria-label="Calendar sections" className="racco-panel-tabs" onKeyDown={onKey}>
      {tabs.map((t) => (
        <button
          key={t.key} type="button" role="tab" id={`${idBase}-tab-${t.key}`}
          aria-selected={active === t.key} aria-controls={hasPanel ? `${idBase}-panel` : undefined}
          tabIndex={active === t.key ? 0 : -1}
          ref={(el) => { refs.current[t.key] = el; }}
          className="racco-btn racco-panel-tab" onClick={() => onSelect(t.key)}
        >
          {t.label}{t.badge ? <span className="racco-panel-badge">{t.badge}<span className="racco-sr-only"> {t.badgeNote || ''}</span></span> : null}
        </button>
      ))}
    </div>
  );
}

export function PanelBody({ idBase, active, children }) {
  return (
    <div role="tabpanel" id={`${idBase}-panel`} aria-labelledby={`${idBase}-tab-${active}`} tabIndex={-1} className="racco-panel-body racco-scroll">
      {children}
    </div>
  );
}
