# Data provenance and redistribution

- `knowledge/core/`, `knowledge/sectors/`: review-derived canonical factor, method, and checking classifications for 196 bibliographically identified publications. No source PDFs or quoted adjudication passages are included. Classification uncertainty and the distinction between co-selection and spatial correlation are retained.
- `data/merced/sb1000.geojson`, `edge.geojson`: California Energy Commission SB 1000 and EDGE inputs used in the Merced demonstration. The supplied source archive identifies the agencies and products but does not contain a verified dataset-specific redistribution license. The owner must confirm the originating data terms before public distribution. The candidate retains these inputs privately for reproducibility testing; do not assume public availability is permission to redistribute.
- `data/merced/verified_reference_*`: verified local reconstruction assets. Historical prototype sites, metrics and figure are retained separately in the original scientific archive and in this candidate pending rights review. See the accompanying manuscript for the case definition.
- `data/examples/`: new synthetic teaching data, generated for this example and not representing observed demand or actual feasibility.
- Leaflet and Font Awesome Free are vendored with their respective license notices. Preserve attribution. OpenStreetMap basemap and retrieved features require applicable attribution and license compliance; no OSM tiles are redistributed in this repository.

Do not publish the candidate until the software license, figure ownership, and dataset redistribution terms are confirmed. If any assets must be excluded, provide an authorized reconstruction/download mechanism and rerun the reference checks.

## Public catalog records checked 2026-12-16

- EDGE: https://data.ca.gov/%40california-energy-commission/evse-deployment-and-grid-evaluation-edge — Creative Commons Attribution listed.
- Near-home demand: https://data.ca.gov/%40california-energy-commission/near-home-public-charging-demand-from-electric-vehicles-without-home-charging — Creative Commons Attribution listed.
- SB 1000 low-utilization results (2026): https://data.ca.gov/%40california-energy-commission/sb-1000-low-utilization-results-2026 — Creative Commons Attribution listed.

These catalog records support the general data-sharing route, but the exact originating vintage and utilization scenario for the frozen input extracts are not independently established by the current archive. Keep the approved inputs unchanged; do not substitute a current download for the frozen reference. Confirm the original release identity and applicable attribution before distribution.

## Live OSM acquisition connector

The hosted research application uses the public Private.coffee Overpass endpoint (https://overpass.private.coffee/api/interpreter; operator documentation: https://overpass.private.coffee/). OpenStreetMap attribution and ODbL obligations apply. Upstream errors or incomplete responses are reported without substituting data. Users may instead attach prepared, appropriately licensed screening layers. This connector is not a guaranteed data service.
