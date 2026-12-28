"""Run from a network authorized to access the intended HTTPS deployment.
No credentials, uploads or inference are used. Fails if the candidate is not verified.
"""
import argparse, json, ssl, urllib.request, urllib.error
from urllib.parse import urlparse
p=argparse.ArgumentParser();p.add_argument('base_url');p.add_argument('--version',default='1.1.0rc9');a=p.parse_args();base=a.base_url.rstrip('/')
if urlparse(base).scheme!='https':p.error('An HTTPS deployment URL is required')
checks={};records={}
for path in ['/api/health','/','/paper-case','/static/app.js','/static/vendor/leaflet/leaflet.js','/backend/app.py','/.git/config','/knowledge/core/factor_relationships.json']:
    try:
        with urllib.request.urlopen(base+path,timeout=45,context=ssl.create_default_context()) as r:
            body=r.read(3_000_000); status=r.status; headers=dict(r.headers); final=r.url
    except urllib.error.HTTPError as e:body=e.read(2048);status=e.code;headers=dict(e.headers);final=e.url
    except Exception as e:records[path]={'error':str(e)};checks[path]=False;continue
    records[path]={'status':status,'final_url':final,'bytes_read':len(body)}
    if path=='/api/health':
        try: d=json.loads(body); records[path]['health']=d; checks[path]=status==200 and d['version']==a.version and d['paper_count']==196 and d['harmonized_factors']==59 and d['study_factor_incidences']==1424 and d['study_method_incidences']==452 and d['gis_available'] and d['raster_available']
        except Exception:checks[path]=False
    elif path in ['/','/paper-case']: checks[path]=status==200 and b'Agentic GeoSuitability' in body and headers.get('X-Frame-Options','').upper()=='DENY' and bool(headers.get('Content-Security-Policy'))
    elif path.startswith('/static/'):checks[path]=status==200 and len(body)>0
    else:checks[path]=status==404
    checks[path]=bool(checks[path] and urlparse(final).scheme=='https' and urlparse(final).netloc==urlparse(base).netloc)
print(json.dumps({'checks':checks,'records':records,'passed':sum(checks.values()),'total':len(checks)},indent=2));raise SystemExit(0 if all(checks.values()) else 1)
