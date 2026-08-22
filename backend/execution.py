from __future__ import annotations
from pydantic import BaseModel, Field
from typing import Any
from .bindings import validate_bindings

class ExecutionOperation(BaseModel):
    id:str
    function:str
    tool:str='deterministic'
    inputs:list[str]=Field(default_factory=list)
    parameters:dict[str,Any]=Field(default_factory=dict)
    depends_on:list[str]=Field(default_factory=list)
    output:str|None=None
    status:str='planned'

class ExecutionPlan(BaseModel):
    project_id:str='unsaved-project'
    operations:list[ExecutionOperation]=Field(default_factory=list)
    unresolved:list[str]=Field(default_factory=list)


def compile_execution_plan(workflow:dict, factors:list[dict], constraints:list[dict], bindings:list[dict]|None=None)->ExecutionPlan:
    unresolved=[]
    bindings=bindings or []
    for c in constraints:
        if not c.get('rule'): unresolved.append(f'Missing eligibility rule for mandatory constraint: {c.get("name","unnamed")}')
    binding_status=validate_bindings(factors,constraints,bindings)
    unresolved.extend(binding_status['unresolved'])
    ops=[]
    for step in workflow.get('steps',[]):
        fn=step.get('name','')
        op=ExecutionOperation(id=step.get('id',fn.lower().replace(' ','_')),function=fn,depends_on=step.get('depends_on',[]),parameters={'decision_function':step.get('function','')})
        if step.get('id')=='eligibility': op.parameters['constraints']=[{'name':c.get('name'),'rule':c.get('rule')} for c in constraints]
        if step.get('id')=='weights': op.parameters['weights']=[{'name':f.get('name'),'weight':f.get('weight')} for f in factors if f.get('role')=='criterion']
        if step.get('id') in {'data','construct','standardize','eligibility'}: op.parameters['accepted_bindings']=[b for b in bindings if b.get('accepted')]
        ops.append(op)
    return ExecutionPlan(operations=ops,unresolved=unresolved)
