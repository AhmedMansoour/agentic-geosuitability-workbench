"""Exercise the complete deterministic workflows over HTTP. Uses only synthetic/bundled data.
Run without arguments for a loopback service, or specify an approved deployed base URL.
No external model keys, geocoding or OSM acquisition are used. Every created test project is deleted.
"""
from pathlib import Path
import argparse, json, os, sys, socket, subprocess, time, tempfile
import httpx

ROOT=Path(__file__).resolve().parents[1]
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--base-url',help='Approved existing service URL')
parser.add_argument('--report',type=Path,default=Path('workflow_verification.json'))
a=parser.parse_args(); server=None; log=None; records=[]; result={}

def check(name,condition,detail=None):
    records.append({'check':name,'passed':bool(condition),'detail':detail})
    print(('PASS ' if condition else 'FAIL ')+name,flush=True)
    if not condition:raise AssertionError(name)

try:
    if a.base_url:
        base=a.base_url.rstrip('/')
        if not base.startswith(('https://','http://127.0.0.1:','http://localhost:')):raise ValueError('Use an HTTPS deployment or loopback URL.')
    else:
        with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
        base=f'http://127.0.0.1:{port}';log=tempfile.TemporaryFile(mode='w+b')
        server=subprocess.Popen([sys.executable,'-m','uvicorn','backend.app:app','--host','127.0.0.1','--port',str(port)],cwd=ROOT,env={**os.environ,'ALLOWED_HOSTS':'127.0.0.1,localhost'},stdout=log,stderr=log)
    with httpx.Client(base_url=base,timeout=90,trust_env=False) as c:
        for _ in range(100 if server else 1):
            try:h=c.get('/api/health');break
            except httpx.TransportError:time.sleep(.1)
        else:raise RuntimeError('Service is unavailable.')
        check('Candidate health and exact knowledge counts',h.status_code==200 and h.json()['version']=='1.1.0rc9' and h.json()['study_factor_incidences']==1424 and h.json()['study_method_incidences']==452,h.json())
        for path in ['/','/paper-case','/static/app.js','/static/styles.css']:
            r=c.get(path);check('Serve '+path,r.status_code==200 and len(r.content)>100)
        projects=[]
        def project(title):
            response=c.post('/api/projects',json={'title':title});response.raise_for_status();p=response.json();pid=p['project_id'];headers={'X-Project-Token':p['project_token']};projects.append((pid,headers));return pid,headers
        try:
            pid,headers=project('Verification: synthetic exercise'); other,other_headers=project('Verification: isolation and Merced')
            check('Anonymous projects isolated',c.get('/api/projects/'+pid,headers=other_headers).status_code==403)
            ups=[]
            for name in ['study_area.geojson','screening.geojson']:
                static=c.get('/assets/examples/'+name);check('Synthetic input '+name,static.status_code==200)
                r=c.post('/api/upload',data={'project_id':pid},files={'file':(name,static.content,'application/geo+json')},headers=headers);check('Inspect '+name,r.status_code==200 and r.json().get('gis') and not r.json().get('warning'));ups.append(r.json())
            area={'display_name':'Synthetic area','geojson':ups[0]['geojson']['features'][0]['geometry'],'source':'Synthetic teaching input'}
            u=ups[1];common={'dataset':u['name'],'stored_path':u['stored_path'],'layer':u['gis']['layers'][0]['layer'],'accepted':False}
            fs=[{'code':'SAMPLE-DEMAND','name':'Illustrative demand','role':'criterion','weight':1}];cs=[{'name':'Illustrative eligibility','rule':'screening >= 1','basis':'Synthetic teaching assumption'}]
            bs=[{**common,'target_type':'factor','target_code':'SAMPLE-DEMAND','target_name':'Illustrative demand','operation':'vector_field','field':'demand','direction':'benefit'}, {**common,'target_type':'constraint','target_name':'Illustrative eligibility','operation':'field_threshold','field':'screening','operator':'>=','value':1}]
            context={'question':'Synthetic facility exercise','sector':'transport_hubs','decision_output':'sites','area':area,'factors':fs,'constraints':cs,'bindings':bs,'extra':{'execution_settings':{'candidate_count':3,'grid_size_m':250,'min_separation_m':300}}};payload={'project_id':pid,'profile':'generic_bound','engine':'local','context':context}
            run=lambda: c.post('/api/execution/run',json=payload,headers=headers)
            check('Unaccepted bindings block execution',run().status_code==422)
            for b in bs:b['accepted']=True
            check('Explicit bindings validated',c.post('/api/bindings/validate',json=context).json()['ready'])
            check('Typed workflow compiled',not c.post('/api/execution/compile',json=context).json()['unresolved'])
            fs[0]['weight']=0.8;check('Non-normalized weights block execution',run().status_code==422);fs[0]['weight']=1
            r=run();check('General GIS executed',r.status_code==200,r.status_code);d=r.json();m=d['metrics'];result['synthetic_metrics']=m
            check('Three eligible sites selected',m['selected_count']==3 and 0<m['eligible_cell_count']<m['analysis_cell_count'],m)
            for artifact in d['artifacts']:
                path=f'/api/projects/{pid}/outputs/{artifact["filename"]}'
                check('Protected '+artifact['type'],c.get(path).status_code==403 and c.get(path,headers=other_headers).status_code==403 and c.get(path,headers=headers).status_code==200)
            cross={**payload,'project_id':other};check('Cross-project binding denied',c.post('/api/execution/run',headers=other_headers,json=cross).status_code==422)
            context['decision_output']='route';check('Unsupported output rejected',run().status_code==422);context['decision_output']='sites'
            r=c.post('/api/check/decision',json=context);check('Decision-state rules returned',r.status_code==200 and 'checks' in r.json())
            ref=c.get('/api/demo/merced').json();r=c.post('/api/execution/run',headers=other_headers,json={'project_id':other,'profile':'merced_ev','engine':'local','context':{'extra':{'demo':'merced'}}});check('Merced live GIS executed',r.status_code==200);d=r.json();result['merced_run_hash']=d['run_hash'];result['merced_metrics']=d['metrics'];check('Frozen Merced reference retained',ref['reference_provenance']['run_hash']=='30d89fc26f1b3071' and d['run_hash']!=ref['reference_provenance']['run_hash'],d['run_hash']);check('Merced canonical live selection',d['selection_provenance']['tie_policy']=='score-descending-cell-id-ascending-v1' and d['selection_provenance']['initial_cell_ids']==[2119,2446,2128,2646,2694] and d['selection_provenance']['revised_cell_ids']==[2381,2646,2056,2706,2441],d['selection_provenance']);check('Merced analysis population and constraint compliance',d['metrics']['analysis_cell_count']==1524 and d['metrics']['negative_cnim2_cells']==77 and d['metrics']['live_revised']['infeasible_assigned_share_pct']==0);check('Merced canonical live numerical agreement',abs(d['metrics']['live_initial']['mean_distance_m']-1539.6295786434819)<1e-7 and abs(d['metrics']['live_revised']['mean_distance_m']-1724.7085632909436)<1e-7,d['metrics'])
        finally:
            for pid,headers in projects:
                r=c.delete('/api/projects/'+pid,headers=headers);check('Delete isolated test workspace',r.status_code==204)
except Exception as exc:
    records.append({'check':'Verification stopped','passed':False,'detail':str(exc)})
finally:
    if server:server.terminate();server.wait(timeout=10)
    if log:log.close()
    result.update({'scope':'deployed HTTP API' if a.base_url else 'loopback HTTP API','checks':records,'passed':sum(x['passed'] for x in records),'total':len(records)})
    a.report.write_text(json.dumps(result,indent=2));print(f"{result['passed']}/{result['total']} checks passed")
    sys.exit(0 if records and all(x['passed'] for x in records) else 1)
