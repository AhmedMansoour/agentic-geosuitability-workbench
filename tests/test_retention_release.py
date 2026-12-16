from datetime import timedelta
import asyncio
import pytest
from fastapi.testclient import TestClient
from backend import project_store as store
from backend.app import app

@pytest.fixture(autouse=True)
def isolated_runtime(tmp_path, monkeypatch):
    monkeypatch.setattr(store, 'RUNTIME', tmp_path)

def expire(pid):
    m = store.load_manifest(pid)
    m['expires_at'] = store._iso(store._utcnow() - timedelta(seconds=1))
    store.save_manifest(pid, m)
    return m['expires_at']

def test_expired_token_cannot_renew():
    p = store.create_project('expired')
    pid, token = p['project_id'], p['project_token']
    previous = expire(pid)
    with pytest.raises(store.ProjectAccessError, match='expired'):
        store.require_project(pid, token)
    assert store.load_manifest(pid)['expires_at'] == previous

def test_expired_token_denied_via_http():
    with TestClient(app) as c:
        p = c.post('/api/projects', json={'title':'expired HTTP'}).json()
        pid, token = p['project_id'], p['project_token']
        expire(pid)
        assert c.get('/api/projects/'+pid,headers={'X-Project-Token':token}).status_code == 403

def test_expiry_sweep_preserves_active_projects():
    old = store.create_project('old'); active = store.create_project('active')
    expire(old['project_id'])
    assert store.cleanup_expired_projects() == 1
    assert not (store.RUNTIME/old['project_id']).exists()
    assert store.require_project(active['project_id'],active['project_token'])['project_id'] == active['project_id']

def test_startup_sweep():
    p = store.create_project('expired before startup')
    expire(p['project_id'])
    with TestClient(app) as c:
        assert c.get('/api/health').status_code == 200
        assert not (store.RUNTIME/p['project_id']).exists()

def test_invalid_expiry_fails_closed():
    p = store.create_project('invalid')
    m = store.load_manifest(p['project_id']); m['expires_at'] = 'bad'
    store.save_manifest(p['project_id'], m)
    with pytest.raises(store.ProjectAccessError, match='invalid'):
        store.require_project(p['project_id'],p['project_token'])

def test_periodic_sweep_invokes_cleanup(monkeypatch):
    import importlib
    mod = importlib.import_module('backend.app')
    calls=[]
    async def once(seconds):
        assert seconds == 60
        if calls: raise asyncio.CancelledError
    monkeypatch.setattr(mod.asyncio,'sleep',once)
    monkeypatch.setattr(mod,'cleanup_expired_projects',lambda: calls.append('sweep'))
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(mod._retention_sweep())
    assert calls == ['sweep']
