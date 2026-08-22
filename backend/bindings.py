from __future__ import annotations
from pathlib import Path
from typing import Any
import re


def _norm(s: str) -> str:
    return re.sub(r'[^a-z0-9]+', ' ', (s or '').lower()).strip()


def _tokens(s: str) -> set[str]:
    stop={'and','or','the','to','of','in','for','from','index','factor','distance'}
    return {x for x in _norm(s).split() if len(x)>2 and x not in stop}


def _upload_layers(upload: dict[str, Any]) -> list[dict[str, Any]]:
    gis=(upload or {}).get('gis') or {}
    layers=gis.get('layers') or []
    if layers:
        return layers
    fields=upload.get('fields') or []
    if fields:
        return [{'layer': Path(upload.get('name') or 'input').stem, 'fields': fields, 'geometry_types': []}]
    return []


def _best_field(factor: dict[str, Any], upload: dict[str, Any]) -> tuple[str|None,float]:
    ft=_tokens(' '.join([factor.get('name',''),factor.get('boundary',''),factor.get('labels','')]))
    best=(None,0.0)
    for lyr in _upload_layers(upload):
        for field in lyr.get('fields') or []:
            x=_tokens(field)
            if not x: continue
            score=len(ft & x)/(max(1,len(x)))
            # common aliases
            lname=_norm(factor.get('name','')); fn=_norm(field)
            alias=0
            if 'elevation' in lname and any(k in fn for k in ['elev','dem','height','z']): alias=.85
            if 'slope' in lname and 'slope' in fn: alias=.95
            if 'population' in lname and any(k in fn for k in ['pop','population','density']): alias=.9
            if 'land use' in lname and any(k in fn for k in ['landuse','land use','lulc','class','cover']): alias=.9
            if 'access' in lname and any(k in fn for k in ['access','distance','road','travel','time']): alias=.75
            score=max(score,alias)
            if score>best[1]: best=(field,score)
    return best


def propose_bindings(factors:list[dict[str,Any]],constraints:list[dict[str,Any]],uploads:list[dict[str,Any]]) -> dict[str,Any]:
    proposals=[]
    usable=[u for u in uploads if u.get('stored_path') and (u.get('gis') or u.get('fields'))]
    for f in factors:
        if f.get('role')!='criterion':
            continue
        name=_norm(f.get('name',''))
        best=None
        for u in usable:
            is_raster=(u.get('gis') or {}).get('type')=='raster' or 'raster' in _norm(u.get('type',''))
            layers=_upload_layers(u)
            field,score=_best_field(f,u)
            operation=None; confidence=score; reason='Field-name and factor-semantics match.'
            if is_raster and ('elevation' in name or 'dem' in name):
                operation='raster_value'; confidence=max(confidence,.93); reason='DEM or raster input can directly represent elevation.'
            elif is_raster and 'slope' in name:
                operation='derived_slope'; confidence=max(confidence,.92); reason='Slope can be deterministically derived from a DEM raster.'
            elif field and score>=.45:
                if ('land use' in name or 'land cover' in name or 'lulc' in name):
                    operation='categorical_mapping'; confidence=score; reason='Categorical land-use or land-cover classes require an explicit planner-accepted suitability mapping before execution.'
                else:
                    operation='vector_field'; confidence=score
            elif layers and any('line' in ' '.join(l.get('geometry_types',[])).lower() for l in layers) and any(k in name for k in ['access','road','transport','distance']):
                operation='distance_to_vector'; confidence=max(confidence,.78); reason='Distance to line infrastructure is a plausible spatial representation; planner confirmation is required.'
            if operation:
                cand={
                    'target_type':'factor','target_code':f.get('code'),'target_name':f.get('name'),
                    'stored_path':u.get('stored_path'),'dataset':u.get('name'),'layer':(layers[0].get('layer') if layers else None),
                    'field':field,'operation':operation,'direction':'cost' if any(k in name for k in ['slope','distance','risk','hazard','cost']) else 'benefit',
                    'confidence':round(float(confidence),2),'reason':reason,'accepted':False,
                    'source':'Planner-supplied project input'
                }
                if best is None or cand['confidence']>best['confidence']: best=cand
        if best: proposals.append(best)
        else:
            open_hint=None
            if any(k in name for k in ['access','road','transport']): open_hint='OpenStreetMap roads can be fetched and bound as a distance-to-road representation.'
            elif 'slope' in name or 'elevation' in name or 'dem' in name: open_hint='Upload a DEM or another authoritative elevation raster; slope can then be derived deterministically from the same DEM.'
            elif 'land use' in name or 'land cover' in name: open_hint='Upload an authoritative land-use or land-cover layer. A categorical suitability mapping must be explicitly accepted before execution.'
            proposals.append({'target_type':'factor','target_code':f.get('code'),'target_name':f.get('name'),'accepted':False,'confidence':0.0,'reason':'No compatible project input is currently available.','open_data_hint':open_hint})

    for c in constraints:
        cname=_norm(c.get('name',''))
        best=None
        for u in usable:
            layers=_upload_layers(u); field,score=_best_field({'name':c.get('name',''),'boundary':'','labels':''},u)
            if field and score>=.45:
                cand={'target_type':'constraint','target_name':c.get('name'),'stored_path':u.get('stored_path'),'dataset':u.get('name'),'layer':(layers[0].get('layer') if layers else None),'field':field,'operation':'field_threshold','operator':'>=','value':None,'confidence':round(score,2),'reason':'Potential field match; threshold and direction require explicit confirmation.','accepted':False,'source':'Planner-supplied project input'}
            elif layers and any('polygon' in ' '.join(l.get('geometry_types',[])).lower() for l in layers):
                cand={'target_type':'constraint','target_name':c.get('name'),'stored_path':u.get('stored_path'),'dataset':u.get('name'),'layer':(layers[0].get('layer') if layers else None),'field':None,'operation':'vector_exclusion','confidence':.35,'reason':'Polygon layer could encode an exclusion area, but this is only a structural possibility and requires planner confirmation.','accepted':False,'source':'Planner-supplied project input'}
            else: continue
            if best is None or cand['confidence']>best['confidence']: best=cand
        if best: proposals.append(best)
    return {
        'proposals':proposals,
        'boundary':'Bindings are proposals, not analytical facts. No proposal becomes executable until the planner accepts the source, layer, field, operation, direction, and any threshold or category mapping.'
    }


def validate_bindings(factors:list[dict[str,Any]],constraints:list[dict[str,Any]],bindings:list[dict[str,Any]]) -> dict[str,Any]:
    accepted=[b for b in bindings if b.get('accepted')]
    unresolved=[]; warnings=[]
    by_code={b.get('target_code'):b for b in accepted if b.get('target_type')=='factor'}
    by_cname={_norm(b.get('target_name','')):b for b in accepted if b.get('target_type')=='constraint'}
    for f in factors:
        if f.get('role')!='criterion': continue
        b=by_code.get(f.get('code'))
        if not b:
            unresolved.append(f'No accepted data binding for criterion: {f.get("name","unnamed")}')
            continue
        op=b.get('operation')
        if op=='vector_field' and not b.get('field'): unresolved.append(f'Missing field for criterion binding: {f.get("name")}')
        if op in {'raster_value','derived_slope','distance_to_vector','vector_field'} and not b.get('stored_path'): unresolved.append(f'Missing dataset for criterion binding: {f.get("name")}')
        if op=='categorical_mapping' and not b.get('category_scores'): unresolved.append(f'Missing accepted category scores for: {f.get("name")}')
        if not b.get('direction'): warnings.append(f'No preference direction recorded for {f.get("name")}; defaulting is not permitted.')
    for c in constraints:
        key=_norm(c.get('name','')); b=by_cname.get(key)
        if not b:
            unresolved.append(f'No accepted data binding for mandatory constraint: {c.get("name","unnamed")}')
            continue
        if b.get('operation') in {'field_threshold','raster_threshold'}:
            if not b.get('field') and b.get('operation')=='field_threshold': unresolved.append(f'Missing field for constraint: {c.get("name")}')
            if b.get('value') is None: unresolved.append(f'Missing threshold for constraint: {c.get("name")}')
        if not b.get('stored_path'): unresolved.append(f'Missing dataset for constraint: {c.get("name")}')
    return {'ready':not unresolved,'unresolved':unresolved,'warnings':warnings,'accepted_count':len(accepted)}
