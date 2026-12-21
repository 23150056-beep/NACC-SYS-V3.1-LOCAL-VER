import api from '../api/client';
import { caseRef } from './child';

/* The typed case referral as a Word or PDF form (21 Dec 2026), built by the
 * server from what is on file and fetched with the token like every other
 * download. The file name is the server's when the browser lets us read it
 * (a cross-origin answer hides Content-Disposition), else the same name
 * built here: case number only, never the child's name.
 *
 * Resolves with the name it saved; rejects with an Error whose message is a
 * sentence for a toast. */
export const REFERRAL_FORMATS = { docx: 'Word', pdf: 'PDF' };

function nameFrom(res, row, format) {
  const disp = res.headers?.['content-disposition'] || '';
  const m = /filename="?([^";]+)"?/i.exec(disp);
  return m ? m[1] : `Case referral ${caseRef(row.child)}.${format}`;
}

export async function downloadReferralDocument(row, format) {
  let res;
  try {
    res = await api.get(`/case-referrals/${row.id}/document/`, { params: { format }, responseType: 'blob' });
  } catch {
    throw new Error(`Could not download the case referral as ${REFERRAL_FORMATS[format]}.`);
  }
  const name = nameFrom(res, row, format);
  const url = URL.createObjectURL(res.data);
  const a = document.createElement('a');
  a.href = url; a.download = name; a.click();
  URL.revokeObjectURL(url);
  return name;
}
