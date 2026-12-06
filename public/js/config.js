// Frontend configuration. The only place the API location is set.
// Relative by default: nginx (production) and uvicorn (local dev) serve the
// page and the API from the same origin, so no host name is needed.
window.RUNBOOK_CONFIG = {
  API_BASE_URL: "/api/v1",
};
