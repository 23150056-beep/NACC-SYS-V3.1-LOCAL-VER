import api from './client';

/* The emailed-code doors (accounts/views_codes). Every call here is made with
 * no session; the answers are the server's own sentences, read with
 * firstError. None of them says whether an address has an account. */

export const startSignup = (email) =>
  api.post('/auth/signup/start/', { email }).then((r) => r.data);

export const confirmSignup = (email, code) =>
  api.post('/auth/signup/confirm/', { email, code }).then((r) => r.data);

export const requestSignInCode = (email) =>
  api.post('/auth/code/request/', { email }).then((r) => r.data);

/** Either {refresh, access, user} or {state: 'setup_required', setup_ticket, email}. */
export const verifySignInCode = (email, code) =>
  api.post('/auth/code/verify/', { email, code }).then((r) => r.data);

/** Finishes a new account; answers {refresh, access, user} like a sign-in. */
export const finishSetup = (body) =>
  api.post('/auth/setup/', body).then((r) => r.data);

export const markLicenceChecked = (userId) =>
  api.post(`/users/${userId}/check-license/`).then((r) => r.data);

/* Requests that were queued before sign-up moved to Gmail still need their
 * typed address proved, or the ISA cannot approve them (accounts/views.py). */
export const confirmOldRequest = (email, code) =>
  api.post('/auth/signup/verify-email/', { email, code }).then((r) => r.data);

export const resendOldRequestCode = (email) =>
  api.post('/auth/signup/verify-email/resend/', { email }).then((r) => r.data);
