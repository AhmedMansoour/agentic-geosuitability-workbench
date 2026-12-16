# Verification

From the repository root, install the GIS requirements and pytest, then run:

```sh
python -m pytest -q
python evals/run_evals.py
python verification/http_verify.py
python verification/workflow_verify.py
```

For browser testing on an environment that permits application navigation:

```sh
python -m pip install playwright
python -m playwright install chromium
python verification/browser_verify.py
```

The browser suite is prepared but has not passed in the current environment. Review its output and inspect actual rendered pages. It blocks third-party requests deliberately; live basemap, geocoding, acquisition and provider checks must be conducted separately. After approving the target service, run `python verification/workflow_verify.py --base-url https://YOUR-APP` and `python verification/browser_verify.py --base-url https://YOUR-APP`. These scripts create temporary test projects. Use an authorized staging deployment and verify cleanup, resource limits and isolation. Reports must be reviewed before claiming public availability.

## Clean-host validation

The repository workflow `Release validation` checks the source manifest, installs the pinned dependencies on a fresh Linux/Python 3.12 runner, executes the regression, rule, HTTP, GIS and Chromium suites, and independently builds and checks the container. Review both jobs and the screenshot/report artifacts. A failed or unavailable check remains a release blocker. The workflow never changes repository visibility or deploys a service.
