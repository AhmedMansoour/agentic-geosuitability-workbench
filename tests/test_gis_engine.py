from backend.gis_engine import GIS_AVAILABLE, merced_pipeline
from backend.project_store import create_project, delete_project, load_manifest


def test_project_store_creates_manifest():
    p=create_project('test')
    try:
        loaded=load_manifest(p['project_id'])
        assert loaded['project_id']==p['project_id']
        assert loaded['title']=='test'
    finally:
        delete_project(p['project_id'],p['project_token'])


def test_merced_live_execution():
    if not GIS_AVAILABLE:
        return
    r=merced_pipeline()
    assert r['status']=='completed'
    assert r['engine']=='local_geopandas'
    assert len(r['layers']['live_initial_sites']['features'])==5
    assert len(r['layers']['live_revised_sites']['features'])==5
    check=next(x for x in r['lineage'] if x['id']=='check')
    assert check['outputs']['initial_pass'] is False
    assert check['outputs']['revised_pass'] is True
    assert r['metrics']['live_initial']['infeasible_assigned_demand'] > 0
    assert r['metrics']['live_revised']['infeasible_assigned_demand'] == 0
