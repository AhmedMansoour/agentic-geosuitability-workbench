from __future__ import annotations
from dataclasses import dataclass
from typing import Any
import re
from .bindings import validate_bindings

SECTOR_KEYWORDS={
 'ev_charging':['ev','electric vehicle','charging','charger','evcs','charging station'],
 'disaster_shelters':['shelter','evacuation','emergency facility','fire station','disaster'],
 'road_network':['road alignment','road route','route planning','road network','highway corridor'],
 'transport_hubs':['transport hub','logistics','terminal','rail station','airport site','transit hub'],
 'urban_expansion':['urban expansion','urban growth','land suitability','zoning','new city','development suitability'],
 'multi_urban':['urban living','tod','transit-oriented','multi urban']
}

def infer_sector(question:str)->str|None:
    q=(question or '').lower()
    scored=[]
    for sector,keys in SECTOR_KEYWORDS.items():
        score=sum(1 for k in keys if k in q)
        if score: scored.append((score,sector))
    return max(scored)[1] if scored else None

def factor_relevance(f:dict, question:str, sector:str|None, available_fields:list[str]|None=None)->float:
    q=(question or '').lower()
    text=' '.join([f.get('name',''),f.get('labels',''),f.get('boundary','')]).lower()
    score=0.0
    available_fields=available_fields or []
    fields=' '.join(available_fields).lower()
    # lexical semantic cues
    tokens=[t for t in re.findall(r'[a-z0-9]+',q) if len(t)>3]
    score+=sum(2.5 for t in set(tokens) if t in text)
    # Planner-supplied data fields are a contextual signal, not proof that a factor should be used.
    fterms=[f.get('name','')]+f.get('synonyms',[])
    if fields and any(term.lower() in fields or any(tok in fields for tok in re.findall(r'[a-z0-9]+',term.lower()) if len(tok)>4) for term in fterms): score+=6.0
    if sector:
        score+=min(10.0, f.get('sector_counts',{}).get(sector,0)*0.45)
    # modest cross-study recall cue, capped so prevalence cannot dominate
    score+=min(4.0, f.get('review_frequency',0)/45)
    # context boosts
    n=f.get('name','').lower()
    if sector=='ev_charging':
        boosts={'demand density':10,'population density':7,'distance to roads':7,'distance to power grid':10,'parking availability':6,'land use / land cover':6,'travel time / distance':7,'protected areas':4,'land value / price':4,'commercial density':5}
        score+=boosts.get(n,0)
    elif sector=='disaster_shelters':
        boosts={'population density':8,'social vulnerability':9,'travel time / distance':9,'distance to roads':8,'flood risk':8,'seismic hazard':6,'landslide risk':6,'hospital proximity':5,'exclusion / buffer zones':6}
        score+=boosts.get(n,0)
    elif sector=='urban_expansion':
        boosts={'land use / land cover':9,'slope':8,'elevation / dem':6,'soil type':5,'distance to roads':7,'population count':6,'protected areas':7,'zoning regulations':8,'flood risk':6}
        score+=boosts.get(n,0)
    return score

def recommend_factors(registry:list[dict], question:str, sector:str|None, limit:int=12, available_fields:list[str]|None=None)->list[dict]:
    ranked=[]
    for f in registry:
        score=factor_relevance(f,question,sector,available_fields)
        rationale=[]
        sc=f.get('sector_counts',{}).get(sector,0) if sector else 0
        if sc: rationale.append(f'observed in {sc} reviewed studies within the selected sector')
        fields=' '.join(available_fields or []).lower()
        if fields and any(tok in fields for tok in re.findall(r'[a-z0-9]+',(f.get('name','')+' '+f.get('labels','')).lower()) if len(tok)>4): rationale.append('compatible terminology detected in planner-supplied data fields')
        if f.get('review_frequency'): rationale.append(f'{f["review_frequency"]} of 196 reviewed studies overall')
        rationale.append(f'operational boundary: {f.get("boundary","")}')
        ranked.append((score,f,rationale))
    out=[]
    for score,f,rat in sorted(ranked,key=lambda x:(-x[0],-x[1].get('review_frequency',0),x[1]['name']))[:limit]:
        x={k:v for k,v in f.items() if k not in {'recommendation_rule'}}
        x['relevance_score']=round(score,2)
        x['why_suggested']='; '.join(rat)+'. Inclusion remains case-specific; frequency is not importance or weight.'
        x['suggested_role']='review with planner'
        if f['domain_code']=='T5' or f['name'] in {'Protected areas','Exclusion / buffer zones','Zoning regulations','Environmental regulation'}:
            x['role_caution']='May operate as a mandatory constraint when the current planning or regulatory requirement makes it non-compensatory; do not infer this from frequency alone.'
        else:
            x['role_caution']='Determine criterion, constraint, descriptor, or exclusion role from the current planning specification and authoritative requirements.'
        out.append(x)
    return out

def recommend_workflow(context:dict)->dict:
    has_constraints=bool(context.get('constraints'))
    wants_candidates=context.get('decision_output','').lower() in {'sites','locations','candidates','route','allocation'} or any(k in (context.get('question','').lower()) for k in ['site','location','route','allocate','station'])
    steps=[
      {'id':'spec','name':'Planning specification','function':'Define objective, output, AOI, mandatory requirements, comparative objectives, data and unresolved questions','depends_on':[]},
      {'id':'data','name':'Spatial preparation','function':'Retrieve or ingest data, verify provenance, CRS, extent, resolution and reference period','depends_on':['spec']},
      {'id':'register','name':'Factor and constraint register','function':'Resolve operational meaning, representation, role, preference direction, thresholds, dependencies and uncertainty','depends_on':['spec','data']},
    ]
    if has_constraints: steps.append({'id':'eligibility','name':'Mandatory-constraint enforcement','function':'Construct the non-compensatory feasible decision space','depends_on':['register']})
    steps += [
      {'id':'standardize','name':'Standardization','function':'Transform heterogeneous comparative criteria onto compatible preference scales','depends_on':['register']},
      {'id':'weights','name':'Weight derivation or acceptance','function':'Represent comparative influence using a justified stakeholder, expert, participatory, data-derived, hybrid, or baseline process','depends_on':['standardize']},
      {'id':'aggregate','name':'Comparative aggregation','function':'Combine standardized comparative criteria while preserving the intended compensation logic','depends_on':['weights']+(['eligibility'] if has_constraints else [])},
    ]
    if wants_candidates:
        steps += [
          {'id':'candidates','name':'Candidate extraction','function':'Derive discrete sites, parcels, zones, or route sections using explicit candidate rules','depends_on':['aggregate']},
          {'id':'rank','name':'Ranking or selection','function':'Order or select only after the candidate set or feasible search space has been defined','depends_on':['candidates']},
        ]
    steps += [
      {'id':'check','name':'Checking','function':'Evaluate governing requirements using checks appropriate to the assumptions and decision stage','depends_on':[steps[-1]['id']]},
      {'id':'diagnose','name':'Failure-source diagnosis','function':'Trace failed checks backward to plausible earlier decisions; retain uncertainty when no single source is established','depends_on':['check']},
      {'id':'revise','name':'Targeted backward revision','function':'Revise the implicated decision state and selectively re-execute dependent functions','depends_on':['diagnose']},
      {'id':'record','name':'Decision record and human gate','function':'Preserve assumptions, evidence, changes, trade-offs, unresolved uncertainty and final human authority','depends_on':['check','revise']}
    ]
    return {'steps':steps,'boundary':'This is a function-aware workflow recommendation. The exact methods and sequence depend on the current decision semantics and data; there is no universal method chain.'}

def weighting_guidance(context:dict)->dict:
    return {
      'recommended_strategies':[
        {'name':'Stakeholder or expert elicitation','when':'Weights represent normative priorities, value judgments, policy trade-offs, or institutional preferences.','examples':['direct rating','AHP','BWM','SWARA','FUCOM']},
        {'name':'Data-derived weighting','when':'The intended influence is explicitly tied to measurable data variation, contrast, or interrelationship rather than stakeholder preference.','examples':['entropy','CRITIC','MIF']},
        {'name':'Hybrid weighting','when':'Both stakeholder priorities and data structure are intentionally represented and the combination rule is transparent.','examples':['subjective plus objective weighting']},
        {'name':'Equal-weight baseline','when':'A neutral benchmark is useful before elicitation; it must not be presented as a validated preference model.','examples':['equal weights plus sensitivity analysis']}
      ],
      'hard_rules':['Never convert review frequency into a decision weight.','State the source of every weight.','Check pairwise-judgment consistency when the chosen method requires it.','Use sensitivity or scenario analysis to examine materially uncertain weights or preference structures.'],
      'numerical_suggestion':'No case-specific numerical weights are generated until the planner chooses a legitimate weighting basis or supplies preference information.'
    }

def critic(context:dict)->dict:
    issues=[]; checks=[]
    factors=context.get('factors',[]) or []
    constraints=context.get('constraints',[]) or []
    bindings=context.get('bindings',[]) or []
    q=context.get('question','')
    if not q.strip(): issues.append({'severity':'high','code':'SPEC_MISSING','message':'Planning question or objective is missing.','source_state':'planning specification'})
    if not context.get('area'): issues.append({'severity':'medium','code':'AOI_MISSING','message':'Study area is not yet fixed.','source_state':'planning specification'})
    if not factors: issues.append({'severity':'high','code':'FACTORS_MISSING','message':'No comparative factors are registered.','source_state':'factor register'})
    bind_status=validate_bindings(factors,constraints,bindings)
    if not bind_status['ready']:
        issues.append({'severity':'high','code':'DATA_BINDING_MISSING','message':'Explicit data bindings are incomplete: '+ '; '.join(bind_status['unresolved'][:5]),'source_state':'data binding and factor operationalization'})
    # role and weight checks
    crit=[f for f in factors if f.get('role')=='criterion']
    if crit:
        ws=[float(f.get('weight') or 0) for f in crit]
        s=sum(ws)
        if any(w<0 for w in ws): issues.append({'severity':'high','code':'NEG_WEIGHT','message':'Negative comparative weight detected.','source_state':'weight register'})
        if s and abs(s-1)>0.01: issues.append({'severity':'medium','code':'WEIGHT_SUM','message':f'Comparative weights sum to {s:.3f}, not 1.000.','source_state':'weight register'})
        if all(w==0 for w in ws): issues.append({'severity':'medium','code':'WEIGHT_UNSET','message':'Comparative criteria have no accepted weighting basis.','source_state':'weight register'})
    for c in constraints:
        if not c.get('rule'): issues.append({'severity':'high','code':'CONSTRAINT_RULE_MISSING','message':f'Mandatory constraint "{c.get("name","unnamed")}" has no explicit eligibility or exclusion rule.','source_state':'constraint register'})
    # Detect semantic conflict where the same planning condition appears both as mandatory and compensatory.
    for f in crit:
        ft=set(t for t in re.findall(r'[a-z0-9]+',(f.get('name') or '').lower()) if len(t)>4)
        for c in constraints:
            ct=set(t for t in re.findall(r'[a-z0-9]+',(c.get('name') or '').lower()) if len(t)>4)
            if ft & ct:
                issues.append({'severity':'high','code':'ROLE_CONFLICT','message':f'Potential criterion and constraint role conflict: "{f.get("name")}" overlaps the mandatory condition "{c.get("name")}". Confirm whether the condition is non-compensatory before execution.','source_state':'criterion and constraint assignment'})
                break
    if (context.get('extra') or {}).get('demo')=='merced' and any('cnim2' in (f.get('name') or '').lower() and f.get('role')=='criterion' for f in factors):
        issues.append({'severity':'high','code':'CONSTRAINT_VIOLATION','message':'Merced controlled initial state: selected site F3 occurs in EDGE TAZ 2342 where CNIM2 is -0.2795, violating the persistent grid-screening requirement.','source_state':'criterion and constraint assignment'})
    # duplicated factor names
    names=[(f.get('name') or '').strip().lower() for f in factors]
    dup=sorted({n for n in names if n and names.count(n)>1})
    if dup: issues.append({'severity':'medium','code':'DUP_FACTOR','message':'Possible duplicated factor entries: '+', '.join(dup),'source_state':'factor register'})
    checks += [
      {'name':'Planning specification completeness','status':'pass' if q.strip() else 'fail'},
      {'name':'Criterion and constraint roles explicit','status':'pass' if all(f.get('role') for f in factors) else 'review'},
      {'name':'Mandatory rules explicit','status':'pass' if all(c.get('rule') for c in constraints) else ('review' if constraints else 'not_applicable')},
      {'name':'Weighting consistency','status':'pass' if not any(i['code'] in {'NEG_WEIGHT','WEIGHT_SUM'} for i in issues) else 'fail'}]
    return {'status':'pass' if not issues else 'review_required','issues':issues,'checks':checks,'interpretation':'Successful tool execution alone would not resolve these decision-state checks.'}

def diagnose(issue:dict, context:dict)->dict:
    code=issue.get('code','')
    mapping={
      'SPEC_MISSING':('planning specification',['planning interpretation']),
      'AOI_MISSING':('planning specification',['area definition','data retrieval']),
      'FACTORS_MISSING':('factor register',['factor retrieval','factor completeness']),
      'NEG_WEIGHT':('weight register',['weight derivation']),
      'WEIGHT_SUM':('weight register',['weight normalization','weight derivation']),
      'WEIGHT_UNSET':('weight register',['weight derivation','stakeholder elicitation']),
      'CONSTRAINT_RULE_MISSING':('constraint register',['criterion and constraint assignment','eligibility rule']),
      'DUP_FACTOR':('factor harmonization',['synonym harmonization','dependence or redundancy check']),
      'CONSTRAINT_VIOLATION':('criterion and constraint assignment',['selected F3','site selection','suitability aggregation','G1 decision role']),
      'ROLE_CONFLICT':('criterion and constraint assignment',['factor register','constraint register','eligibility logic']),
      'DATA_BINDING_MISSING':('data binding and factor operationalization',['factor register','project inputs','binding acceptance'])}
    src,checks=mapping.get(code,('unresolved',['broader checking','human review']))
    return {'issue':issue,'plausible_source':src,'diagnostic_trace':checks,'confidence':'high' if code in mapping else 'unresolved','action':'Revise the implicated state and re-execute only dependent functions when the source is established; otherwise preserve uncertainty and escalate.'}

def revision_plan(diagnosis:dict)->dict:
    src=diagnosis.get('plausible_source','unresolved')
    dep={
      'planning specification':['factor register','workflow','execution','checking'],
      'factor register':['standardization','weighting','aggregation','candidate extraction','ranking','checking'],
      'factor harmonization':['factor register','standardization','weighting','aggregation','checking'],
      'weight register':['aggregation','candidate extraction','ranking','checking'],
      'constraint register':['eligibility','aggregation','candidate extraction','ranking','checking'],
      'criterion and constraint assignment':['eligibility','aggregation','candidate extraction','ranking','checking'],
      'data binding and factor operationalization':['factor construction','standardization','eligibility','aggregation','checking']}
    return {'source_state':src,'re_execute':dep.get(src,['broader checking','human review']),'preserve':'All upstream and independent states not dependent on the revised decision.','human_gate':src=='unresolved'}
