# v1.0.0 architecture

The workbench is a controlled decision-state system, not a free-form multi-agent chat. The planner and specialist agents modify an explicit state. Deterministic analytical tools execute only accepted state.

```text
Planner request
   ↓
Planning specification
   ↓
Area and data inventory
   ↓
Factor and constraint register
   ↓
Data bindings and weighting basis
   ↓
Function-aware workflow
   ↓
Typed execution plan
   ↓
Deterministic GIS engine
   ↓
Machine-readable lineage + artifacts
   ↓
Independent checking
   ↓
Failure-source diagnosis
   ↓
Targeted backward revision
   ↓
Selective re-execution
   ↓
Decision record and human gate
```

## Execution separation

### Generative layer
- interprets the planning request;
- retrieves review-grounded factor and method knowledge;
- explains recommendations;
- proposes workflow functions;
- checks and diagnoses decision-state weaknesses;
- proposes targeted revisions.

### Deterministic layer
- validates required data bindings;
- performs GIS and numerical operations;
- writes spatial outputs;
- computes metrics;
- records operation parameters and hashes;
- returns results to the checking layer.

### Human layer
- confirms contested or consequential requirements;
- accepts or changes criterion and constraint roles;
- approves weighting basis when normative preferences are involved;
- evaluates unresolved uncertainty and trade-offs;
- retains final implementation authority.

## v1.0.0 backend modules

```text
backend/
  app.py             API and execution routing
  project_store.py   persistent local project workspaces
  execution.py       typed execution-plan compiler
  bindings.py        binding proposals and validation
  generic_pipeline.py generic project execution from accepted bindings
  gis_engine.py      vector operations and Merced live pipeline
  raster_engine.py   raster inspection and overlay primitives
  rules.py           review-grounded recommendation and checking rules
  ai_providers.py    AI provider abstraction
  security.py        public-service rate limiting and request controls
```

## Connector boundaries

`connectors/postgis/adapter.py` provides direct PostGIS read and write support after explicit configuration.

`connectors/gis_cloud/bridge.py` defines an authenticated bridge contract. It does not embed credentials or pretend that an external account is connected when it is not.

If a failure source is unresolved, the system does not invent a correction.
