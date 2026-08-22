# Explicit data binding and factor operationalization

Version 1.0.0 separates **factor knowledge** from **factor data**.

A factor can be scientifically relevant to the planning problem without there being a valid local dataset available for it. The workbench therefore does not treat a selected factor name as executable data.

Each comparative criterion must have an accepted binding containing, as applicable:

```json
{
  "target_type": "factor",
  "target_code": "...",
  "target_name": "...",
  "dataset": "...",
  "stored_path": "...",
  "layer": "...",
  "field": "...",
  "operation": "vector_field | distance_to_vector | raster_value | derived_slope | categorical_mapping",
  "direction": "benefit | cost",
  "category_scores": {},
  "accepted": true
}
```

A mandatory constraint requires a corresponding accepted binding such as:

```json
{
  "target_type": "constraint",
  "target_name": "Protected areas",
  "dataset": "protected_areas.gpkg",
  "operation": "vector_exclusion",
  "buffer_m": 0,
  "accepted": true
}
```

or a threshold form:

```json
{
  "target_type": "constraint",
  "target_name": "Maximum slope",
  "dataset": "terrain.gpkg",
  "field": "slope_deg",
  "operation": "field_threshold",
  "operator": "<=",
  "value": 15,
  "accepted": true
}
```

## Why acceptance is mandatory

The agent may identify a plausible relationship between a factor and a field, but that does not establish that:
- the dataset is authoritative enough for the current decision;
- the variable operationalizes the intended planning concept;
- the preference direction is correct;
- a threshold is legally or technically justified;
- a categorical mapping reflects stakeholder or policy preferences.

These semantics remain explicit and reviewable before deterministic execution.

## OpenStreetMap connector

Version 1.0.0 can retrieve bounded OSM major-road and land-use layers through Overpass. These are screening-level inputs. OSM completeness varies geographically, and the public connector limits area, bytes, feature count, and request frequency.
