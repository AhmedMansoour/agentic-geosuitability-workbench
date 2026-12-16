from __future__ import annotations

from pathlib import Path
from typing import Any
import datetime as dt
import hashlib
import hmac
import json
import os
import re
import secrets
import shutil
from threading import RLock


ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / "runtime" / "projects"
RUNTIME.mkdir(parents=True, exist_ok=True)

PROJECT_TTL_HOURS = max(1, int(os.getenv("PROJECT_TTL_HOURS", "24")))
_PROJECT_ID_RE = re.compile(r"^[a-f0-9]{32}$")
_RETENTION_LOCK = RLock()


class ProjectAccessError(PermissionError):
    """Raised when a project token is missing or does not match."""


def _utcnow() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _iso(value: dt.datetime) -> str:
    return value.astimezone(dt.timezone.utc).isoformat()


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _safe_name(name: str) -> str:
    name = Path(name or "upload").name
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", name)
    return name[:180] or "upload"


def _validated_project_path(project_id: str) -> Path:
    if not _PROJECT_ID_RE.fullmatch(project_id or ""):
        raise FileNotFoundError("Unknown project")
    candidate = (RUNTIME / project_id).resolve()
    if candidate.parent != RUNTIME.resolve():
        raise FileNotFoundError("Unknown project")
    return candidate


def public_manifest(manifest: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in manifest.items() if k != "access_token_sha256"}


def cleanup_expired_projects() -> int:
    """Remove anonymous project workspaces after the configured retention period."""
    with _RETENTION_LOCK:
        return _cleanup_expired_projects()


def _cleanup_expired_projects() -> int:
    removed = 0
    now = _utcnow()
    for path in RUNTIME.iterdir():
        if not path.is_dir() or not _PROJECT_ID_RE.fullmatch(path.name):
            continue
        manifest_path = path / "manifest.json"
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            expires_at = dt.datetime.fromisoformat(manifest["expires_at"])
            if expires_at.tzinfo is None:
                expires_at = expires_at.replace(tzinfo=dt.timezone.utc)
        except Exception:
            expires_at = dt.datetime.fromtimestamp(path.stat().st_mtime, tz=dt.timezone.utc) + dt.timedelta(
                hours=PROJECT_TTL_HOURS
            )
        if expires_at <= now:
            shutil.rmtree(path)
            removed += 1
    return removed


def create_project(title: str | None = None) -> dict[str, Any]:
    cleanup_expired_projects()
    project_id = secrets.token_hex(16)
    access_token = secrets.token_urlsafe(32)
    created_at = _utcnow()
    path = _validated_project_path(project_id)
    (path / "uploads").mkdir(parents=True, exist_ok=False)
    (path / "outputs").mkdir(parents=True, exist_ok=False)
    manifest = {
        "project_id": project_id,
        "title": title or "Untitled suitability decision",
        "created_at": _iso(created_at),
        "last_accessed_at": _iso(created_at),
        "expires_at": _iso(created_at + dt.timedelta(hours=PROJECT_TTL_HOURS)),
        "retention_hours": PROJECT_TTL_HOURS,
        "access_token_sha256": _token_hash(access_token),
        "uploads": [],
        "runs": [],
    }
    save_manifest(project_id, manifest)
    return {**public_manifest(manifest), "project_token": access_token}


def project_path(project_id: str) -> Path:
    path = _validated_project_path(project_id)
    if not path.is_dir():
        raise FileNotFoundError("Unknown project")
    return path


def load_manifest(project_id: str) -> dict[str, Any]:
    return json.loads((project_path(project_id) / "manifest.json").read_text(encoding="utf-8"))


def save_manifest(project_id: str, manifest: dict[str, Any]) -> None:
    path = _validated_project_path(project_id)
    path.mkdir(parents=True, exist_ok=True)
    (path / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8"
    )


def require_project(project_id: str | None, access_token: str | None, *, touch: bool = True) -> dict[str, Any]:
    with _RETENTION_LOCK:
        return _require_project(project_id, access_token, touch=touch)


def _require_project(project_id: str | None, access_token: str | None, *, touch: bool) -> dict[str, Any]:
    if not project_id:
        raise ProjectAccessError("Project identifier is required")
    try:
        manifest = load_manifest(project_id)
    except FileNotFoundError as exc:
        raise ProjectAccessError("Project is unavailable or has expired") from exc
    expected = manifest.get("access_token_sha256", "")
    supplied = _token_hash(access_token or "")
    if not expected or not hmac.compare_digest(expected, supplied):
        raise ProjectAccessError("Invalid or missing project access token")
    now = _utcnow()
    try:
        expiry = dt.datetime.fromisoformat(manifest["expires_at"])
        if expiry.tzinfo is None:
            expiry = expiry.replace(tzinfo=dt.timezone.utc)
    except (KeyError, TypeError, ValueError) as exc:
        raise ProjectAccessError("Project retention metadata is invalid") from exc
    if expiry <= now:
        raise ProjectAccessError("Project is unavailable or has expired")
    if touch:
        manifest["last_accessed_at"] = _iso(now)
        manifest["expires_at"] = _iso(now + dt.timedelta(hours=PROJECT_TTL_HOURS))
        save_manifest(project_id, manifest)
    return public_manifest(manifest)


def delete_project(project_id: str, access_token: str | None) -> None:
    with _RETENTION_LOCK:
        require_project(project_id, access_token, touch=False)
        shutil.rmtree(project_path(project_id))


def save_upload(
    project_id: str,
    filename: str,
    raw: bytes,
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    path = project_path(project_id)
    safe = _safe_name(filename)
    target = path / "uploads" / safe
    if target.exists():
        stem, suffix = target.stem, target.suffix
        index = 2
        while target.exists():
            target = path / "uploads" / f"{stem}_{index}{suffix}"
            index += 1
    target.write_bytes(raw)
    sha = hashlib.sha256(raw).hexdigest()
    item = {
        "name": target.name,
        "original_name": filename,
        "relative_path": str(target.relative_to(ROOT)).replace("\\", "/"),
        "bytes": len(raw),
        "sha256": sha,
        **(metadata or {}),
    }
    manifest = load_manifest(project_id)
    manifest.setdefault("uploads", []).append(item)
    save_manifest(project_id, manifest)
    return item


def add_run(project_id: str, run: dict[str, Any]) -> None:
    manifest = load_manifest(project_id)
    manifest.setdefault("runs", []).append(run)
    save_manifest(project_id, manifest)
