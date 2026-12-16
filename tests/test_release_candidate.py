"""Public candidate integration checks, including the no-key synthetic exercise."""
from pathlib import Path
import json
from fastapi.testclient import TestClient
from backend.app import app
from backend.project_store import delete_project

ROOT=Path(__file__).resolve().parents[1]
client=TestClient(app)


def test_guided_example_through_public_api():
    p=client.post('/api/projects',json={'title':'Synthetic guided exercise'}).json()
    pid=p['project_id']; headers={'X-Project-Token':p['project_token']}
    try:
        files=[]
        for name in ['study_area.geojson','screening.geojson']:
            static=client.get('/assets/examples/'+name)
            assert static.status_code==200
            response=client.post('/api/upload',headers=headers,data={'project_id':pid},files={'file':(name,static.content,'application/geo+json')})
            assert response.status_code==200,response.text
            d=response.json(); assert d.get('gis') and not d.get('warning'),d
            assert 'path' not in d['gis']
            files.append(d)
        area={'display_name':'Synthetic area','geojson':files[0]['geojson']['features'][0]['geometry'],'source':'Synthetic teaching input'}
        u=files[1]; base={'dataset':u['name'],'stored_path':u['stored_path'],'layer':u['gis']['layers'][0]['layer'],'accepted':False}
        fs=[{'code':'SAMPLE-DEMAND','name':'Illustrative demand','role':'criterion','weight':1}]
        cs=[{'name':'Illustrative eligibility','rule':'screening >= 1','basis':'Synthetic teaching assumption'}]
        bs=[{**base,'target_type':'factor','target_code':'SAMPLE-DEMAND','target_name':'Illustrative demand','operation':'vector_field','field':'demand','direction':'benefit'}, {**base,'target_type':'constraint','target_name':'Illustrative eligibility','operation':'field_threshold','field':'screening','operator':'>=','value':1}]
        context={'question':'Synthetic facility exercise','sector':'transport_hubs','decision_output':'sites','area':area,'factors':fs,'constraints':cs,'bindings':bs,'extra':{'execution_settings':{'candidate_count':3,'grid_size_m':250,'min_separation_m':300}}}
        payload={'project_id':pid,'profile':'generic_bound','engine':'local','context':context}
        assert client.post('/api/execution/run',json=payload,headers=headers).status_code==422
        for b in bs:b['accepted']=True
        assert client.post('/api/bindings/validate',json=context).json()['ready']
        assert not client.post('/api/execution/compile',json=context).json()['unresolved']
        fs[0]['weight']=0.8
        assert client.post('/api/execution/run',json=payload,headers=headers).status_code==422
        fs[0]['weight']=1
        result=client.post('/api/execution/run',json=payload,headers=headers)
        assert result.status_code==200,result.text[:1000]
        d=result.json(); m=d['metrics']; assert m['selected_count']==3 and 0<m['eligible_cell_count']<m['analysis_cell_count']
        assert len(d['layers']['selected_sites']['features'])==3
        assert d['artifacts']
        for a in d['artifacts']:
            url=f'/api/projects/{pid}/outputs/{a["filename"]}'
            assert client.get(url).status_code==403
            assert client.get(url,headers=headers).status_code==200
        context['decision_output']='route'
        assert client.post('/api/execution/run',headers=headers,json=payload).status_code==422
    finally: delete_project(pid,p['project_token'])


def test_validation_errors_do_not_echo_secret_values():
    secret='synthetic-key-for-error-handling-check'
    r=client.post('/api/ai',json={'provider':'openai','api_key':{'unexpected':secret}})
    assert r.status_code==422 and secret not in r.text


def test_invalid_bbox_rejected_before_external_request():
    p=client.post('/api/projects',json={'title':'Bounding box guard'}).json()
    try:
        r=client.post('/api/open-data/osm',headers={'X-Project-Token':p['project_token']},json={'project_id':p['project_id'],'area':{'boundingbox':[10,5,20,25]},'theme':'roads'})
        assert r.status_code==422
    finally:delete_project(p['project_id'],p['project_token'])


def test_merced_live_tie_policy_and_frozen_reference_via_api():
    ref=client.get('/api/demo/merced').json(); p=client.post('/api/projects',json={'title':'Merced reference replay'}).json()
    try:
        d=client.post('/api/execution/run',headers={'X-Project-Token':p['project_token']},json={'project_id':p['project_id'],'profile':'merced_ev','engine':'local','context':{'extra':{'demo':'merced'}}})
        assert d.status_code==200,d.text[:1000]
        assert ref['reference_provenance']['run_hash']=='30d89fc26f1b3071'
        run=d.json();assert run['run_hash']!=ref['reference_provenance']['run_hash']
        assert run['selection_provenance']['tie_policy']=='score-descending-cell-id-ascending-v1'
        assert run['selection_provenance']['initial_cell_ids']==[2119,2446,2128,2646,2694]
        assert run['selection_provenance']['revised_cell_ids']==[2381,2646,2056,2706,2441]
        assert run['metrics']['analysis_cell_count']==1524 and run['metrics']['negative_cnim2_cells']==77
        assert run['metrics']['live_revised']['infeasible_assigned_share_pct']==0
    finally:delete_project(p['project_id'],p['project_token'])
