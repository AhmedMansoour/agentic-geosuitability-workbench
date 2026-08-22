# Reproducibility design — v1.0.0

Every project should preserve:
1. planner request and accepted interpretation;
2. AOI and data provenance;
3. uploaded-file names, hashes, and stored paths;
4. factor and constraint register;
5. weighting source and accepted values;
6. analytical function graph;
7. typed deterministic operation parameters;
8. input dataset hashes where available;
9. per-operation hashes;
10. checks and their legitimate scope;
11. failed checks and diagnostic traces;
12. revision diffs and selectively re-executed stages;
13. final trade-offs, unresolved uncertainty, and human decisions;
14. exported spatial outputs and machine-readable run record.

## v1.0.0 output bundle

For the live Merced execution, the local engine writes:
- GeoPackage containing live initial and revised selected sites;
- JSON execution record containing lineage, metrics, sensitivity scenarios, and run hash.

The browser decision-state export remains separate and includes the current planning state plus the latest execution record.

## Publication comparison boundary

The bundled archived Merced metrics are the publication reference. The v1.0.0 live engine is a transparent reproduction-oriented implementation from the bundled public inputs. It intentionally reports live and archived values separately rather than presenting a reimplementation as the exact archived run. The public paper mode is locked and addressable through `/paper-case` or `/?mode=merced`.
