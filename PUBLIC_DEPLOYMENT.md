# Public release checklist — v1.1.0rc8

## Before publishing source
- Confirm copyright ownership and author approval of the repository contents and choose the software license; retain third-party notices.
- Confirm redistribution terms for bundled California Energy Commission inputs and figure assets. If terms do not allow redistribution, replace the relevant assets with documented download/reconstruction instructions and retest.
- Publish only a reviewed source candidate. Exclude credentials, environment files, project storage, source PDFs, reviewer correspondence, private evidence and internal logs. Keep the production deployment configuration separate.
- Verify scientific assets against the approved knowledge and Merced reference checksums. Run the tests on the target environment.

## Before enabling hosted use
- Use HTTPS and a single app worker behind a trusted reverse proxy. Configure `ALLOWED_HOSTS` and `FORWARDED_ALLOW_IPS` explicitly. Set memory, CPU, disk, request-size, concurrency, and outbound-network limits at the host. Do not log request bodies or secrets.
- Use approved provider endpoints only; custom endpoints remain disabled. Confirm project isolation, expiration and deletion, protected output downloads, and key handling.
- Confirm the exact software version, map attribution, knowledge endpoints and the general and Merced workflows. Verify browser operation at desktop and mobile widths, including loading, invalid-input feedback, binding acceptance and stale-result invalidation. Test with an anonymous browser and, separately, a clean installation from the public repository.
- Validate actual Nominatim and Overpass access, optional provider inference (with authorized test credentials), HTTP headers, rate limits, HTTPS certificate and restart behavior.
- Use `hosted_readonly_probe.py` for the public HTTP probe, then perform full browser tasks. A health check alone does not establish operational usability.
- Cite only the verified permanent repository and application URLs in the manuscript and responses. Do not claim formal practitioner usability validation from software checks.

## Repository import

Import the reviewed snapshot into a new private staging repository with a single initial commit. Do not force-push or expose the old deployment repository history. Run the `Release validation` workflow and review the resulting desktop/mobile screenshots before authorizing a public release. The existing private license must be replaced with a copyright-holder-approved public distribution license if public reuse is intended.
