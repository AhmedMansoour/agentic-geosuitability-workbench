# Deployment handoff — v1.0.0

## Release boundary

The public deliverable is the hosted browser interface. This package, its repository, backend implementation, tests, knowledge files, and deployment configuration remain private. The FastAPI service exposes only the UI, documented research functions, temporary project APIs, and generated artifacts; it does not mount the source tree.

## Stable public routes

- `/` — general reusable GeoSuitability workbench.
- `/paper-case` — locked Merced paper case for the manuscript abstract, contributions, and case-study subsection.
- `/api/health` — release verification endpoint; it must report version `1.0.0` and release mode `public-ui-private-source`.

Use the site root in the abstract/contribution statement when referring to the reusable application. Use the `/paper-case` URL in the Merced subsection when referring to the reproduced case. Both should share the same permanent hostname.

## Pre-publication deployment sequence

1. Put this folder in an access-controlled private repository or upload it directly to a private container host.
2. Build with the supplied `Dockerfile` using the tested `requirements-deploy.lock`.
3. Configure the final hostname in `ALLOWED_HOSTS`, set the reverse-proxy trust boundary in `FORWARDED_ALLOW_IPS`, and retain the documented upload and expiry limits.
4. Deploy behind HTTPS with persistent writable storage for `/app/runtime` only if temporary projects must survive container restarts. Do not make that storage public.
5. Run `pytest -q`, `python evals/run_evals.py`, and the release checks in `PUBLIC_DEPLOYMENT.md` against the deployed hostname.
6. Test both a new general project and the entire `/paper-case` workflow in a private/incognito browser window.
7. Only after those checks pass, insert the real root and paper-case URLs into the manuscript.

## Manuscript-link rule

Do not cite a repository URL and do not describe the implementation as open source. A suitable availability statement is: “A publicly accessible research interface is available at [root URL], with the controlled Merced reproduction at [root URL]/paper-case. The implementation source is not publicly released.”

The final URL is intentionally not hard-coded in this package because it must be the verified HTTPS hostname assigned by the chosen hosting account.
