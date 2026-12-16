import { useState } from 'react';
import { useLayout } from '../../context/LayoutContext';
import { Button, Icon } from '../../ui';
import {
  CardSkeleton, DeskHeader, NeedsYouNow, Workload, useOverview,
} from './consoleParts';
import { TransferDrawer, useTransferDone } from './TransferDrawer';
import { PsychCaseloadDrawer, usePsychCaseloadDone } from './PsychCaseloadDrawer';

/* The RACC Officer's casework desk, at the top of their Dashboard (and the
 * part of the ISA's console that is about records, drawn alone).
 *
 * The Officer decides who holds a record and how a case ends; it is not IT. So
 * the desk answers two questions: which records are stuck on somebody, and who
 * is carrying what. Everything comes from ONE request, GET /api/casework/overview/
 * (backend accounts/casework.py), made when the desk opens and again on
 * Refresh. That answer carries the four queues about records and the workload,
 * and nothing of IT's: no accounts, sign-ins, health, version or security log,
 * and no email address (an account with no name reads "Unnamed account #5").
 * Only an account in OVERSEES_CASEWORK that is not the ISA mounts this; the ISA
 * keeps the admin console.
 *
 * The tiles, the rows that open under them and the workload card are the ones
 * the console draws (consoleParts.jsx). Every row opens a screen the Officer can
 * open: Records, with the record's own form or a search.
 */

// One group of four. Amber is for the queue where somebody is waiting on an
// answer, the console's rule: a psychologist who has not answered, or declined.
// The other three are records to tidy, neutral with a number. The rows are laid
// out here by queue key, as the console's are.
const GROUPS = [
  {
    key: 'records', label: 'Records waiting on you', urgent: false, amber: ['stuck_requests'],
    keys: ['stuck_requests', 'no_social_worker', 'archived_holder', 'duplicates'],
  },
];

// The one thing the Officer does here rather than reads: move records from one
// social worker to another, or ask a psychologist to take another's children. The drawer is the ISA's too (TransferDrawer.jsx).
function DeskActions({ narrow, onChanged }) {
  const [open, setOpen] = useState(false);
  const [caseload, setCaseload] = useState(false);
  const caseloadDone = usePsychCaseloadDone(onChanged);
  const asked = async (done) => {
    setCaseload(false);
    await caseloadDone(done);
  };
  const transferDone = useTransferDone(onChanged);
  const moved = async (done, fromName) => {
    setOpen(false);
    await transferDone(done, fromName);
  };
  return (
    <>
      <div style={{ padding: '11px 14px', background: 'var(--ink-25)', borderTop: '1px solid var(--divider)', display: 'grid', gridTemplateColumns: narrow ? 'minmax(0, 1fr)' : 'max-content minmax(0, 1fr)', columnGap: 14, rowGap: narrow ? 6 : 8, alignItems: 'start' }}>
        <span className="racco-eyebrow" style={{ fontSize: 'var(--text-3xs)', ...(narrow ? null : { display: 'flex', alignItems: 'center', height: 32 }) }}>Records</span>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          <Button size="sm" variant="secondary" iconLeft={<Icon name="arrow-right-left" size={15} />} onClick={() => setOpen(true)}>
            Transfer records
          </Button>
          <Button size="sm" variant="secondary" iconLeft={<Icon name="users" size={15} />} onClick={() => setCaseload(true)}>
            Move a psychologist&apos;s children
          </Button>
        </div>
      </div>
      {open && <TransferDrawer onClose={() => setOpen(false)} onMoved={moved} />}
      {caseload && <PsychCaseloadDrawer onClose={() => setCaseload(false)} onAsked={asked} />}
    </>
  );
}

export default function CaseworkDesk() {
  const { paneWidth } = useLayout();
  const { data, error, refused, busy, checkedAt, refresh, refreshAfterWrite } = useOverview({
    url: '/casework/overview/',
    denied: 'Only the ISA and the RACC Officer can open the casework desk.',
    failed: 'The casework desk could not be loaded. Check your connection and try again.',
  });

  // The pane the Dashboard actually has, as the console reads it: four tiles to
  // a row from 680, two down to 320, one below that.
  const tileCols = paneWidth >= 680 ? 4 : paneWidth >= 320 ? 2 : 1;
  const tight = tileCols === 2 && paneWidth < 520;
  const noSocialWorker = data?.needs.find((q) => q.key === 'no_social_worker')?.count ?? 0;

  return (
    <section aria-label="Casework desk" style={{ display: 'flex', flexDirection: 'column', gap: 12, minWidth: 0, position: 'relative' }}>
      <DeskHeader title="Casework desk" noun="casework desk" icon="clipboard-list" checkedAt={checkedAt} busy={busy} failed={!!error && !!data} onRefresh={refresh} />
      <NeedsYouNow
        needs={data?.needs} groups={GROUPS} loadingText="Loading the casework desk…"
        error={data ? '' : error} canRetry={!refused} busy={busy} onRetry={refresh}
        cols={tileCols} tight={tight}
        footer={<DeskActions narrow={paneWidth < 560} onChanged={refreshAfterWrite} />}
      />
      {data ? (
        <Workload workload={data.workload} noSocialWorker={noSocialWorker} twoCols={paneWidth >= 370} />
      ) : !error && (
        <div aria-hidden="true">
          <CardSkeleton rows={5} minHeight={300} />
        </div>
      )}
    </section>
  );
}
