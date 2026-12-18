import { useCallback, useEffect, useRef, useState } from 'react';
import api from '../../api/client';
import { useToast } from '../../context/ToastContext';
import { useConfirm } from '../../context/ConfirmContext';
import { firstError } from '../../utils/errors';
import { clock, weekdayDate } from '../../utils/time';
import { SESSION_MINUTES, scheduleName } from '../../utils/child';
import { isoOf } from './scheduleHelpers';

const pad = (n) => String(n).padStart(2, '0');

/* Drag a session to a new time in Week or Day. A drop asks first, then sends
   the same PATCH the booking form's move sends (the new start and the
   session's own stored length), so the server's rules, texts and emails are
   the ones Reschedule already runs. Nothing moves on screen until the answer:
   the calendar redraws from the reload, and a refusal leaves the event where
   it was and says why.

   `dragging` is true from the moment a drag starts until it is dropped,
   abandoned, or its answer is back; live refresh pauses while it is. */
export default function useDragMove({ load, tellIfNoText }) {
  const toast = useToast();
  const confirm = useConfirm();
  const [dragging, setDragging] = useState(false);
  const busy = useRef(false);
  const stop = useRef(null);

  // A drag dropped outside the grid, or cancelled, never reaches onEventDrop;
  // the pointer or Escape ending it is the only sign.
  const release = useCallback(() => {
    if (busy.current) return;
    setDragging(false);
    stop.current?.();
    stop.current = null;
  }, []);
  const onDragStart = useCallback(() => {
    setDragging(true);
    stop.current?.();
    const end = () => setTimeout(release, 0);
    const keys = (e) => { if (e.key === 'Escape') end(); };
    document.addEventListener('pointerup', end, true);
    document.addEventListener('mouseup', end, true);
    document.addEventListener('touchend', end, true);
    document.addEventListener('keydown', keys, true);
    stop.current = () => {
      document.removeEventListener('pointerup', end, true);
      document.removeEventListener('mouseup', end, true);
      document.removeEventListener('touchend', end, true);
      document.removeEventListener('keydown', keys, true);
    };
  }, [release]);
  useEffect(() => () => stop.current?.(), []);

  const onEventDrop = useCallback(async ({ event, start, isAllDay }) => {
    const a = event.resource;
    if (busy.current || isAllDay || !a) { release(); return; }
    if (new Date(a.start).getTime() === start.getTime()) { busy.current = false; release(); return; }
    busy.current = true;
    try {
      const ok = await confirm({
        description: `Move ${scheduleName(a)} to ${weekdayDate(isoOf(start))}, ${clock(start)}?`,
        confirmLabel: 'Yes, move it',
      });
      if (!ok) return;
      try {
        const answer = await api.patch(`/appointments/${a.id}/`, {
          start: `${isoOf(start)}T${pad(start.getHours())}:${pad(start.getMinutes())}:00`,
          duration_minutes: a.duration_minutes || SESSION_MINUTES,
        });
        toast.success('Appointment moved');
        tellIfNoText(answer.data);
        await load();
      } catch (err) {
        toast.error(firstError(err.response?.data, 'Could not move that appointment.'));
        // The server may have changed under the page (a 409): read it again.
        if ([400, 409].includes(err.response?.status)) load();
      }
    } finally {
      busy.current = false;
      release();
    }
  }, [confirm, toast, load, tellIfNoText, release]);

  return { dragging, onDragStart, onEventDrop };
}
