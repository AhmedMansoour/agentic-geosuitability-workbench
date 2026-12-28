from __future__ import annotations

from fastapi.testclient import TestClient

from backend.app import APP_VERSION, app
from backend.project_store import RUNTIME, delete_project, project_path, require_project, ProjectAccessError


client = TestClient(app)


def _new_project() -> tuple[str, str]:
    response = client.post("/api/projects", json={"title": "service test"})
    assert response.status_code == 200
    payload = response.json()
    return payload["project_id"], payload["project_token"]


def test_health_and_paper_route() -> None:
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["version"] == APP_VERSION == "1.1.0rc9"
    assert health.json()["release_mode"] == "public-source-candidate"

    paper = client.get("/paper-case")
    assert paper.status_code == 200
    assert "Agentic GeoSuitability" in paper.text
    assert client.get("/backend/app.py").status_code == 404
    assert client.get("/.git/config").status_code == 404


def test_project_token_is_required_and_not_returned_by_manifest() -> None:
    project_id, token = _new_project()
    try:
        missing = client.get(f"/api/projects/{project_id}")
        assert missing.status_code == 403

        wrong = client.get(
            f"/api/projects/{project_id}", headers={"X-Project-Token": "incorrect"}
        )
        assert wrong.status_code == 403

        accepted = client.get(
            f"/api/projects/{project_id}", headers={"X-Project-Token": token}
        )
        assert accepted.status_code == 200
        assert "access_token_sha256" not in accepted.json()
        assert "project_token" not in accepted.json()
    finally:
        delete_project(project_id, token)


def test_output_download_is_token_protected() -> None:
    project_id, token = _new_project()
    try:
        output = project_path(project_id) / "outputs" / "test.txt"
        output.write_text("protected artifact", encoding="utf-8")

        missing = client.get(f"/api/projects/{project_id}/outputs/test.txt")
        assert missing.status_code == 403

        accepted = client.get(
            f"/api/projects/{project_id}/outputs/test.txt",
            headers={"X-Project-Token": token},
        )
        assert accepted.status_code == 200
        assert accepted.text == "protected artifact"
    finally:
        delete_project(project_id, token)


def test_project_identifier_validation_blocks_traversal() -> None:
    try:
        require_project("../outside", "anything")
    except ProjectAccessError:
        pass
    else:
        raise AssertionError("unsafe project identifier was accepted")


def test_user_can_delete_current_project() -> None:
    project_id, token = _new_project()
    response = client.delete(
        f"/api/projects/{project_id}", headers={"X-Project-Token": token}
    )
    assert response.status_code == 204
    assert not (RUNTIME / project_id).exists()


def test_osm_upstream_connection_failure_is_structured():
    import httpx
    from unittest.mock import patch, AsyncMock
    pid, token = _new_project()
    try:
        with patch('httpx.AsyncClient.post', new=AsyncMock(side_effect=httpx.ConnectError('offline'))):
            response=client.post('/api/open-data/osm',headers={'X-Project-Token':token},json={'project_id':pid,'area':{'boundingbox':[37.29,37.31,-120.50,-120.47]},'theme':'roads'})
        assert response.status_code==503 and 'Upload a prepared screening layer' in response.json()['detail']
    finally:
        delete_project(pid,token)


def test_osm_invalid_upstream_payload_is_structured():
    import httpx
    from unittest.mock import patch, AsyncMock
    pid, token = _new_project()
    try:
        with patch('httpx.AsyncClient.post', new=AsyncMock(return_value=httpx.Response(200,text='<html>unavailable</html>'))):
            response=client.post('/api/open-data/osm',headers={'X-Project-Token':token},json={'project_id':pid,'area':{'boundingbox':[37.29,37.31,-120.50,-120.47]},'theme':'landuse'})
        assert response.status_code==502 and 'invalid or incomplete response' in response.json()['detail']
    finally:
        delete_project(pid,token)
