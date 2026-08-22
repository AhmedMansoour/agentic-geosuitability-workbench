# GIS Cloud bridge

Version 1.0.0 includes an authenticated bridge contract in `bridge.py` for authorized private deployment configuration.

Configure:

```text
GIS_CLOUD_BRIDGE_URL=https://your-secure-bridge.example
GIS_CLOUD_BRIDGE_TOKEN=...
```

The workbench sends the accepted typed execution payload to the configured bridge. This repository does not store GIS Cloud credentials and does not claim a remote GIS Cloud connection unless a deployment explicitly configures one.
