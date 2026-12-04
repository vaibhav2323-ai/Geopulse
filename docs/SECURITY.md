# Security, Secrets and Governance

## Current prototype posture (single-user, local)
- **Secrets**: never hard-coded. Keys and passwords are read only from a local, git-ignored `.env`. Tokens live in
  process memory and are never written to disk or logs. `.env.example` contains placeholders only. (The Bhoonidhi
  connector and its credentials were removed in v0.4.0.)
- **Copernicus Data Space**: `CDSE_S3_ACCESS_KEY` / `CDSE_S3_SECRET_KEY` and `CDSE_USERNAME` / `CDSE_PASSWORD` are read from the
  local `.env` only. S3 keys are placed in the TerraMind process environment as AWS_* variables (memory only; needed because rasterio rejects them as Env options and thread-local GDAL options do not reach worker threads); the
  dashboard and scripts show only whether a value is set. The bearer token is sent only to `download.`/`zipper.dataspace.copernicus.eu`
  (redirects to any other host are refused), and `CDSEToken.__repr__` never prints it. Prefer S3 keys with a short expiry and
  delete them in the key manager when the project ends. A 2FA code, if used, is typed at a hidden prompt or masked field.
- **Network**: the ohsome key is sent only to `api.heigit.org`;
  CDSE credentials only to `identity.dataspace.copernicus.eu`, CDSE S3 keys only to `eodata.dataspace.copernicus.eu`.
- **Downloads**: 2 GB guard plus length and MD5 checks (Copernicus); JSON-instead-of-file detection.
- **Data**: SQLite file in `data/` (git-ignored). Event history is append-only for auditability.
- **No multi-user features**: no authentication, roles or tenant isolation in this MVP. Do not expose the Streamlit port
  to the internet or a shared network.

## Rules for contributors and AI assistants
- Never paste passwords, tokens, refresh tokens or API keys into chats, issues, screenshots or commits.
- Share only redacted outputs (counts, IDs, dates, file structure).
- Respect provider licences and rate limits.

## Target controls (platform phase)
OIDC/SSO with MFA; RBAC + ABAC (geographic authorisation per ROI/tenant); tenant isolation in PostGIS (row-level security);
TLS everywhere; encryption at rest; secret manager (Azure Key Vault / AWS Secrets Manager / Vault); audit logs for every
event mutation and data access; data classification on ROIs/events; permission-filtered retrieval before any LLM prompt;
least-privilege agent tools; human approval for escalation and external notifications.
