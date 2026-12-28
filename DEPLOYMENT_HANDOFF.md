# Deployment handoff — v1.1.0rc9

This package is staged for source publication after license and redistribution approval and target-host verification. Deployment credentials, temporary project files and private scientific evidence are excluded. Source publication does not require the server to expose its source filesystem.

## Routes
- `/`: general workspace and synthetic guided example.
- `/paper-case`: locked Merced reference and live deterministic replay.
- `/api/health`: must report version `1.1.0rc9`, release mode `public-source-candidate`, and the approved knowledge counts.

## Installation and verification
1. Run the local commands in README. Build the provided Dockerfile on a supported host and confirm that the dependency lock resolves.
2. Set `ALLOWED_HOSTS` and `FORWARDED_ALLOW_IPS`, configure HTTPS, resource quotas and temporary workspace retention. Do not expose the runtime volume.
3. Run regression tests, local HTTP verification, and the complete deployment checklist.
4. Verify the public Git repository license, exact revision and installation instructions; publish only after the rights and security checks pass.
5. Confirm the application in an external anonymous browser, exercise both the generic workflow and the Merced case, and record the actual verified permanent URLs. Do not insert unverified URLs into paper or response.
