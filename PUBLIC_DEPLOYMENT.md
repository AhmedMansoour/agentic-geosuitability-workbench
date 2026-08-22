# Public UI/private source deployment checklist — v1.0.0

- Keep this code repository private.
- Deploy behind HTTPS.
- Confirm `MAX_UPLOAD_MB`, accepted file types, ZIP expansion limits, and host-level request-body limits.
- Confirm that project reads, writes, execution, deletion, and artifact downloads require the session-specific project token.
- Never log request bodies or persist AI API keys; verify that page reload clears any entered key.
- Confirm endpoint limits for project creation, uploads, AI inference, geocoding, open-data retrieval, and deterministic execution.
- Confirm automatic deletion after `PROJECT_TTL_HOURS` and test the user-triggered session deletion control.
- Display the application version and research-use notice.
- Provide the Merced demonstration as a locked reproducibility case through `/paper-case` and `/?mode=merced`.
- Preserve human confirmation gates for factor roles, constraints, weights, categorical mappings, and final decisions.
- Disable arbitrary custom and local AI endpoints unless explicit host allowlisting is configured.
- Verify Nominatim throttling, caching, application identification, and visible OpenStreetMap attribution.
- Set `ALLOWED_HOSTS` to the final application hostname.
- Set `FORWARDED_ALLOW_IPS` to the actual reverse-proxy addresses. Use `*` only when the container is network-isolated behind a proxy that strips untrusted forwarding headers.
- Verify the health endpoint, security headers, private-repository connection, HTTPS certificate, monitoring, memory limits, and restart behavior.
- Keep the final public URL out of the manuscript until both the general user workflow and Merced workflow pass release testing.
