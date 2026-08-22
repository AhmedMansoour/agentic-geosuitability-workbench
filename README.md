# Agentic GeoSuitability Workbench v1.0.0 — Private Deployment Package

A publicly accessible browser-based research application for **reliable, traceable, and revisable spatial suitability decisions** grounded in the curated synthesis of **199 GIS-based studies, 59 harmonized factors, and 2,653 study–factor incidences**.

> **The agent may recommend; the accepted decision state controls what is executed.**

## Public-use modes

- **New Suitability Decision:** planners can formulate their own question, locate a study area, attach or retrieve spatial data, examine review-grounded factor recommendations, bind factors to data, specify criteria, constraints and weights, execute deterministic GIS workflows, check outputs, revise affected decisions, and export the decision record.
- **Reproduce Merced Case:** opens the locked real-data EV charging demonstration used in the paper and exposes the controlled criterion–constraint failure, checking, failure-source diagnosis, targeted revision, selective re-execution, and retained human review. The case is directly addressable at `/paper-case` or `/?mode=merced`.

## AI connection

Users can use the built-in review-grounded mode without an external key or connect an approved OpenAI, Anthropic, Google Gemini, or OpenRouter model. A user-entered API key remains in page memory, is forwarded only for the requested inference, and is not written to project files. Reloading or closing the page clears the key. Local and arbitrary custom endpoints are disabled in the public deployment by default.

## Scientific guardrails

1. Review prevalence supports retrieval and completeness, not local importance, necessity, superiority, or numerical weighting.
2. Study co-selection is not spatial correlation, multicollinearity, redundancy, or causal dependence.
3. Mandatory constraints must come from the current planning specification or an authoritative requirement.
4. Proposed factor-to-data bindings require planner acceptance before execution.
5. Method selection follows analytical function and assumptions.
6. Successful computation does not establish substantive reliability.
7. Failed checks are traced to plausible earlier decisions without unsupported causal claims.
8. Targeted revision preserves unaffected analytical state.
9. Consequential assumptions and final implementation decisions remain under human authority.

## Public UI with private source

This package is intended for deployment of the public browser-based application. Public access to the running UI does **not** imply public release of the underlying source code. Keep the deployment repository private and expose only the application URL.

The Dockerfile and docker-compose configuration support deployment behind a managed HTTPS service. Version 1.0.0 enforces session-specific project tokens, protected artifact downloads, upload type and size limits, ZIP expansion checks, bounded open-data retrieval, endpoint-specific rate limits, security headers, and automatic cleanup of inactive project workspaces. Production hosting must additionally provide HTTPS, monitoring, service-level resource limits, and deployment logs that do not record request bodies or credentials.

`requirements-deploy.lock` records the exact Linux/Python 3.12 dependency set used for the v1.0.0 release tests. The readable `requirements.txt` and `requirements-gis.txt` files retain minimum dependency declarations for development.

Leaflet 1.9.4 and Font Awesome Free 6.7.2 are vendored under `frontend/vendor` with their license files. The public page does not execute JavaScript from a third-party CDN; only the explicitly attributed OpenStreetMap tile service remains an external browser dependency.

Anonymous project files are temporary. The default inactivity retention period is 24 hours and can be configured with `PROJECT_TTL_HOURS`. The UI instructs users not to upload confidential, personally identifiable, or legally restricted material.

## Reproducibility

The user-facing application exposes and exports the decision specification, factor definitions, accepted data bindings, weights, constraints, thresholds, analytical operations, checks, diagnoses, revisions, outputs, and provenance. The locked Merced paper mode displays the archived publication reference separately from the live deterministic execution so that the two are not conflated. The underlying source remains private.

## Deployment sequence

1. Store this package in a private deployment repository.
2. Configure the environment variables in `.env.example`.
3. Deploy the Docker service on an HTTPS-capable host.
4. Set `ALLOWED_HOSTS` to the final application hostname or hostnames.
5. Verify `/api/health`, `/`, and `/paper-case`.
6. Run the full release validation described in `PUBLIC_DEPLOYMENT.md`.
7. Insert the verified public application URL into the accompanying manuscript only after the service passes validation.
