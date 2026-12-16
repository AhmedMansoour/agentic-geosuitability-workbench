"""Use only stdlib to verify a freshly built loopback container."""
import json, time, urllib.request
base = 'http://127.0.0.1:8765'
for _ in range(90):
    try:
        with urllib.request.urlopen(base+'/api/health', timeout=2) as response:
            health=json.load(response)
        break
    except OSError:
        time.sleep(1)
else:
    raise SystemExit('Container failed to start')
assert health['version']=='1.1.0rc8'
assert health['gis_available'] and health['raster_available'], health
assert (health['paper_count'],health['harmonized_factors'],health['study_factor_incidences'],health['study_method_incidences'])==(199,59,1447,458)
for path in ('/','/paper-case','/static/app.js'):
    with urllib.request.urlopen(base+path, timeout=10) as response:
        assert response.status==200 and response.read(100)
print('Container health and three routes passed')
