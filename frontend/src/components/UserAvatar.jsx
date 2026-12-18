import { useEffect, useState, useSyncExternalStore } from 'react';
import { Avatar } from '../ui';
import { useAuth } from '../context/AuthContext';
import {
  ensurePeoplePhotos, getPeoplePhotos, loadPhoto, peekPhoto, renditionFor, subscribePeople,
} from '../api/photo';

const SIZES = { sm: 28, md: 38, lg: 48, xl: 64 };

/* A user's picture, or their initials until it loads or when they have none.
 *
 * Give `user` (an object with `id` and a name) or just `userId` plus `name`.
 * The version comes from the object when it carries one (the signed-in user's
 * own, or the ISA's directory rows) and otherwise from the people map, which
 * is how a screen that only knows a colleague's id gets their face. One's own
 * picture uses the route that takes no id; anybody else's goes through
 * /users/<id>/photo/, open to every signed-in account for an active one.
 * `fallbackStyle` lets a screen keep its own initials colours (the header's
 * amber chip). The picture is decorative: the name is always beside it, so the
 * image has an empty alt.
 */
export default function UserAvatar({
  user = null, userId = null, name: nameProp = '', size = 'md', tone = 'brand', style = {}, fallbackStyle = {},
}) {
  const { user: me } = useAuth();
  const px = typeof size === 'number' ? size : (SIZES[size] || 38);
  const id = user?.id ?? userId;
  const map = useSyncExternalStore(subscribePeople, getPeoplePhotos);
  useEffect(() => { if (id != null) ensurePeoplePhotos(); }, [id]);
  const version = (user && user.photo_version !== undefined ? user.photo_version : map[String(id)]) || null;
  const who = id != null && me && id === me.id ? 'me' : id;
  const rendition = renditionFor(px);
  const [fetched, setFetched] = useState(null);

  useEffect(() => {
    let live = true;
    if (!version || who == null) return undefined;
    loadPhoto(who, version, rendition).then((u) => { if (live) setFetched({ key: `${who}:${version}:${rendition}`, url: u }); });
    return () => { live = false; };
  }, [who, version, rendition]);

  // Read from the cache first, so a picture seen once is there on the first
  // paint of the next mount; a result for another key is never shown.
  const key = `${who}:${version}:${rendition}`;
  const url = version && who != null
    ? (peekPhoto(who, version, rendition) || (fetched?.key === key ? fetched.url : null))
    : null;
  const name = user?.fullname || user?.username || user?.email || nameProp || 'User';

  if (!url) return <Avatar name={name} tone={tone} size={px} style={{ ...style, ...fallbackStyle }} />;
  return (
    <span style={{ display: 'inline-flex', width: px, height: px, borderRadius: '50%', flex: 'none',
                   overflow: 'hidden', background: 'var(--ink-50)',
                   boxShadow: 'inset 0 0 0 1px rgba(22,33,106,0.06)', ...style }}>
      <img src={url} alt="" width={px} height={px} decoding="async"
           style={{ width: '100%', height: '100%', objectFit: 'cover', display: 'block' }} />
    </span>
  );
}
