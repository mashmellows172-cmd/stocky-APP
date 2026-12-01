"""Descarga verificada y reemplazo del ejecutable portable de Stocky."""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .version import VERSION

REPOSITORY = "mashmellows172-cmd/stocky-APP"
RELEASE_API = f"https://api.github.com/repos/{REPOSITORY}/releases/latest"
MAX_ASSET_SIZE = 128 * 1024 * 1024
GITHUB_DOWNLOAD_HOSTS = {"github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com"}


@dataclass(frozen=True)
class Release:
    tag: str
    size: int
    sha256: str

    @property
    def url(self) -> str:
        return f"https://github.com/{REPOSITORY}/releases/download/{self.tag}/Stocky.exe"


def _version(value: str) -> tuple[int, ...]:
    if not re.fullmatch(r"v?[0-9]{4}\.[0-9]{1,2}\.[0-9]{1,2}(?:\.[0-9]{1,4})?", value):
        raise ValueError("Versión de Stocky inválida.")
    parts = tuple(map(int, value.removeprefix("v").split(".")))
    return parts if len(parts) == 4 else (*parts, 0)


def parse_release(data: dict, current: str = VERSION) -> Release | None:
    tag = data.get("tag_name", "")
    if data.get("draft") is not False or data.get("prerelease") is not False:
        return None
    if not isinstance(tag, str) or not tag.startswith("v") or _version(tag) <= _version(current):
        return None
    assets = [asset for asset in data["assets"] if asset["name"] == "Stocky.exe"]
    if len(assets) != 1:
        raise ValueError("La publicación no trae un Stocky.exe único.")
    asset = assets[0]
    digest, size = asset.get("digest"), asset.get("size")
    if (asset.get("state") != "uploaded" or type(size) is not int or not 0 < size <= MAX_ASSET_SIZE
            or not isinstance(digest, str) or not re.fullmatch(r"sha256:[a-fA-F0-9]{64}", digest)):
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


def _open(url: str):
    request = Request(url, headers={"User-Agent": "Stocky-Portable-Updater"})
    return build_opener(_GitHubRedirects()).open(request, timeout=10)


def check_release() -> Release | None:
    with _open(RELEASE_API) as response:
        data = response.read(1024 * 1024 + 1)
    if len(data) > 1024 * 1024:
        raise ValueError("La respuesta de GitHub excede el tamaño esperado.")
    return parse_release(json.loads(data))


def download_release(release: Release, target: Path) -> Path:
    digest = hashlib.sha256()
    size = 0
    deadline = time.monotonic() + 180
    with tempfile.NamedTemporaryFile(dir=target.parent, prefix=f".{target.name}-",
                                     suffix=".download", delete=False) as output:
        path = Path(output.name)
        try:
            with _open(release.url) as response:
                while block := response.read1(128 * 1024):
                    size += len(block)
                    if size > release.size or time.monotonic() > deadline:
                        raise ValueError("La descarga de Stocky superó su tamaño o tiempo esperado.")
                    digest.update(block)
                    output.write(block)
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
    $lock = [IO.File]::Open(($target + '.update-lock'), 'OpenOrCreate', 'ReadWrite', 'None')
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
    } finally {
        $lock.Dispose()
    }
} catch {
    [IO.File]::WriteAllText($log, $_.Exception.Message)
} finally {
    if ([IO.File]::Exists($stage)) { [IO.File]::Delete($stage) }
}
"""


def schedule_install(target: Path, stage: Path, release: Release, running_hash: str) -> None:
    powershell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    env = dict(os.environ, STOCKY_UPDATE_TARGET=str(target), STOCKY_UPDATE_STAGE=str(stage),
               STOCKY_UPDATE_PID=str(os.getpid()), STOCKY_UPDATE_HASH=release.sha256,
               STOCKY_RUNNING_HASH=running_hash)
    subprocess.Popen(
        [str(powershell), "-NoProfile", "-NonInteractive", "-Command", _REPLACE_AFTER_CLOSE],
        env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
