# Agentic GeoSuitability Workbench

**Version 1.1.0rc9 · public-source release candidate**

A browser-based research environment for reliable, traceable and revisable spatial suitability decisions. The review-derived knowledge base comprises 196 publications, 59 harmonized factors, 1,424 documented study–factor incidences and 452 study–method incidences.

## Start here

| Mode | Purpose |
| --- | --- |
| New decision | Define a planning objective, select a study area, upload GIS data, accept factor bindings and weights, run deterministic GIS, check and revise the decision. |
| Guided example | Learn the workflow using synthetic data, without geocoding, paid AI or an external GIS service. |
| Reproduce Merced case | Inspect the real-data EV-charging reference and rerun the controlled initial and corrected decision states at `/paper-case`. |

### Run locally

Python 3.11 or newer is required. The exact dependency set used for a release should be tested on its target platform; the supplied deployment lock is retained from the earlier deployment.

```sh
python -m venv .venv
# Linux/macOS: source .venv/bin/activate
# Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install -r requirements-gis.txt
python -m uvicorn backend.app:app --host 127.0.0.1 --port 8765
```

Open `http://127.0.0.1:8765`. No API key is required for the built-in rule-based mode. External model inference is optional and requires your own provider credentials; the current planning context is sent to that provider.

### Guided example

1. Select **Guided example**. A small synthetic study area and screening dataset are loaded through the regular upload workflow.
2. In **Data bindings**, review the demand attribute and the eligibility threshold, and explicitly accept both bindings.
3. Open **Decision state**, review the recorded illustrative weighting basis, and confirm the comparative weight.
4. Open **Workflow**, compile and run GIS, then inspect the results and decision trace.
5. Edit a binding or weight and observe that the earlier result is no longer treated as current. Validate and rerun, then export the decision record and GIS artifacts.

The data are fabricated solely for learning and are not suitable for real facility planning.

### Your own assessment

Use a geocoded polygon boundary, or upload a WGS84 GeoJSON FeatureCollection containing one Polygon or MultiPolygon feature and select **Use as study area**. Upload compatible vector or raster inputs; CSV and evidence documents can be retained as contextual records but are not automatically executable spatial layers. Review the factor definitions and bind each comparative criterion or mandatory constraint to a suitable dataset and operation. Accept bindings explicitly, document the weighting basis, and confirm normalized weights. The local general engine supports weighted suitability surfaces and spaced site selection; routing, suitability classification, remote GIS connectors and arbitrary analytical methods are not exposed as completed execution capabilities. The Merced case includes its specific allocation calculation.

## Scientific boundaries

- Review prevalence supports retrieval and completeness, not weights, local importance or method superiority.
- Study co-selection is not spatial correlation, multicollinearity, redundancy or causation.
- Mandatory constraints require a planning or authoritative basis. Successful computation does not establish substantive validity.
- The agent recommends; accepted decision state and deterministic computation govern execution. Final planning decisions remain human decisions.
- The frozen Merced reference is distinct from the live variant, which breaks equal scores by ascending grid cell ID. The live outputs may differ from the reference; their run hash is not the reference hash. Screening is not grid approval.
- The result map is a preview; use the downloadable full GIS output for complete coverage.

## Verification and release

```sh
python -m pip install pytest
python -m pytest -q
python evals/run_evals.py
python verification/http_verify.py
python verification/workflow_verify.py
```

See `PUBLIC_DEPLOYMENT.md`, `DEPLOYMENT_HANDOFF.md`, `docs/SECURITY.md`, `docs/DATA_BINDING.md`, `docs/KNOWLEDGE_MODEL.md`, and `docs/REPRODUCIBILITY.md`. See `DATA_SOURCES.md` for dataset provenance and redistribution checks. The repository candidate excludes project runtime files, credentials, private evidence, and manuscript/reviewer materials. The existing software license is retained pending owner selection of a public distribution license. No claim of open-source licensing or external deployment is made until those release decisions are verified.
