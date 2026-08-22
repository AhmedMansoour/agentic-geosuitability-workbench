from pathlib import Path
import json
import geopandas as gpd
from shapely.geometry import box

from backend.bindings import validate_bindings
from backend.generic_pipeline import generic_pipeline

ROOT=Path(__file__).resolve().parents[1]

def test_binding_validation_and_generic_pipeline(tmp_path):
    # Put deterministic synthetic inputs under the repository root because project
    # bindings intentionally use repository-relative stored paths.
    d=ROOT/'runtime'/'test_generic'
    d.mkdir(parents=True,exist_ok=True)
    src=d/'criterion.geojson'
    g=gpd.GeoDataFrame({'value':[10.0,20.0]},geometry=[box(0,0,5000,10000),box(5000,0,10000,10000)],crs='EPSG:3857')
    g.to_crs(4326).to_file(src,driver='GeoJSON')
    rel=str(src.relative_to(ROOT)).replace('\\','/')
    factors=[{'code':'F1','name':'Synthetic benefit','role':'criterion','weight':1.0}]
    bindings=[{'target_type':'factor','target_code':'F1','target_name':'Synthetic benefit','stored_path':rel,'dataset':'criterion.geojson','layer':'criterion','field':'value','operation':'vector_field','direction':'benefit','accepted':True}]
    v=validate_bindings(factors,[],bindings)
    assert v['ready'] is True
    # AOI stored in WGS84, as it is after geocoding in the UI.
    aoi=gpd.GeoSeries([box(0,0,10000,10000)],crs='EPSG:3857').to_crs(4326).iloc[0]
    context={'area':{'geojson':json.loads(gpd.GeoSeries([aoi],crs=4326).to_json())['features'][0]['geometry'],'source':'test'},'factors':factors,'constraints':[],'bindings':bindings,'extra':{'execution_settings':{'grid_size_m':2000,'candidate_count':2,'min_separation_m':2000}}}
    result=generic_pipeline(context,output_dir=tmp_path)
    assert result['status']=='completed'
    assert result['profile']=='generic_bound'
    assert result['metrics']['criteria_count']==1
    assert result['metrics']['selected_count']==2
    assert len(result['layers']['selected_sites']['features'])==2
