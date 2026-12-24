import api, { holdDuringPasswordWrite } from './client';
import { forgetSignedOutUser, setTokens, userIdOf } from './session';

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

export const verifyPsychologist = (userId) =>
  api.post(`/users/${userId}/verify/`).then((r) => r.data);

/* A password made inside NACC SYS (accounts/password_views). All of these but
 * the first four are the caller's own account: no id is ever sent. A write
 * answers a fresh {access, refresh, user} for this tab, because changing the
 * password ends the sessions that used the old one. */

/** {has_password, can_remove, needs: 'current' | 'code'} */
export const getPasswordStatus = () =>
  api.get('/auth/me/password/').then((r) => r.data);

/** Mails a code that proves the inbox before a first password is made. */
export const requestPasswordCode = () =>
  api.post('/auth/me/password/code/').then((r) => r.data);

// The fresh tokens are stored before anyone hears of the reply, so a request
// refused because of this write finds them (client.js). The caller still calls
// signInWithTokens to update the user on screen.
const passwordWrite = (request) => holdDuringPasswordWrite(request.then((r) => {
  forgetSignedOutUser(userIdOf(r.data.refresh) || r.data.user?.id);
  setTokens(r.data.access, r.data.refresh);
  return r.data;
}));

/** body: {new_password, confirm} plus one of current_password, ticket, code. */
export const savePassword = (body) =>
  passwordWrite(api.post('/auth/me/password/', body, { passwordWrite: true }));

export const removePassword = (currentPassword) =>
  passwordWrite(api.delete('/auth/me/password/', {
    data: { current_password: currentPassword }, passwordWrite: true,
  }));

/* Forgot password (accounts/reset_views): no session, and no token comes back.
 * The page signs in through the password door afterwards. */
export const requestPasswordReset = (email) =>
  api.post('/auth/password/forgot/', { email }).then((r) => r.data);

/** {reset_ticket} */
export const verifyResetCode = (email, code) =>
  api.post('/auth/password/forgot/verify/', { email, code }).then((r) => r.data);

/** body: {reset_ticket, new_password, confirm}; answers {detail, email}. */
export const resetPassword = (body) =>
  api.post('/auth/password/reset/', body).then((r) => r.data);
