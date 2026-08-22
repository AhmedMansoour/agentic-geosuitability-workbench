from backend.rules import infer_sector, weighting_guidance, critic, recommend_workflow

def test_sector(): assert infer_sector('Where should EV charging stations be located?')=='ev_charging'
def test_frequency_not_weight(): assert any('Never convert review frequency' in x for x in weighting_guidance({})['hard_rules'])
def test_constraint_rule_check():
    out=critic({'question':'Find sites','area':{'display_name':'X'},'factors':[{'name':'Demand','role':'criterion','weight':1}], 'constraints':[{'name':'Protected','rule':''}]})
    assert 'CONSTRAINT_RULE_MISSING' in {i['code'] for i in out['issues']}
def test_workflow_constraint_precedes_aggregation():
    out=recommend_workflow({'question':'Find sites','decision_output':'sites','constraints':[{'name':'Protected','rule':'exclude'}]})
    ids=[x['id'] for x in out['steps']]
    assert ids.index('eligibility') < ids.index('aggregate')
