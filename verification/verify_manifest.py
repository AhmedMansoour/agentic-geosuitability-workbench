"""Verify every recorded source file (generated test artifacts are ignored)."""
from pathlib import Path
import hashlib, json
root = Path(__file__).resolve().parents[1]
manifest = json.loads((root / 'SHA256_MANIFEST.json').read_text(encoding='utf-8'))
failed = []
for name, expected in manifest.items():
    p = root / name
    if not p.is_file() or hashlib.sha256(p.read_bytes()).hexdigest() != expected:
        failed.append(name)
print(json.dumps({'checked': len(manifest), 'failed': failed}, indent=2))
raise SystemExit(bool(failed))
