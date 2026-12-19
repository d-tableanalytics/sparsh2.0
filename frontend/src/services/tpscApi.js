import api from './api';

/**
 * TPSC — Team Productivity Score Card API (backend/app/routes/tpsc.py).
 * A Sparsh Admin passes the company they picked; client users are pinned to their own
 * company by the server, so `companyId` is simply omitted for them.
 */
const co = (companyId, extra = {}) => ({ params: { ...(companyId ? { company_id: companyId } : {}), ...extra } });

export const getTpscAccess = (companyId) => api.get('/tpsc/access', co(companyId));

// Setup references
export const getTpscDepartments = (companyId) => api.get('/tpsc/departments', co(companyId));
export const getTpscPeople = (companyId) => api.get('/tpsc/people', co(companyId));

// Configuration (versioned: draft -> active -> superseded)
export const getTpscConfig = (companyId, period) => api.get('/tpsc/config', co(companyId, period ? { period } : {}));
export const getTpscVersions = (companyId) => api.get('/tpsc/config/versions', co(companyId));
export const getTpscDraft = (companyId) => api.get('/tpsc/config/draft', co(companyId));
export const newTpscDraft = (payload, companyId) => api.post('/tpsc/config/draft', payload, co(companyId));
export const saveTpscDraft = (payload, companyId) => api.put('/tpsc/config/draft', payload, co(companyId));
export const discardTpscDraft = (companyId) => api.delete('/tpsc/config/draft', co(companyId));
export const validateTpscDraft = (companyId) => api.post('/tpsc/config/draft/validate', null, co(companyId));
export const activateTpscDraft = (payload, companyId) => api.post('/tpsc/config/draft/activate', payload, co(companyId));
export const copyTpscFrom = (payload, companyId) => api.post('/tpsc/config/copy-from', payload, co(companyId));
export const applyTpscTemplate = (payload, companyId) => api.post('/tpsc/config/apply-template', payload, co(companyId));

// Templates (global; create/update/delete are Sparsh Admin only)
export const getTpscTemplates = (companyId) => api.get('/tpsc/templates', co(companyId));
export const createTpscTemplate = (payload) => api.post('/tpsc/templates', payload);
export const updateTpscTemplate = (id, payload) => api.put(`/tpsc/templates/${id}`, payload);
export const deleteTpscTemplate = (id) => api.delete(`/tpsc/templates/${id}`);

// Values
export const getTpscEntries = (period, companyId) => api.get('/tpsc/entries', co(companyId, { period }));
export const saveTpscEntries = (payload, companyId) => api.put('/tpsc/entries', payload, co(companyId));
export const syncTpscEntries = (period, companyId) => api.post('/tpsc/entries/sync', null, co(companyId, { period }));
export const downloadTpscTemplate = (period, companyId) =>
  api.get('/tpsc/entries/template.xlsx', { ...co(companyId, { period }), responseType: 'blob' });
export const importTpscEntries = (file, dryRun, companyId) => {
  const fd = new FormData();
  fd.append('file', file);
  fd.append('dry_run', dryRun ? 'true' : 'false');
  if (companyId) fd.append('company_id', companyId);
  return api.post('/tpsc/entries/import', fd);
};

// Scorecard and export
export const getTpscScorecard = ({ period, start, end, companyId }) =>
  api.get('/tpsc/scorecard', co(companyId, period ? { period } : { start, end }));
export const downloadTpscExport = ({ period, start, end, companyId }) =>
  api.get('/tpsc/export.xlsx', { ...co(companyId, period ? { period } : { start, end }), responseType: 'blob' });

// Month lifecycle
export const getTpscPeriods = (companyId) => api.get('/tpsc/periods', co(companyId));
export const publishTpscPeriod = (period, payload, companyId) => api.post(`/tpsc/periods/${period}/publish`, payload, co(companyId));
export const reopenTpscPeriod = (period, payload, companyId) => api.post(`/tpsc/periods/${period}/reopen`, payload, co(companyId));
export const getTpscSnapshots = (period, companyId) => api.get(`/tpsc/periods/${period}/snapshots`, co(companyId));
export const getTpscSnapshot = (period, revision, companyId) =>
  api.get(`/tpsc/periods/${period}/snapshots/${revision}`, co(companyId));
