import api from './client';

// The agency's name, address and contact details. Anyone signed in may read it
// (printed reports do); only an administrator can save.
export const getAgencyProfile = () =>
  api.get('/agency-profile/').then((r) => r.data);

export const saveAgencyProfile = (payload) =>
  api.put('/agency-profile/', payload).then((r) => r.data);

// The address and contact details only, for the public homepage.
export const getAgencyContact = () =>
  api.get('/agency-contact/').then((r) => r.data);
