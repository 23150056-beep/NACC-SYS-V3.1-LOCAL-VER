import { useState } from 'react';
import api from '../api/client';
import { useToast } from '../context/ToastContext';
import { useNotice } from '../context/ConfirmContext';
import { caseRef } from '../utils/child';
import { agencyToday, shortDate } from '../utils/time';
import { TerminateModal } from '../pages/children/ChildDrawer';

/* One way to close a case, shared by Records and the pre-assessment's
 * "What next?" panel: the reasons dialog, the terminate call, and the end
 * dialog that reads back what was closed. `onDone(child)` runs once the case
 * is closed (reload, close a drawer, and so on).
 *
 *   const { start, modal } = useTerminateCase({ onDone });
 *   start(child)  ... and render {modal} somewhere in the page.
 */
export function useTerminateCase({ onDone } = {}) {
  const toast = useToast();
  const notice = useNotice();
  const [target, setTarget] = useState(null);

  const terminate = async (c, closure, note) => {
    const { reasons, referral_where: where, referral_who: who, referral_when: when } = closure;
    try {
      await api.post(`/children/${c.id}/terminate/`, {
        reasons, reason_category: reasons[0], referral_where: where, referral_who: who, referral_when: when, note,
      });
    } catch (err) {
      const d = err.response?.data;
      if (err.response?.status === 400 && d && typeof d === 'object'
        && ['reasons', 'reason_category', 'referral_where', 'referral_who', 'referral_when', 'note', 'report'].some((k) => d[k])) {
        return { ...d, reasons: d.reasons || d.reason_category };
      }
      toast.error(d?.detail || 'Could not terminate the case.');
      return false;
    }
    setTarget(null);
    if (onDone) onDone(c);
    // Not awaited: the case is closed, so the modal is told it succeeded now
    // rather than when somebody dismisses this.
    notice({
      title: 'Case terminated',
      icon: 'archive',
      description: `${c.fullname}'s case is now inactive and moved to the archive. Every record is kept, `
        + 'and a social worker, the RACC Officer or the ISA can reopen it if the child returns.',
      details: [['Child', `${c.fullname} (${caseRef(c.id)})`], [reasons.length > 1 ? 'Reasons' : 'Reason', reasons.join('; ')],
        ['Where next', where], ['Receiving', who], ['When', shortDate(when)],
        ['Closing summary', note.length > 160 ? `${note.slice(0, 157)}…` : note],
        ['Closed on', shortDate(agencyToday())]],
    });
    return true;
  };

  const modal = target
    ? <TerminateModal child={target} onConfirm={terminate} onClose={() => setTarget(null)} />
    : null;
  return { start: setTarget, modal };
}

export default useTerminateCase;
