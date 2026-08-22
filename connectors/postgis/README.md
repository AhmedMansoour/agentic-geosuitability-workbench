# PostGIS adapter

Version 1.0.0 includes `adapter.py` for explicit PostGIS access in authorized private deployments.

Set:

```text
POSTGIS_URL=postgresql+psycopg://user:password@host:5432/database
```

The adapter can read SQL queries into GeoDataFrames and write accepted output layers back to PostGIS. Project-specific table bindings remain explicit and are not inferred from table names.
