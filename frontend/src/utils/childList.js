/* The ids of the list a child was opened from, in the order shown, so the
 * child's page can step through it. Ids only, this tab only, cleared with the
 * tokens (api/session.js). */
export const LIST_KEY = 'nacc-child-list';

export function saveChildList(ids) {
  try { sessionStorage.setItem(LIST_KEY, JSON.stringify(ids.map(Number))); } catch { /* storage blocked: no pager */ }
}

export function readChildList() {
  try {
    const ids = JSON.parse(sessionStorage.getItem(LIST_KEY) || '[]');
    return Array.isArray(ids) ? ids : [];
  } catch { return []; }
}
