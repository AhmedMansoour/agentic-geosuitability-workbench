import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import json
from backend.rules import critic
cases=json.loads((Path(__file__).parent/'cases.json').read_text())
ok=0
for c in cases:
    out=critic(c['context'])
    codes={x['code'] for x in out['issues']}
    passed=c['expect_code'] in codes
    ok+=passed
    print(('PASS' if passed else 'FAIL'),c['id'],c['name'],sorted(codes))
print(f'{ok}/{len(cases)} passed')
raise SystemExit(0 if ok==len(cases) else 1)
