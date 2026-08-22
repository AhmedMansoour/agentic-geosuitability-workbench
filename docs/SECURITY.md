# Public-service security model — v1.0.0

## AI key handling

API keys are never written by the FastAPI server to project files. The public UI retains an entered key only in page memory; reloading or closing the page clears it. Production request logging must not record request bodies or authorization material.

The public interface supports the built-in review-grounded mode and approved OpenAI, Anthropic, Google Gemini, and OpenRouter adapters. Local Ollama and arbitrary custom endpoints are disabled by default. A private operator can enable a custom endpoint only through both `ALLOW_CUSTOM_AI_ENDPOINTS=true` and the explicit `CUSTOM_AI_ALLOWED_HOSTS` allowlist.

## Anonymous project isolation

Every project receives a 128-bit random identifier and a separate 256-bit access token. Only the access-token hash is retained in the project manifest. Project manifests, uploads, executions, generated outputs, and downloads require the token. Tokens are not included in exported decision records.

Inactive project workspaces are deleted after `PROJECT_TTL_HOURS` (24 hours by default). Users can also delete the current workspace through the About panel.

## Resource controls

- Upload extensions and sizes are explicitly bounded.
- ZIP file counts, expanded size, paths, and expansion ratios are checked.
- OpenStreetMap acquisition is bounded by area, returned bytes, and feature count.
- Expensive endpoints use per-client in-memory rate limits.
- Rate-limit identity comes from Starlette's normalized client address; raw `X-Forwarded-For` values are not trusted by application code. Configure Uvicorn's `FORWARDED_ALLOW_IPS` to the real proxy boundary.
- Nominatim requests are cached and serialized to respect the public service's request-rate requirement.
- Project identifiers and output filenames are validated against path traversal.

Host-level controls should additionally limit CPU, memory, concurrent workers, request size, and outbound networking.
