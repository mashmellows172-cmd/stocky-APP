"""Consulta en línea al repositorio de GitHub y actualización automática de Stocky."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .version import VERSION

REPOSITORY = "mashmellows172-cmd/stocky-APP"
BRANCH = "main"
RELEASE_API = f"https://api.github.com/repos/{REPOSITORY}/releases/latest"
COMMIT_API = f"https://api.github.com/repos/{REPOSITORY}/commits/{BRANCH}"
ARCHIVE_URL = f"https://github.com/{REPOSITORY}/archive/refs/heads/{BRANCH}.zip"
MAX_ASSET_SIZE = 128 * 1024 * 1024
GITHUB_DOWNLOAD_HOSTS = {
    "github.com",
    "release-assets.githubusercontent.com",
    "objects.githubusercontent.com",
    "codeload.github.com",
}
_SOURCE_ENTRIES = (
    "stocky",
    "assets",
    "herramientas",
    "tests",
    "requirements.txt",
    "requirements-dev.txt",
    "README.md",
    "CHANGELOG.md",
    "conftest.py",
    "pytest.ini",
)


@dataclass(frozen=True)
class Release:
    tag: str
    size: int
    sha256: str

    @property
    def url(self) -> str:
        return f"https://github.com/{REPOSITORY}/releases/download/{self.tag}/Stocky.exe"


@dataclass(frozen=True)
class RepoStatus:
    """Estado de versiones entre la copia local y el repositorio en GitHub."""

    current_version: str
    release: Release | None
    latest_release_tag: str | None
    remote_commit: str
    remote_commit_message: str
    remote_commit_date: str
    local_commit: str
    mode: str  # "portable" | "git" | "source"

    @property
    def has_portable_update(self) -> bool:
        return self.release is not None

    @property
    def has_source_update(self) -> bool:
        if self.mode == "portable":
            return False
        if self.release is not None:
            return True
        if self.remote_commit and self.local_commit:
            return self.remote_commit != self.local_commit
        # Sin commit local registrado en modo fuente, asumimos que conviene ofrecer sincronización
        # si la versión remota o commit remoto está disponible y nunca se registró.
        return bool(self.remote_commit and not self.local_commit)

    @property
    def update_available(self) -> bool:
        return self.has_portable_update if self.mode == "portable" else self.has_source_update


def _version(value: str) -> tuple[int, ...]:
    if not re.fullmatch(r"v?[0-9]{4}\.[0-9]{1,2}\.[0-9]{1,2}(?:\.[0-9]{1,4})?", value):
        raise ValueError("Versión de Stocky inválida.")
    parts = tuple(map(int, value.removeprefix("v").split(".")))
    return parts if len(parts) == 4 else (*parts, 0)


def parse_release(data: dict, current: str = VERSION) -> Release | None:
    tag = data.get("tag_name", "")
    if data.get("draft") is not False or data.get("prerelease") is not False:
        return None
    if not isinstance(tag, str) or not tag.startswith("v"):
        return None
    try:
        target_ver = _version(tag)
        current_ver = _version(current)
    except ValueError:
        return None
    if target_ver <= current_ver:
        return None
    raw_assets = data.get("assets")
    if not isinstance(raw_assets, list):
        raise ValueError("La publicación no contiene archivos adjuntos.")
    assets = [asset for asset in raw_assets if isinstance(asset, dict) and asset.get("name") == "Stocky.exe"]
    if len(assets) != 1:
        raise ValueError("La publicación no trae un Stocky.exe único.")
    asset = assets[0]
    digest, size = asset.get("digest"), asset.get("size")
    if (
        asset.get("state") != "uploaded"
        or type(size) is not int
        or not 0 < size <= MAX_ASSET_SIZE
        or not isinstance(digest, str)
        or not re.fullmatch(r"sha256:[a-fA-F0-9]{64}", digest)
    ):
        raise ValueError("La publicación no trae tamaño y SHA-256 verificables.")
    release = Release(tag, size, digest[7:].lower())
    if asset.get("browser_download_url") != release.url:
        raise ValueError("El ejecutable no pertenece a la publicación de Stocky.")
    return release


class _GitHubRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        url = urlsplit(newurl)
        if url.scheme != "https" or url.netloc.lower() not in GITHUB_DOWNLOAD_HOSTS:
            raise ValueError("GitHub redirigió la descarga a un origen inesperado.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


import threading

_ETAG_LOCK = threading.Lock()
_ETAG_CACHE: dict[str, tuple[str, dict]] = {}


def _open(url: str, extra_headers: dict[str, str] | None = None):
    headers = {"User-Agent": "Stocky-Portable-Updater", **(extra_headers or {})}
    request = Request(url, headers=headers)
    return build_opener(_GitHubRedirects()).open(request, timeout=10)


def _read_json(url: str) -> dict:
    with _ETAG_LOCK:
        cached = _ETAG_CACHE.get(url)
    extra = {"If-None-Match": cached[0]} if cached else None
    try:
        try:
            cm = _open(url, extra_headers=extra) if extra else _open(url)
        except TypeError:
            cm = _open(url)
        with cm as response:
            data = response.read(1024 * 1024 + 1)
            headers_obj = getattr(response, "headers", None)
            etag = headers_obj.get("ETag") if headers_obj else None
    except HTTPError as exc:
        if exc.code == 304 and cached is not None:
            return dict(cached[1])
        raise
    if len(data) > 1024 * 1024:
        raise ValueError("La respuesta de GitHub excede el tamaño esperado.")
    parsed = json.loads(data)
    if etag and isinstance(parsed, dict):
        with _ETAG_LOCK:
            _ETAG_CACHE[url] = (etag, parsed)
    return parsed


def check_release() -> Release | None:
    return parse_release(_read_json(RELEASE_API))


def local_git_commit(project_root: Path) -> str:
    """Obtiene el hash corto del commit local si existe Git y un repositorio válido."""
    if not (Path(project_root) / ".git").exists():
        return ""
    try:
        res = subprocess.run(
            ["git", "rev-parse", "--short=7", "HEAD"],
            cwd=project_root,
            capture_output=True,
            text=True,
            timeout=5,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return res.stdout.strip()[:7] if res.returncode == 0 else ""
    except Exception:
        return ""


def check_repo_status(
    current: str = VERSION,
    local_commit: str = "",
    project_root: Path | None = None,
    frozen: bool | None = None,
) -> RepoStatus:
    """Consulta en línea la última release y el último commit en main de GitHub."""
    is_frozen = getattr(sys, "frozen", False) if frozen is None else frozen
    root = Path(project_root) if project_root is not None else Path(__file__).resolve().parents[1]
    if is_frozen:
        mode = "portable"
        resolved_local = ""
    elif (root / ".git").exists() and shutil.which("git"):
        mode = "git"
        resolved_local = local_git_commit(root) or (local_commit or "")[:7]
    else:
        mode = "source"
        resolved_local = (local_commit or "")[:7]

    release: Release | None = None
    latest_tag: str | None = None
    release_err: Exception | None = None
    try:
        release_data = _read_json(RELEASE_API)
        tag = release_data.get("tag_name")
        if isinstance(tag, str) and tag.startswith("v"):
            latest_tag = tag
        release = parse_release(release_data, current=current)
    except HTTPError as exc:
        if exc.code != 404:
            release_err = exc
    except Exception as exc:
        release_err = exc

    remote_commit = ""
    remote_message = ""
    remote_date = ""
    commit_err: Exception | None = None
    try:
        commit_data = _read_json(COMMIT_API)
        sha = str(commit_data.get("sha") or "")
        remote_commit = sha[:7]
        commit_meta = commit_data.get("commit") or {}
        raw_msg = str(commit_meta.get("message") or "").strip().splitlines()
        remote_message = raw_msg[0] if raw_msg else ""
        author = commit_meta.get("author") or {}
        remote_date = str(author.get("date") or "")[:10]
    except Exception as exc:
        commit_err = exc

    if release_err is not None and commit_err is not None:
        raise release_err
    if mode == "portable" and release_err is not None and not latest_tag:
        raise release_err

    return RepoStatus(
        current_version=current,
        release=release,
        latest_release_tag=latest_tag,
        remote_commit=remote_commit,
        remote_commit_message=remote_message,
        remote_commit_date=remote_date,
        local_commit=resolved_local,
        mode=mode,
    )


def download_release(
    release: Release,
    target: Path,
    on_progress: Callable[[int, int], None] | None = None,
) -> Path:
    digest = hashlib.sha256()
    size = 0
    deadline = time.monotonic() + 180
    with tempfile.NamedTemporaryFile(
        dir=target.parent,
        prefix=f".{target.name}-",
        suffix=".download",
        delete=False,
    ) as output:
        path = Path(output.name)
        try:
            with _open(release.url) as response:
                while block := response.read1(128 * 1024):
                    size += len(block)
                    if size > release.size or time.monotonic() > deadline:
                        raise ValueError("La descarga de Stocky superó su tamaño o tiempo esperado.")
                    digest.update(block)
                    output.write(block)
                    if on_progress is not None:
                        on_progress(size, release.size)
            if size != release.size or digest.hexdigest() != release.sha256:
                raise ValueError("El tamaño o el SHA-256 del archivo descargado no coincide.")
        except BaseException:
            output.close()
            path.unlink(missing_ok=True)
            raise
    return path


# File.Replace hace el reemplazo y el respaldo en una operación. El reintento
# cubre el tiempo de salida del proceso externo de PyInstaller one-file.
_REPLACE_AFTER_CLOSE = """
$ErrorActionPreference = 'Stop'
$target = $env:STOCKY_UPDATE_TARGET
$stage = $env:STOCKY_UPDATE_STAGE
$log = $target + '.update-error.txt'
function Get-StockyHash([string]$path) {
    $stream = [IO.File]::OpenRead($path)
    $algorithm = [Security.Cryptography.SHA256]::Create()
    try {
        return [BitConverter]::ToString($algorithm.ComputeHash($stream)).Replace('-', '')
    } finally {
        $algorithm.Dispose()
        $stream.Dispose()
    }
}
try {
    try {
        $owner = [Diagnostics.Process]::GetProcessById([int]$env:STOCKY_UPDATE_PID)
    } catch [ArgumentException] {
        $owner = $null
    }
    if ($null -ne $owner -and -not $owner.WaitForExit(45000)) {
        throw 'Stocky todavía está abierto. Vuelve a preparar la actualización al cerrar.'
    }
    $lockPath = $target + '.update-lock'
    $lock = [IO.File]::Open($lockPath, 'OpenOrCreate', 'ReadWrite', 'None')
    try {
        if ((Get-StockyHash $stage) -ne $env:STOCKY_UPDATE_HASH) {
            throw 'El archivo preparado no coincide con el SHA-256 esperado.'
        }
        if ((Get-StockyHash $target) -ne $env:STOCKY_RUNNING_HASH) {
            throw 'Stocky.exe ya cambió. Vuelve a buscar la última versión.'
        }
        for ($attempt = 0; $attempt -lt 20; $attempt++) {
            try {
                [IO.File]::Replace($stage, $target, ($target + '.previous.exe'))
                break
            } catch {
                if ($attempt -eq 19) { throw }
                [Threading.Thread]::Sleep(500)
            }
        }
        if ([IO.File]::Exists($log)) { [IO.File]::Delete($log) }
        if ($env:STOCKY_UPDATE_RELAUNCH -eq '1') {
            $arg = $env:STOCKY_UPDATE_RELAUNCH_ARG
            if ($arg) {
                $quotedArg = '"' + ($arg -replace '"', '\"') + '"'
                Start-Process -FilePath $target -ArgumentList $quotedArg
            } else {
                Start-Process -FilePath $target
            }
        }
    } finally {
        $lock.Dispose()
        try { if ([IO.File]::Exists($lockPath)) { [IO.File]::Delete($lockPath) } } catch {}
    }
} catch {
    [IO.File]::WriteAllText($log, $_.Exception.Message)
} finally {
    if ([IO.File]::Exists($stage)) { [IO.File]::Delete($stage) }
}
"""


def schedule_install(
    target: Path,
    stage: Path,
    release: Release,
    running_hash: str,
    *,
    relaunch: bool = False,
    relaunch_arg: str = "",
) -> None:
    powershell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    env = dict(
        os.environ,
        STOCKY_UPDATE_TARGET=str(target),
        STOCKY_UPDATE_STAGE=str(stage),
        STOCKY_UPDATE_PID=str(os.getpid()),
        STOCKY_UPDATE_HASH=release.sha256,
        STOCKY_RUNNING_HASH=running_hash,
        STOCKY_UPDATE_RELAUNCH="1" if relaunch else "0",
        STOCKY_UPDATE_RELAUNCH_ARG=relaunch_arg,
    )
    subprocess.Popen(
        [str(powershell), "-NoProfile", "-NonInteractive", "-Command", _REPLACE_AFTER_CLOSE],
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


def update_source_from_repo(project_root: Path, remote_commit: str = "") -> str:
    """Actualiza el código fuente local desde GitHub (git pull o archivo zip de main)."""
    root = Path(project_root).resolve()
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    if (root / ".git").exists() and shutil.which("git"):
        status = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=10,
            creationflags=flags,
        )
        if status.returncode != 0:
            raise RuntimeError("No se pudo verificar el estado de Git local.")
        if status.stdout.strip():
            raise RuntimeError(
                "Hay cambios locales sin confirmar en Git. Confirmalos o descartalos antes de actualizar."
            )
        pull = subprocess.run(
            ["git", "pull", "--ff-only", "origin", BRANCH],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=60,
            creationflags=flags,
        )
        if pull.returncode != 0:
            detail = (pull.stderr or pull.stdout or "").strip()
            raise RuntimeError(f"git pull falló: {detail}")
        return local_git_commit(root) or remote_commit

    with tempfile.TemporaryDirectory(prefix="stocky-src-update-") as tmp:
        tmp_dir = Path(tmp)
        zip_path = tmp_dir / "main.zip"
        size = 0
        deadline = time.monotonic() + 180
        with _open(ARCHIVE_URL) as response, zip_path.open("wb") as output:
            while block := response.read1(128 * 1024):
                size += len(block)
                if size > MAX_ASSET_SIZE or time.monotonic() > deadline:
                    raise ValueError("El paquete del repositorio superó el tamaño o tiempo esperado.")
                output.write(block)

        extract_root = (tmp_dir / "extract").resolve()
        extract_root.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(zip_path) as archive:
            for member in archive.infolist():
                target = (extract_root / member.filename).resolve()
                if not target.is_relative_to(extract_root):
                    raise ValueError("El archivo descargado contiene rutas inválidas.")
            archive.extractall(extract_root)

        candidates = [p for p in extract_root.iterdir() if p.is_dir() and (p / "stocky" / "version.py").is_file()]
        if len(candidates) != 1:
            raise ValueError("El paquete descargado de GitHub no contiene la estructura esperada de Stocky.")
        source_root = candidates[0]
        for entry in _SOURCE_ENTRIES:
            src = source_root / entry
            dst = root / entry
            if not src.exists():
                continue
            if src.is_dir():
                shutil.copytree(src, dst, dirs_exist_ok=True)
            else:
                shutil.copy2(src, dst)
    return remote_commit


def relaunch_source_app(project_root: Path, report_path: Path | None = None) -> None:
    """Reinicia Stocky ejecutando stocky/app.py con el intérprete actual."""
    if getattr(sys, "frozen", False):
        raise RuntimeError("relaunch_source_app solo aplica cuando Stocky corre desde código fuente.")
    entry = Path(project_root) / "stocky" / "app.py"
    if not entry.is_file():
        raise FileNotFoundError(f"No se encontró el punto de entrada: {entry}")
    cmd = [sys.executable, str(entry)]
    if report_path is not None:
        cmd.append(str(report_path))
    subprocess.Popen(
        cmd,
        cwd=project_root,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
