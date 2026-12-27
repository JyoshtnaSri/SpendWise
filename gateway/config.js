/**
 * SpendWise Wake-Up Gateway configuration.
 * Set `backendUrl` to your deployed Render Web Service URL (HTTPS, no trailing slash).
 * Keep ZERO secrets or database credentials here — this file is public.
 */
window.SPENDWISE_GATEWAY = {
  backendUrl: "https://spendwise-app.onrender.com",
  healthPath: "/healthz",
  requestTimeoutMs: 8000,
  initialDelayMs: 1200,
  maxDelayMs: 8000,
  maxAttempts: 18,
  redirectDelayMs: 650,
};
