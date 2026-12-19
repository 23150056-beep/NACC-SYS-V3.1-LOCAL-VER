import { useCallback, useEffect, useRef, useState } from 'react';
import { useAuth } from '../../context/AuthContext';
import { useToast } from '../../context/ToastContext';
import { useConfirm } from '../../context/ConfirmContext';
import { Button, Icon, Modal } from '../../ui';
import { forgetPhotosOf, removeMyPhoto, setOwnVersion, uploadMyPhoto } from '../../api/photo';

/* Choose a picture, place it in a square frame, save.
 *
 * Any size of photo is accepted, the way a social site takes one: the person
 * crops it first and only the crop is sent. The crop is drawn to a 512px
 * square and encoded in the browser, so a 12 MP phone photo goes up as tens of
 * kilobytes rather than megabytes, which matters on the office's connection.
 * The server processes it again regardless (it never trusts the browser), so
 * nothing here is a security control - the checks before sending are only so
 * a wrong file is refused in words, at once.
 *
 * The image always covers the frame: panning is clamped, so the saved square
 * can never contain an empty corner.
 */

const TYPES = ['image/jpeg', 'image/png', 'image/webp'];
const OUTPUT = 512;
const MAX_ZOOM = 3;
const WRONG_TYPE = 'That file is not a JPEG, PNG or WebP picture. Save it as a JPEG or PNG and try again.';

const phoneWidth = () => typeof window !== 'undefined' && window.matchMedia
  && window.matchMedia('(max-width: 639px)').matches;

// The server's sentence if it sent one: {photo: [...]} or {detail}.
function serverWords(err) {
  const body = err.response?.data;
  const v = body?.photo ?? body?.detail;
  if (Array.isArray(v)) return v.join(' ');
  if (v) return String(v);
  return 'Could not save the photo. Please try again.';
}

async function openPicture(file) {
  const url = URL.createObjectURL(file);
  // createImageBitmap applies the photo's rotation (a phone held sideways);
  // the Image element does too in current browsers, and is the fallback where
  // the options bag is not understood.
  let source = null;
  try {
    source = await createImageBitmap(file, { imageOrientation: 'from-image' });
  } catch { /* fall through to an Image element */ }
  if (!source) {
    source = await new Promise((resolve, reject) => {
      const img = new Image();
      img.onload = () => resolve(img);
      img.onerror = () => reject(new Error('decode'));
      img.src = url;
    });
  }
  const width = source.width || source.naturalWidth;
  const height = source.height || source.naturalHeight;
  return { url, source, width, height };
}

const encode = (canvas, type, quality) => new Promise((resolve) => {
  canvas.toBlob((b) => resolve(b), type, quality);
});

export default function PhotoEditor({ open, onClose }) {
  const { user, updateUser } = useAuth();
  const toast = useToast();
  const confirm = useConfirm();
  const hasPhoto = !!user?.photo_version;

  const [pic, setPic] = useState(null);        // {url, source, width, height}
  const [zoom, setZoom] = useState(1);
  const [offset, setOffset] = useState({ x: 0, y: 0 });   // image centre from frame centre, px
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [over, setOver] = useState(false);
  const [frame, setFrame] = useState(phoneWidth() ? 240 : 280);
  const fileRef = useRef(null);
  const drag = useRef(null);

  // The frame follows the window (a phone turned on its side), and a clamp is
  // always against the frame as it is now.
  useEffect(() => {
    if (!open || !window.matchMedia) return undefined;
    const mq = window.matchMedia('(max-width: 639px)');
    const on = () => setFrame(mq.matches ? 240 : 280);
    on();
    mq.addEventListener('change', on);
    return () => mq.removeEventListener('change', on);
  }, [open]);

  // A picture's blob URL is released when it is replaced or the editor closes.
  // The decoded bitmap is closed with it: a 50 MP photo holds about 200 MB of
  // pixels until garbage collection would get to it.
  useEffect(() => () => {
    if (pic?.url) URL.revokeObjectURL(pic.url);
    pic?.source?.close?.();
  }, [pic]);
  // Bumped by every pick and when the editor closes, so a slow decode that
  // finishes late (or out of order) is dropped instead of replacing the
  // current state.
  const pickSeq = useRef(0);
  useEffect(() => {
    if (!open) { pickSeq.current += 1; setPic(null); setError(''); setZoom(1); setOffset({ x: 0, y: 0 }); setBusy(false); }
  }, [open]);

  const scaleFor = useCallback((p, z) => (frame / Math.min(p.width, p.height)) * z, [frame]);
  const clampTo = useCallback((p, z, o) => {
    const s = scaleFor(p, z);
    const mx = Math.max(0, (p.width * s - frame) / 2);
    const my = Math.max(0, (p.height * s - frame) / 2);
    return { x: Math.min(mx, Math.max(-mx, o.x)), y: Math.min(my, Math.max(-my, o.y)) };
  }, [frame, scaleFor]);

  // A resize of the frame changes the clamp; keep the picture inside it.
  useEffect(() => {
    if (pic) setOffset((o) => clampTo(pic, zoom, o));
  }, [pic, zoom, clampTo]);

  const take = async (file) => {
    if (!file || busy) return;
    setError('');
    if (!TYPES.includes(file.type)) { setError(WRONG_TYPE); return; }
    const seq = ++pickSeq.current;
    try {
      const next = await openPicture(file);
      if (seq !== pickSeq.current) {
        URL.revokeObjectURL(next.url);
        next.source.close?.();
        return;
      }
      setPic(next); setZoom(1); setOffset({ x: 0, y: 0 });
    } catch {
      setError('That file could not be opened as a picture. Try another one.');
    }
  };

  const onDrop = (e) => {
    e.preventDefault(); setOver(false);
    take(e.dataTransfer?.files?.[0]);
  };

  const changeZoom = (z) => {
    if (busy) return;
    const next = Math.min(MAX_ZOOM, Math.max(1, Math.round(z * 100) / 100));
    setZoom(next);
    if (pic) setOffset((o) => clampTo(pic, next, o));
  };

  const onPointerDown = (e) => {
    if (!pic || busy) return;
    e.currentTarget.setPointerCapture?.(e.pointerId);
    drag.current = { x: e.clientX, y: e.clientY, from: offset };
  };
  const onPointerMove = (e) => {
    const d = drag.current;
    if (!d || !pic) return;
    setOffset(clampTo(pic, zoom, { x: d.from.x + e.clientX - d.x, y: d.from.y + e.clientY - d.y }));
  };
  const onPointerUp = () => { drag.current = null; };

  const onKeyDown = (e) => {
    if (!pic || busy) return;
    const step = e.shiftKey ? 30 : 10;
    const moves = { ArrowLeft: [step, 0], ArrowRight: [-step, 0], ArrowUp: [0, step], ArrowDown: [0, -step] };
    if (moves[e.key]) {
      e.preventDefault();
      const [dx, dy] = moves[e.key];
      setOffset((o) => clampTo(pic, zoom, { x: o.x + dx, y: o.y + dy }));
    } else if (e.key === '+' || e.key === '=') {
      e.preventDefault(); changeZoom(zoom + 0.1);
    } else if (e.key === '-' || e.key === '_') {
      e.preventDefault(); changeZoom(zoom - 0.1);
    }
  };

  const save = async () => {
    if (!pic || busy) return;
    if (!(await confirm({
      description: 'This sets the picture shown beside your name.',
      confirmLabel: 'Yes, use this photo',
    }))) return;
    setBusy(true); setError('');
    try {
      // The square of the original that is inside the frame.
      const s = scaleFor(pic, zoom);
      const size = frame / s;
      const sx = (pic.width - size) / 2 - offset.x / s;
      const sy = (pic.height - size) / 2 - offset.y / s;
      const canvas = document.createElement('canvas');
      canvas.width = OUTPUT; canvas.height = OUTPUT;
      const ctx = canvas.getContext('2d');
      ctx.imageSmoothingQuality = 'high';
      ctx.drawImage(pic.source, sx, sy, size, size, 0, 0, OUTPUT, OUTPUT);
      // A browser that cannot encode WebP quietly hands back a PNG (or nothing),
      // which would be several times the size: ask for JPEG instead.
      let blob = await encode(canvas, 'image/webp', 0.9);
      if (!blob || blob.type !== 'image/webp') blob = await encode(canvas, 'image/jpeg', 0.9);
      if (!blob) throw new Error('encode');
      const ext = blob.type === 'image/webp' ? 'webp' : 'jpg';
      const data = await uploadMyPhoto(blob, `photo.${ext}`);
      updateUser({ photo_version: data.photo_version });
      forgetPhotosOf('me', data.photo_version);
      if (user?.id != null) forgetPhotosOf(user.id, data.photo_version);
      setOwnVersion(user?.id, data.photo_version);
      toast.success('Profile picture saved.');
      onClose();
    } catch (err) {
      setError(err.response ? serverWords(err) : 'Could not prepare the photo. Try another one.');
    } finally { setBusy(false); }
  };

  const remove = async () => {
    if (busy) return;
    if (!(await confirm({
      title: 'Remove your photo?',
      description: 'Your initials are shown instead. Are you sure you want to proceed?',
      confirmLabel: 'Remove the photo', tone: 'warning',
    }))) return;
    setBusy(true); setError('');
    try {
      const data = await removeMyPhoto();
      updateUser({ photo_version: data.photo_version ?? null });
      forgetPhotosOf('me', null);
      if (user?.id != null) forgetPhotosOf(user.id, null);
      setOwnVersion(user?.id, null);
      toast.success('Profile picture removed.');
      onClose();
    } catch (err) {
      setError(err.response ? serverWords(err) : 'Could not remove the photo.');
    } finally { setBusy(false); }
  };

  const s = pic ? scaleFor(pic, zoom) : 1;
  const busyStyle = busy ? { opacity: 0.6, cursor: 'progress' } : null;
  const hint = pic
    ? 'Drag the photo to place it. Arrow keys move it, plus and minus zoom.'
    : 'Choose a photo or drop one here.';

  return (
    <Modal
      open={open} onClose={onClose} dismissible={!busy} width={420}
      title={hasPhoto ? 'Change your photo' : 'Add a photo'}
      subtitle="Any size works. You crop it to a square first."
      icon={<Icon name="camera" size={20} />} tone="brand"
      footer={<>
        {hasPhoto && (
          <Button variant="ghost" aria-disabled={busy || undefined} onClick={remove}
                  style={{ color: 'var(--red-600)', marginRight: 'auto', ...busyStyle }}
                  iconLeft={<Icon name="trash-2" size={15} />}>Remove photo</Button>
        )}
        <Button variant="ghost" onClick={() => { if (!busy) onClose(); }} aria-disabled={busy || undefined}
                style={busyStyle}>Cancel</Button>
        <Button variant="primary" onClick={save}
                aria-disabled={!pic || busy || undefined}
                style={!pic || busy ? { opacity: 0.6, cursor: busy ? 'progress' : 'not-allowed' } : null}>
          {busy ? 'Saving…' : 'Save photo'}
        </Button>
      </>}
    >
      <div
        onDragOver={(e) => { e.preventDefault(); setOver(true); }}
        onDragLeave={() => setOver(false)}
        onDrop={onDrop}
        style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 14,
                 padding: 14, borderRadius: 'var(--radius-lg)',
                 border: `2px dashed ${over ? 'var(--blue-400)' : 'var(--border)'}`,
                 background: over ? 'var(--blue-50)' : 'var(--ink-25)' }}
      >
        <div
          role="group" tabIndex={pic ? 0 : -1} aria-label="Photo position"
          aria-describedby="photo-editor-hint"
          onPointerDown={onPointerDown} onPointerMove={onPointerMove}
          onPointerUp={onPointerUp} onPointerCancel={onPointerUp}
          onKeyDown={onKeyDown}
          style={{ position: 'relative', width: frame, height: frame, borderRadius: 'var(--radius-sm)',
                   overflow: 'hidden', background: 'var(--ink-100)', touchAction: 'none',
                   cursor: pic ? (drag.current ? 'grabbing' : 'grab') : 'default',
                   display: 'flex', alignItems: 'center', justifyContent: 'center',
                   boxShadow: '0 0 0 3px var(--surface), 0 0 0 4px var(--border-strong)' }}
        >
          {pic ? (
            <img
              src={pic.url} alt="" draggable={false}
              style={{ position: 'absolute', maxWidth: 'none', userSelect: 'none',
                       width: pic.width * s, height: pic.height * s,
                       left: frame / 2 + offset.x - (pic.width * s) / 2,
                       top: frame / 2 + offset.y - (pic.height * s) / 2 }}
            />
          ) : (
            <Icon name="image" size={48} style={{ color: 'var(--ink-400)' }} />
          )}
        </div>
        <div id="photo-editor-hint" style={{ fontSize: 12.5, color: 'var(--text-muted)', textAlign: 'center' }}>
          {hint}
        </div>

        {pic && (
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, width: '100%', maxWidth: frame }}>
            <button type="button" aria-label="Zoom out" onClick={() => changeZoom(zoom - 0.1)}
                    className="racco-btn" style={zoomBtn}><Icon name="minus" size={15} /></button>
            <input type="range" min={1} max={MAX_ZOOM} step={0.01} value={zoom}
                   aria-label="Zoom" aria-disabled={busy || undefined}
                   onChange={(e) => { if (!busy) changeZoom(Number(e.target.value)); }}
                   style={{ flex: 1, minWidth: 0 }} />
            <button type="button" aria-label="Zoom in" onClick={() => changeZoom(zoom + 0.1)}
                    className="racco-btn" style={zoomBtn}><Icon name="plus" size={15} /></button>
          </div>
        )}

        <input ref={fileRef} type="file" accept="image/jpeg,image/png,image/webp"
               aria-label="Choose a photo" style={{ display: 'none' }}
               onChange={(e) => { take(e.target.files?.[0]); e.target.value = ''; }} />
        <Button variant="secondary" size="sm" onClick={() => { if (!busy) fileRef.current?.click(); }}
                aria-disabled={busy || undefined} style={busyStyle}
                iconLeft={<Icon name="upload" size={15} />}>
          {pic ? 'Choose a different photo' : 'Choose a photo'}
        </Button>
      </div>

      {error && (
        <div role="alert" style={{ fontSize: 12.5, fontWeight: 600, color: 'var(--red-700)' }}>
          {error}
        </div>
      )}
    </Modal>
  );
}

const zoomBtn = {
  display: 'inline-flex', alignItems: 'center', justifyContent: 'center', width: 32, height: 32,
  flex: 'none', borderRadius: '50%', border: '1px solid var(--border-strong)',
  background: 'var(--surface)', color: 'var(--text-body)', cursor: 'pointer',
};
