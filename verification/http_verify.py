import os, sys, subprocess, tempfile, socket,time,json, pathlib, httpx
root=pathlib.Path(__file__).resolve().parents[1]
with socket.socket() as s:s.bind(('127.0.0.1',0));port=s.getsockname()[1]
checks=[]
def check(name,cond,detail=None):
 checks.append({'check':name,'pass':bool(cond),'detail':detail})
with tempfile.TemporaryDirectory() as d, open(pathlib.Path(__file__).parent/'local_http_server.log','w') as log:
 env=dict(os.environ,ALLOWED_HOSTS='127.0.0.1,localhost',WORKBENCH_RUNTIME=d)
 p=subprocess.Popen([sys.executable,'-m','uvicorn','backend.app:app','--host','127.0.0.1','--port',str(port)],cwd=root,env=env,stdout=log,stderr=log)
 try:
  with httpx.Client(base_url=f'http://127.0.0.1:{port}',trust_env=False,timeout=15) as c:
   for _ in range(100):
    try:h=c.get('/api/health');break
    except httpx.TransportError:time.sleep(.1)
   else:raise RuntimeError('Server failed to start')
   j=h.json();check('Health version and knowledge',h.status_code==200 and all(j.get(k)==v for k,v in dict(version='1.1.0rc9',paper_count=196,harmonized_factors=59,study_factor_incidences=1424,study_method_incidences=452,insufficient_factor_method_cells=399,gis_available=True,raster_available=True).items()),j)
   for path in ['/','/paper-case']:
    r=c.get(path);check(path,r.status_code==200 and '1.1.0rc9' in r.text and r.headers.get('x-frame-options','').upper()=='DENY' and bool(r.headers.get('content-security-policy')),r.status_code)
   r=c.get('/static/app.js');check('Frontend version',r.status_code==200 and "version:'1.1.0rc9'" in r.text,r.status_code)
   r=c.get('/static/vendor/leaflet/leaflet.js');check('Local map library',r.status_code==200 and len(r.content)>1000,r.status_code)
   for path in ['/backend/app.py','/.git/config','/knowledge/core/factor_relationships.json']:
    r=c.get(path);check('Blocked '+path,r.status_code==404,r.status_code)
   r=c.get('/api/knowledge/studies');check('Study registry',r.status_code==200 and r.json()['n']==196,r.status_code)
   r=c.get('/api/knowledge/core');j=r.json();check('Core factors and methods',r.status_code==200 and len(j['factors'])==59 and sum(x['review_frequency'] for x in j['factors'])==1424 and sum(x['n'] for x in j['methods']['methods'])==452)
   r=c.get('/api/knowledge/sectors');ss=r.json()['sectors'];check('Six sectors',r.status_code==200 and len(ss)==6 and sum(s['study_count'] for s in ss)==196)
   for s in ss:
    r=c.get('/api/knowledge/sector/'+s['slug']);check('Sector '+s['slug'],r.status_code==200 and r.json()['study_count']==s['study_count'])
   r=c.get('/api/demo/merced');j=r.json();check('Merced reference',r.status_code==200 and j['reference_provenance']['run_hash']=='30d89fc26f1b3071' and len(j['sites']['features'])==10)
   r=c.post('/api/projects',json={'title':'Loopback verification'});j=r.json();check('Create isolated project',r.status_code==200 and bool(j.get('project_token')))
   pid=j['project_id'];token=j['project_token'];url='/api/projects/'+pid
   check('Reject missing project token',c.get(url).status_code==403)
   check('Reject incorrect project token',c.get(url,headers={'X-Project-Token':'invalid'}).status_code==403)
   r=c.get(url,headers={'X-Project-Token':token});check('Authorized project access without token disclosure',r.status_code==200 and 'project_token' not in r.json() and 'access_token_sha256' not in r.json())
   check('Delete isolated project',c.delete(url,headers={'X-Project-Token':token}).status_code==204)
 finally:
  p.terminate();p.wait(timeout=10)
result={'scope':'loopback HTTP only; no browser, external provider or hosted access','passed':sum(x['pass'] for x in checks),'total':len(checks),'checks':checks}
pathlib.Path(__file__).with_name('local_http_verification.json').write_text(json.dumps(result,indent=2));print(result['passed'],result['total']);print([x for x in checks if not x['pass']]);assert result['passed']==result['total']
