from __future__ import annotations
from pathlib import Path
from typing import Any
import asyncio
from contextlib import asynccontextmanager, suppress
import logging
import math
import csv
import io
import json
import os
import re
import time
import zipfile

import httpx
from fastapi import FastAPI, UploadFile, File, Form, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.exceptions import RequestValidationError
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware
from pydantic import BaseModel, Field

from .ai_providers import complete, AIProviderError
from .rules import infer_sector, recommend_factors, recommend_workflow, weighting_guidance, critic, diagnose, revision_plan
from .execution import compile_execution_plan
from .bindings import propose_bindings, validate_bindings
from .generic_pipeline import generic_pipeline
from .project_store import (
    ProjectAccessError,
    PROJECT_TTL_HOURS,
    add_run,
    create_project,
    cleanup_expired_projects,
    delete_project,
    project_path,
    require_project,
    save_upload,
)
from .security import allowed_hosts, enforce_rate_limit, project_token
from .gis_engine import GIS_AVAILABLE, GISExecutionError, inspect_vector, merced_pipeline
from .raster_engine import RASTER_AVAILABLE, RasterExecutionError, inspect_raster

ROOT=Path(__file__).resolve().parents[1]
K=ROOT/'knowledge'/'core'
APP_VERSION='1.1.0rc9'
MAX_UPLOAD_BYTES=max(1,int(os.getenv('MAX_UPLOAD_MB','25')))*1024*1024
MAX_ARCHIVE_BYTES=max(MAX_UPLOAD_BYTES,int(os.getenv('MAX_ARCHIVE_UNCOMPRESSED_MB','200'))*1024*1024)
MAX_OPEN_DATA_BYTES=max(1,int(os.getenv('MAX_OPEN_DATA_MB','20')))*1024*1024
ALLOWED_UPLOAD_EXTENSIONS={'.geojson','.json','.csv','.gpkg','.zip','.tif','.tiff','.pdf','.docx','.txt','.md'}
_GEOCODE_CACHE:dict[str,tuple[float,Any]]={}
_GEOCODE_LOCK=asyncio.Lock()
_LAST_NOMINATIM_CALL=0.0

def loadj(name): return json.loads((K/name).read_text(encoding='utf-8'))
MANIFEST=loadj('review_manifest.json')
REGISTRY=loadj('factor_registry_59.json')['factors']
REL=loadj('factor_relationships.json')
METHODS=loadj('method_registry.json')
METHOD_REL=loadj('method_relationships.json')
CHECKS=loadj('checking_registry.json')
OPS=loadj('workflow_operations.json')
STUDIES=loadj('study_index.json')
FACTOR_SUPPORT=loadj('factor_support.json')['factors']
EVIDENCE_SIGNALS=loadj('study_evidence_signals.json')

async def _retention_sweep():
    while True:
        await asyncio.sleep(60)
        try:
            await asyncio.to_thread(cleanup_expired_projects)
        except OSError:
            logging.getLogger(__name__).exception('Periodic project cleanup failed')


@asynccontextmanager
async def lifespan(_app):
    await asyncio.to_thread(cleanup_expired_projects)
    task = asyncio.create_task(_retention_sweep())
    try:
        yield
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task


app=FastAPI(
    lifespan=lifespan,
    title='Agentic GeoSuitability Workbench',
    version=APP_VERSION,
    description='Public research application for reliable, traceable, and revisable spatial suitability decisions with explicit data binding and deterministic GIS execution.',
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)
app.add_middleware(TrustedHostMiddleware,allowed_hosts=allowed_hosts())

@app.exception_handler(RequestValidationError)
async def sanitized_validation_error(request: Request, exc: RequestValidationError):
    return JSONResponse(status_code=422, content={'detail': [{'loc': list(e['loc']), 'msg': e['msg'], 'type': e['type']} for e in exc.errors()]})


class AIRequest(BaseModel):
    provider:str='demo'; model:str=''; api_key:str|None=None; base_url:str|None=None; task:str='planning'; question:str=''; context:dict[str,Any]=Field(default_factory=dict)
class ContextRequest(BaseModel):
    question:str=''; sector:str|None=None; area:dict[str,Any]|None=None; factors:list[dict[str,Any]]=Field(default_factory=list); constraints:list[dict[str,Any]]=Field(default_factory=list); uploads:list[dict[str,Any]]=Field(default_factory=list); bindings:list[dict[str,Any]]=Field(default_factory=list); decision_output:str=''; extra:dict[str,Any]=Field(default_factory=dict)
class DiagnoseRequest(BaseModel):
    issue:dict[str,Any]; context:dict[str,Any]=Field(default_factory=dict)
class RevisionRequest(BaseModel):
    diagnosis:dict[str,Any]
class BindingRequest(BaseModel):
    factors:list[dict[str,Any]]=Field(default_factory=list)
    constraints:list[dict[str,Any]]=Field(default_factory=list)
    uploads:list[dict[str,Any]]=Field(default_factory=list)
    bindings:list[dict[str,Any]]=Field(default_factory=list)
class OpenDataRequest(BaseModel):
    project_id:str
    area:dict[str,Any]
    theme:str
class ProjectCreateRequest(BaseModel):
    title:str|None=None
class ExecutionRunRequest(BaseModel):
    project_id:str
    engine:str='local'
    profile:str|None=None
    mode:str='both'
    context:dict[str,Any]=Field(default_factory=dict)


def _require_project(request:Request,project_id:str):
    try:
        return require_project(project_id,project_token(request))
    except ProjectAccessError as exc:
        raise HTTPException(403,str(exc)) from exc


async def _read_bounded_upload(file:UploadFile)->bytes:
    chunks=[]
    total=0
    while True:
        chunk=await file.read(1024*1024)
        if not chunk:
            break
        total+=len(chunk)
        if total>MAX_UPLOAD_BYTES:
            raise HTTPException(413,f'Uploaded files are limited to {MAX_UPLOAD_BYTES//(1024*1024)} MB.')
        chunks.append(chunk)
    return b''.join(chunks)


def _validate_zip_upload(raw:bytes)->None:
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            members=archive.infolist()
            if len(members)>250:
                raise HTTPException(422,'The ZIP archive contains too many files for the public service.')
            total=sum(item.file_size for item in members)
            compressed=sum(max(1,item.compress_size) for item in members)
            if total>MAX_ARCHIVE_BYTES or total/max(1,compressed)>200:
                raise HTTPException(422,'The ZIP archive exceeds safe expansion limits.')
            for item in members:
                path=Path(item.filename)
                if path.is_absolute() or '..' in path.parts:
                    raise HTTPException(422,'The ZIP archive contains an unsafe path.')
    except zipfile.BadZipFile as exc:
        raise HTTPException(422,'The uploaded ZIP file is invalid.') from exc


@app.middleware('http')
async def add_public_service_headers(request:Request,call_next):
    response=await call_next(request)
    response.headers['X-Content-Type-Options']='nosniff'
    response.headers['X-Frame-Options']='DENY'
    response.headers['Referrer-Policy']='strict-origin-when-cross-origin'
    response.headers['Permissions-Policy']='camera=(), microphone=(), geolocation=()'
    response.headers['Content-Security-Policy']=(
        "default-src 'self'; "
        "script-src 'self'; "
        "style-src 'self' 'unsafe-inline'; "
        "font-src 'self' data:; "
        "img-src 'self' data: blob: https://*.tile.openstreetmap.org; "
        "connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
    )
    if request.url.path.startswith(('/api/ai','/api/upload','/api/projects','/api/execution')):
        response.headers['Cache-Control']='no-store'
    return response


@app.get('/api/health')
def health(): return {'ok':True,'version':APP_VERSION,'release_mode':'public-source-candidate','paper_count':MANIFEST['paper_count'],'harmonized_factors':59,'study_factor_incidences':MANIFEST['study_factor_incidences'],'study_method_incidences':MANIFEST['study_method_incidences'],'knowledge_version':MANIFEST['version'],'insufficient_factor_method_cells':MANIFEST['insufficient_factor_method_cells'],'knowledge_mode':'curated-review','gis_available':GIS_AVAILABLE,'raster_available':RASTER_AVAILABLE,'execution_mode':'typed-deterministic-with-explicit-bindings','anonymous_project_retention_hours':PROJECT_TTL_HOURS,'max_upload_mb':MAX_UPLOAD_BYTES//(1024*1024)}

@app.post('/api/projects')
def new_project(req:ProjectCreateRequest,request:Request):
    enforce_rate_limit(request,'project')
    return create_project(req.title)

@app.get('/api/projects/{project_id}')
def get_project(project_id:str,request:Request):
    return _require_project(request,project_id)

@app.delete('/api/projects/{project_id}',status_code=204)
def remove_project(project_id:str,request:Request):
    _require_project(request,project_id)
    try: delete_project(project_id,project_token(request))
    except ProjectAccessError as exc: raise HTTPException(403,str(exc)) from exc
    return None

@app.get('/api/projects/{project_id}/outputs')
def project_outputs(project_id:str,request:Request):
    _require_project(request,project_id)
    try: out=project_path(project_id)/'outputs'
    except FileNotFoundError: raise HTTPException(404,'Project not found')
    files=[]
    for f in sorted(out.glob('*')):
        if f.is_file(): files.append({'filename':f.name,'bytes':f.stat().st_size,'download':f'/api/projects/{project_id}/outputs/{f.name}'})
    return {'project_id':project_id,'files':files}

@app.get('/api/projects/{project_id}/outputs/{filename}')
def download_project_output(project_id:str,filename:str,request:Request):
    _require_project(request,project_id)
    try: out=(project_path(project_id)/'outputs').resolve()
    except FileNotFoundError: raise HTTPException(404,'Project not found')
    target=(out/Path(filename).name).resolve()
    if target.parent!=out or not target.exists() or not target.is_file(): raise HTTPException(404,'Output not found')
    return FileResponse(target,filename=target.name)

@app.get('/api/execution/capabilities')
def execution_capabilities():
    return {
      'local_vector':GIS_AVAILABLE,
      'local_raster':RASTER_AVAILABLE,
      'postgis':'optional adapter; configure POSTGIS_URL and install psycopg',
      'gis_cloud':'optional authenticated bridge; configure GIS_CLOUD_BRIDGE_URL',
      'generic_local':'enabled when every criterion and mandatory constraint has an accepted explicit project data binding',
      'principle':'The accepted typed decision state controls deterministic execution. The workbench proposes bindings but never accepts them automatically; unresolved data semantics remain blocked.'
    }

@app.get('/api/knowledge/core')
def core(): return {'manifest':MANIFEST,'factors':REGISTRY,'methods':METHODS,'checks':CHECKS,'operations':OPS}

@app.get('/api/knowledge/factors')
def factors(sector:str|None=None,domain:str|None=None,q:str|None=None):
    data=REGISTRY
    if domain: data=[f for f in data if f['domain_code'].lower()==domain.lower() or domain.lower() in f['domain'].lower()]
    if q:
        qq=q.lower(); data=[f for f in data if qq in (f['name']+' '+f['labels']+' '+f['boundary']).lower()]
    if sector:
        data=sorted(data,key=lambda f:(-f.get('sector_counts',{}).get(sector,0),-f.get('review_frequency',0),f['name']))
    return {'n':len(data),'factors':data}

@app.get('/api/knowledge/factor/{code}')
def factor(code:str):
    f=next((x for x in REGISTRY if x['code'].lower()==code.lower()),None)
    if not f: raise HTTPException(404,'Factor not found')
    pairs=[p for p in REL['pairs'] if p['factor_a']==f['name'] or p['factor_b']==f['name']]
    pairs=sorted(pairs,key=lambda x:abs(float(x.get('phi') or 0)),reverse=True)[:25]
    return {'factor':f,'supporting_studies':FACTOR_SUPPORT.get(f['name'],[])[:60],'support_count':len(FACTOR_SUPPORT.get(f['name'],[])),'relationships':pairs,'boundary':REL['interpretive_boundary']}

@app.get('/api/knowledge/relationships')
def relationships(min_phi:float=0.15,limit:int=180):
    pairs=[p for p in REL['pairs'] if abs(float(p.get('phi') or 0))>=min_phi]
    pairs=sorted(pairs,key=lambda x:abs(float(x.get('phi') or 0)),reverse=True)[:limit]
    return {'pairs':pairs,'interpretive_boundary':REL['interpretive_boundary']}

@app.get('/api/knowledge/methods')
def methods(): return {'methods':METHODS['methods'],'relationships':METHOD_REL}

@app.get('/api/knowledge/checks')
def checks(): return CHECKS

@app.get('/api/knowledge/evidence-signals')
def evidence_signals(limit:int=MANIFEST['paper_count']):
    return {'method_note':EVIDENCE_SIGNALS.get('method_note'),'coverage':EVIDENCE_SIGNALS.get('coverage'),'papers':EVIDENCE_SIGNALS.get('papers',[])[:limit]}

@app.get('/api/knowledge/studies')
def studies(sector:str|None=None,limit:int=MANIFEST['paper_count']):
    ss=STUDIES['studies']
    if sector: ss=[s for s in ss if s['sector'].lower()==sector.lower() or s['sector_short'].lower()==sector.lower()]
    return {'n':len(ss),'studies':ss[:limit]}

@app.get('/api/knowledge/sectors')
def sectors():
    out=[]
    for s in MANIFEST['sectors']:
        p=ROOT/'knowledge'/'sectors'/f"{s['slug']}.json"
        d=json.loads(p.read_text(encoding='utf-8'))
        out.append({'slug':d['slug'],'name':d['name'],'study_count':d['study_count'],'top_factors':d['top_harmonized_factors'][:8],'methods':d['method_signals'][:6]})
    return {'sectors':out}

@app.get('/api/knowledge/sector/{slug}')
def sector(slug:str):
    if slug not in {s['slug'] for s in MANIFEST['sectors']}: raise HTTPException(404,'Sector not found')
    p=ROOT/'knowledge'/'sectors'/f'{slug}.json'
    if not p.exists(): raise HTTPException(404,'Sector not found')
    return json.loads(p.read_text(encoding='utf-8'))

@app.post('/api/recommend/factors')
def rec_factors(req:ContextRequest):
    sector=req.sector or infer_sector(req.question)
    fields=[x for u in req.uploads for x in (u.get('fields') or [])]
    return {'sector':sector,'factors':recommend_factors(REGISTRY,req.question,sector,12,fields),'basis':['authoritative 59-factor glossary',f"{MANIFEST['paper_count']}-study documented incidence matrix",'selected sector profile','current planner question'],'boundary':'Suggestions support retrieval and completeness. They do not establish local necessity, weights, thresholds, or criterion and constraint roles.'}

@app.post('/api/recommend/workflow')
def rec_workflow(req:ContextRequest):
    d=req.model_dump(); d['question']=req.question
    return recommend_workflow(d)

@app.post('/api/recommend/weights')
def rec_weights(req:ContextRequest): return weighting_guidance(req.model_dump())




@app.post('/api/open-data/osm')
async def fetch_osm(req:OpenDataRequest,request:Request):
    """Fetch a deliberately bounded OSM screening layer through Overpass."""
    enforce_rate_limit(request,'open_data')
    _require_project(request,req.project_id)
    bb=(req.area or {}).get('boundingbox') or []
    if len(bb)!=4:
        raise HTTPException(422,'A geocoded bounding box is required before open-data acquisition.')
    try:
        south,north,west,east=map(float,bb)
    except Exception:
        raise HTTPException(422,'Invalid study-area bounding box.')
    if not all(math.isfinite(v) for v in (south,north,west,east)) or not (-90<=south<north<=90 and -180<=west<east<=180):
        raise HTTPException(422,'The bounding box must contain finite ordered WGS84 coordinates.')
    span=abs(north-south)*abs(east-west)
    if span>12:
        raise HTTPException(422,'The selected administrative area is too large for responsible direct Overpass acquisition. Use a more specific study area or attach a prepared regional dataset.')
    if req.theme=='roads':
        q=f'[out:json][timeout:80];way["highway"~"motorway|trunk|primary|secondary|tertiary"]({south},{west},{north},{east});out geom;'
        fname='osm_major_roads.geojson'; source_note='OpenStreetMap major-road screening layer via Overpass'
    elif req.theme=='landuse':
        q=f'[out:json][timeout:80];way["landuse"]({south},{west},{north},{east});out geom;'
        fname='osm_landuse.geojson'; source_note='OpenStreetMap land-use screening layer via Overpass'
    else:
        raise HTTPException(400,'Unsupported OSM theme.')
    # Public research applications use the documented Private.coffee instance.
    # Never automatically retry a rate-limited upstream or substitute data silently.
    endpoint='https://overpass.private.coffee/api/interpreter'
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(90.0,connect=10.0)) as c:
            r=await c.post(endpoint,data={'data':q},headers={'User-Agent':f'AgenticGeoSuitabilityWorkbench/{APP_VERSION} public research service'})
    except httpx.RequestError as exc:
        raise HTTPException(503,'OpenStreetMap acquisition is temporarily unavailable. Upload a prepared screening layer instead.') from exc
    if r.status_code==429:
        raise HTTPException(503,'The OpenStreetMap provider is rate limiting requests. Upload a prepared screening layer or retry later.')
    if r.status_code>=400:
        raise HTTPException(502,f'Overpass request failed with status {r.status_code}. Upload a prepared screening layer instead.')
    if len(r.content)>MAX_OPEN_DATA_BYTES:
        raise HTTPException(422,'The returned open-data layer is too large for the public service. Attach a prepared regional dataset instead.')
    try:
        data=r.json()
        if not isinstance(data,dict) or not isinstance(data.get('elements'),list) or data.get('remark'):
            raise ValueError('Incomplete or invalid Overpass response')
    except ValueError as exc:
        raise HTTPException(502,'The OpenStreetMap provider returned an invalid or incomplete response. Upload a prepared screening layer instead.') from exc
    feats=[]
    for el in data.get('elements',[]):
        if len(feats)>=25000:
            raise HTTPException(422,'The open-data result exceeds the public-service feature limit. Use a smaller study area.')
        coords=[[float(x['lon']),float(x['lat'])] for x in el.get('geometry',[]) if 'lon' in x and 'lat' in x]
        if len(coords)<2: continue
        tags=el.get('tags') or {}; closed=len(coords)>=4 and coords[0]==coords[-1]
        geom={'type':'Polygon','coordinates':[coords]} if req.theme=='landuse' and closed else {'type':'LineString','coordinates':coords}
        props={'osm_id':el.get('id'),**tags}
        feats.append({'type':'Feature','properties':props,'geometry':geom})
    if not feats:
        raise HTTPException(422,f'No {req.theme} features were returned for this area.')
    fc={'type':'FeatureCollection','features':feats}
    raw=json.dumps(fc,ensure_ascii=False).encode('utf-8')
    pid=req.project_id
    saved=save_upload(pid,fname,raw,{'extension':'.geojson','planner_supplied':False,'open_data_source':source_note,'open_data_endpoint':endpoint})
    path=ROOT/saved['relative_path']; gis=inspect_vector(path) if GIS_AVAILABLE else None
    if gis: gis.pop('path',None)
    fields=sorted({k for f in feats[:200] for k in (f.get('properties') or {})})
    return {'project_id':pid,'name':fname,'type':'OpenStreetMap vector data','feature_count':len(feats),'fields':fields,'geojson':fc,'gis':gis,'stored_path':saved['relative_path'],'sha256':saved['sha256'],'provenance':'OpenStreetMap via Overpass','source_endpoint':endpoint,'note':source_note+'. Coverage and completeness must be evaluated for the current planning use.'}

@app.post('/api/bindings/propose')
def binding_proposals(req:BindingRequest):
    return propose_bindings(req.factors,req.constraints,req.uploads)

@app.post('/api/bindings/validate')
def binding_validation(req:BindingRequest):
    return validate_bindings(req.factors,req.constraints,req.bindings)

@app.post('/api/execution/compile')
def compile_plan(req:ContextRequest):
    wf=recommend_workflow(req.model_dump())
    return compile_execution_plan(wf,req.factors,req.constraints,req.bindings).model_dump()

@app.post('/api/check/decision')
def check_decision(req:ContextRequest): return critic(req.model_dump())

@app.post('/api/diagnose')
def diagnose_issue(req:DiagnoseRequest): return diagnose(req.issue,req.context)

@app.post('/api/revise')
def revise(req:RevisionRequest): return revision_plan(req.diagnosis)

@app.get('/api/demo/merced')
def merced():
    def load(name): return json.loads((ROOT/'data'/'merced'/name).read_text(encoding='utf-8'))
    metrics=[]
    with (ROOT/'data'/'merced'/'verified_reference_metrics.csv').open(encoding='utf-8-sig') as f:
        metrics=list(csv.DictReader(f))
    return {'sb1000':load('sb1000.geojson'),'edge':load('edge.geojson'),'sites':load('verified_reference_sites.geojson'),'reference_provenance':load('verified_reference_manifest.json'),'published_metrics':metrics,'publication_figure':'/assets/merced/verified_reference_figure.png','decision_logic':{'initial':{'D1':0.55,'D2':0.25,'G1':0.20,'G1_role':'criterion'},'revised':{'D1':0.70,'D2':0.30,'G1_role':'mandatory constraint','G1_rule':'CNIM2 >= 0'},'note':'0.70 and 0.30 are fixed rounded weights in the verified local controlled corrected run, not exact normalization of 0.55 and 0.25.'}}

@app.get('/api/geocode')
async def geocode(request:Request,q:str=Query(...,min_length=2,max_length=160)):
    global _LAST_NOMINATIM_CALL
    enforce_rate_limit(request,'geocode')
    key=re.sub(r'\s+',' ',q.strip().lower())
    cached=_GEOCODE_CACHE.get(key)
    if cached and time.monotonic()-cached[0]<3600:
        return cached[1]
    headers={'User-Agent':f'AgenticGeoSuitabilityWorkbench/{APP_VERSION} public research service'}
    async with _GEOCODE_LOCK:
        wait=max(0.0,1.05-(time.monotonic()-_LAST_NOMINATIM_CALL))
        if wait:
            await asyncio.sleep(wait)
        async with httpx.AsyncClient(timeout=25) as client:
            response=await client.get('https://nominatim.openstreetmap.org/search',params={'q':q,'format':'jsonv2','polygon_geojson':1,'limit':5},headers=headers)
        _LAST_NOMINATIM_CALL=time.monotonic()
    if response.status_code>=400: raise HTTPException(502,'Geocoder unavailable')
    data=response.json()
    _GEOCODE_CACHE[key]=(time.monotonic(),data)
    if len(_GEOCODE_CACHE)>300:
        oldest=min(_GEOCODE_CACHE,key=lambda item:_GEOCODE_CACHE[item][0])
        _GEOCODE_CACHE.pop(oldest,None)
    return data

@app.post('/api/upload')
async def upload(request:Request,file:UploadFile=File(...),project_id:str=Form(...)):
    enforce_rate_limit(request,'upload')
    _require_project(request,project_id)
    name=file.filename or 'upload'; ext=Path(name).suffix.lower()
    if ext not in ALLOWED_UPLOAD_EXTENSIONS:
        allowed=', '.join(sorted(ALLOWED_UPLOAD_EXTENSIONS))
        raise HTTPException(415,f'Unsupported file type. Accepted extensions: {allowed}.')
    raw=await _read_bounded_upload(file)
    if not raw:
        raise HTTPException(422,'The uploaded file is empty.')
    if ext=='.zip':
        _validate_zip_upload(raw)
    pid=project_id
    result={'name':name,'bytes':len(raw),'extension':ext,'status':'received','planner_supplied':True,'project_id':pid}
    saved=save_upload(pid,name,raw,{'extension':ext,'planner_supplied':True})
    path=ROOT/saved['relative_path']
    try:
        if ext in {'.geojson','.json'}:
            d=json.loads(raw.decode('utf-8'))
            if not isinstance(d,dict): raise ValueError('The JSON root must be an object.')
            features=d.get('features',[]) if isinstance(d.get('features',[]),list) else []
            result.update({'type':d.get('type','JSON'),'feature_count':len(features),'fields':sorted({k for f in features[:100] if isinstance(f,dict) for k in (f.get('properties') or {})}),'geojson':d if d.get('type')=='FeatureCollection' else None})
            if GIS_AVAILABLE and d.get('type')=='FeatureCollection': result['gis']=inspect_vector(path)
        elif ext=='.csv':
            rows=list(csv.DictReader(io.StringIO(raw.decode('utf-8-sig')))); result.update({'type':'CSV','row_count':len(rows),'fields':list(rows[0].keys()) if rows else []})
        elif ext in {'.gpkg','.zip'}:
            result.update({'type':'Vector GIS package'})
            if GIS_AVAILABLE:
                try: result['gis']=inspect_vector(path)
                except Exception as e: result['warning']=f'File retained but server-side vector inspection failed: {e}'
            else: result['note']='Install the optional GIS stack for geometry inspection and deterministic processing.'
        elif ext in {'.tif','.tiff'}:
            result.update({'type':'Raster GIS data'})
            if RASTER_AVAILABLE:
                try: result['gis']=inspect_raster(path)
                except Exception as e: result['warning']=f'File retained but raster inspection failed: {e}'
            else: result['note']='Install the optional GIS stack for raster metadata inspection and processing.'
        elif ext in {'.pdf','.docx','.txt','.md'}:
            result.update({'type':'Planning evidence document','note':'Retain as evidence. Interpret its planning requirements before converting any statement into an executable criterion or constraint.'})
    except Exception as e: result['warning']=str(e)
    if result.get('gis'): result['gis'].pop('path',None)
    result['stored_path']=saved['relative_path']; result['sha256']=saved['sha256']
    return result

@app.post('/api/execution/run')
async def run_execution(req:ExecutionRunRequest,request:Request):
    enforce_rate_limit(request,'execution')
    manifest=_require_project(request,req.project_id)
    pid=req.project_id
    if req.engine=='local':
        profile=req.profile or ('merced_ev' if (req.context.get('extra') or {}).get('demo')=='merced' else 'generic_bound')
        try:
            if profile not in {'merced_ev','generic_bound'}: raise HTTPException(400,'Unknown execution profile.')
            if profile=='generic_bound' and req.context.get('decision_output') not in {None,'','sites','surface'}: raise HTTPException(422,'This execution engine supports suitability surfaces and site selection only.')
            if profile=='merced_ev':
                result=merced_pipeline(req.mode, output_dir=project_path(pid)/'outputs')
                result['interpretation_boundary']='Live execution from bundled inputs, compared with the verified local reference. Historical GIS Cloud results are separate; equal-score ties and environment differences can alter selected sites. Screening is not grid approval.'
            else:
                allowed={u.get('relative_path') for u in manifest.get('uploads',[])}
                for b in req.context.get('bindings',[]):
                    if b.get('accepted') is True and b.get('stored_path') not in allowed:
                        raise GISExecutionError('Accepted binding must reference a registered input in this project.')
                result=generic_pipeline(req.context, output_dir=project_path(pid)/'outputs')
        except (GISExecutionError,RasterExecutionError) as e: raise HTTPException(422,str(e))
    elif req.engine=='postgis':
        raise HTTPException(501,'PostGIS adapter is available in the deployment. Configure POSTGIS_URL and bind project tables before project-specific execution.')
    elif req.engine=='gis_cloud':
        raise HTTPException(501,'GIS Cloud bridge contract is available in the deployment. Configure an authenticated GIS_CLOUD_BRIDGE_URL before remote execution.')
    else: raise HTTPException(400,'Unknown execution engine')
    result['project_id']=pid
    add_run(pid,{'run_id':result['run_id'],'engine':result['engine'],'profile':result['profile'],'status':result['status'],'started_at':result['started_at'],'elapsed_seconds':result['elapsed_seconds']})
    return result

def demo_ai(task:str,question:str,context:dict):
    sector=context.get('sector') or infer_sector(question)
    if task=='planning':
        return {'title':'Planning interpretation','text':'I will convert the request into a persistent specification containing the objective, intended decision output, study area, comparative objectives, mandatory requirements, supplied evidence and unresolved questions. Any ambiguous or contested requirement remains explicit for human determination.','sector':sector,'human_confirmation_required':True,'basis':['planner request','planning interpretation skill']}
    if task=='factors': return {'title':'Factor suggestions',**{'sector':sector,'factors':recommend_factors(REGISTRY,question,sector,10)},'human_confirmation_required':True}
    if task=='weights': return {'title':'Weighting guidance',**weighting_guidance(context),'human_confirmation_required':True}
    if task=='workflow': return {'title':'Function-aware workflow',**recommend_workflow({**context,'question':question})}
    if task=='critic': return {'title':'Independent decision check',**critic({**context,'question':question})}
    if task=='diagnosis':
        issue=(context.get('issues') or [{'code':'UNRESOLVED','message':'No explicit failed check supplied.'}])[0]
        return {'title':'Failure-source diagnosis',**diagnose(issue,context)}
    if task=='revision':
        dg=context.get('diagnosis') or {'plausible_source':'unresolved'}
        return {'title':'Targeted revision',**revision_plan(dg)}
    return {'title':'Suitability assistant','text':'Recommendations must distinguish planner requirements, authoritative evidence, current spatial data, review synthesis and agent inference. The explicit decision state controls deterministic execution.'}

@app.post('/api/ai')
async def ai(req:AIRequest,request:Request):
    enforce_rate_limit(request,'ai')
    if req.provider.lower()=='demo': return {'mode':'demo','result':demo_ai(req.task,req.question,req.context)}
    skill=req.task if req.task in {'planning','data','factors','constraints','weighting','workflow','gis_execution','critic','diagnosis','revision','decision_record'} else 'planning'
    skill_text=(ROOT/'agents'/skill/'SKILL.md').read_text(encoding='utf-8')
    sector=req.context.get('sector') or infer_sector(req.question)
    fields=[x for u in req.context.get('uploads',[]) for x in (u.get('fields') or [])]
    factors=recommend_factors(REGISTRY,req.question,sector,8,fields)
    method_subset=METHODS['methods'][:16]
    prompt=f'''You are a specialist component inside the Agentic GeoSuitability Workbench.\n\nFOLLOW THIS SKILL:\n{skill_text}\n\nCURATED REVIEW FACTS:\n- {MANIFEST['paper_count']} GIS-based studies across six planning groups.\n- 59 authoritative harmonized factors across five domains.\n- {MANIFEST['study_factor_incidences']:,} documented study-factor incidences; {MANIFEST['study_method_incidences']:,} documented method incidences. {MANIFEST['insufficient_factor_method_cells']} factor/method mappings remain insufficiently evidenced. A zero flag is not proof of absence.\n- Review frequency is NEVER importance, necessity, superiority, or a numerical weight.\n- Study co-selection is NOT spatial correlation, multicollinearity, redundancy, or causation.\n- Mandatory constraints are non-compensatory when the current planning specification or authoritative requirement makes them mandatory.\n- Method selection follows analytical function.\n- Successful computation does not establish substantive reliability.\n- Final consequential and contested decisions remain under human authority.\n\nSECTOR: {sector or 'not resolved'}\nTOP CONTEXTUAL FACTOR CANDIDATES: {json.dumps(factors,ensure_ascii=False)}\nMETHOD FUNCTION REGISTRY: {json.dumps(method_subset,ensure_ascii=False)}\nCURRENT PLANNER QUESTION: {req.question}\nCURRENT DECISION STATE: {json.dumps(req.context,ensure_ascii=False)}\n\nReturn concise professional text and, where useful, a short structured list. Explain WHY. Clearly distinguish current planner requirements, current data, review-derived knowledge, and your inference. Do not invent GIS execution results, legal requirements, stakeholder preferences, thresholds, weights, or local data.'''
    try:
        text=await complete(req.provider,req.model,req.api_key,prompt,req.base_url)
        return {'mode':'external','result':{'title':f'{req.provider} · {skill}','text':text,'sector':sector}}
    except AIProviderError as e: raise HTTPException(400,str(e))
    except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError): raise HTTPException(502,'The external model did not return a usable response. Check the provider, model, credentials, and connectivity.')

app.mount('/assets',StaticFiles(directory=ROOT/'data'),name='assets')
app.mount('/static',StaticFiles(directory=ROOT/'frontend'),name='static')
@app.get('/')
def index(): return FileResponse(ROOT/'frontend'/'index.html')

@app.get('/paper-case')
def paper_case(): return FileResponse(ROOT/'frontend'/'index.html')
