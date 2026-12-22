import hashlib
import io
from urllib.request import Request

import pytest

from stocky import updater


def _valid_release_payload(tag: str = "v2026.12.10", size: int = 128, sha: str | None = None) -> dict:
    digest = sha or ("a" * 64)
    return {
        "tag_name": tag,
        "draft": False,
        "prerelease": False,
        "assets": [
            {
                "name": "Stocky.exe",
                "state": "uploaded",
                "size": size,
                "digest": f"sha256:{digest}",
                "browser_download_url": (
                    f"https://github.com/{updater.REPOSITORY}/releases/download/{tag}/Stocky.exe"
                ),
            }
        ],
    }


def test_parse_release_acepta_version_nueva_y_rechaza_igual_o_menor():
    payload = _valid_release_payload("v2026.12.10")
    rel = updater.parse_release(payload, current="2026.12.01")
    assert rel is not None and rel.tag == "v2026.12.10"
    assert updater.parse_release(payload, current="2026.12.10") is None
    assert updater.parse_release(_valid_release_payload("v2026.11.24"), current="2026.12.01") is None


def test_parse_release_ignora_draft_y_prerelease():
    draft = _valid_release_payload()
    draft["draft"] = True
    assert updater.parse_release(draft, current="2026.12.01") is None

    pre = _valid_release_payload()
    pre["prerelease"] = True
    assert updater.parse_release(pre, current="2026.12.01") is None


def test_parse_release_rechaza_url_ajena():
    payload = _valid_release_payload()
    payload["assets"][0]["browser_download_url"] = "https://evil.example/Stocky.exe"
    with pytest.raises(ValueError):
        updater.parse_release(payload, current="2026.12.01")


def test_redirect_handler_rechaza_origen_inesperado():
    handler = updater._GitHubRedirects()
    req = Request("https://github.com/test")
    with pytest.raises(ValueError):
        handler.redirect_request(req, None, 302, "Found", {}, "https://evil.example/Stocky.exe")


def test_download_release_valida_tamano_y_sha256(tmp_path, monkeypatch):
    content = b"MZ-stocky-test-binary"
    sha = hashlib.sha256(content).hexdigest()
    release = updater.Release(tag="v2026.12.10", size=len(content), sha256=sha)
    target = tmp_path / "Stocky.exe"

    class FakeResponse(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *args):
            self.close()

    monkeypatch.setattr(updater, "_open", lambda _url: FakeResponse(content))
    downloaded = updater.download_release(release, target)
    assert downloaded.exists() and downloaded.read_bytes() == content

    bad_release = updater.Release(tag="v2026.12.10", size=len(content), sha256="0" * 64)
    monkeypatch.setattr(updater, "_open", lambda _url: FakeResponse(content))
    with pytest.raises(ValueError):
        updater.download_release(bad_release, target)
    # No deben quedar temporales .download huérfanos tras fallo
    assert not [p for p in tmp_path.glob("*.download") if p != downloaded]


def test_parse_release_maneja_assets_faltantes_y_tags_no_fecha():
    assert updater.parse_release({"tag_name": "v-custom", "draft": False, "prerelease": False}, current="2026.12.01") is None
    with pytest.raises(ValueError, match="adjuntos"):
        updater.parse_release({"tag_name": "v2026.12.10", "draft": False, "prerelease": False, "assets": None}, current="2026.12.01")


def test_check_repo_status_en_modo_source_detecta_commit_remoto(tmp_path, monkeypatch):
    def fake_json(url):
        if "releases" in url:
            return _valid_release_payload("v2026.12.01")
        return {
            "sha": "abcdef1234567890",
            "commit": {"message": "Mejoras\nDetalle", "author": {"date": "2026-12-08T10:00:00Z"}},
        }

    monkeypatch.setattr(updater, "_read_json", fake_json)
    status = updater.check_repo_status(current="2026.12.08", local_commit="121fb1f", project_root=tmp_path, frozen=False)
    assert status.mode == "source"
    assert status.remote_commit == "abcdef1"
    assert status.update_available is True


def test_update_source_from_repo_rechaza_zip_slip(tmp_path, monkeypatch):
    import zipfile

    zip_bytes = io.BytesIO()
    with zipfile.ZipFile(zip_bytes, "w") as zf:
        zf.writestr("../../evil.txt", "bad")
    payload = zip_bytes.getvalue()

    class FakeResp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *args):
            self.close()

    monkeypatch.setattr(updater, "_open", lambda _url: FakeResp(payload))
    with pytest.raises(ValueError, match="inválidas"):
        updater.update_source_from_repo(tmp_path, remote_commit="abcdef1")


def test_read_json_reutiliza_etag_en_http_304(monkeypatch):
    from urllib.error import HTTPError

    url = "https://api.github.com/repos/test/etag"
    updater._ETAG_CACHE.pop(url, None)

    class FakeResp(io.BytesIO):
        headers = {"ETag": '"v1"'}

        def __enter__(self):
            return self

        def __exit__(self, *args):
            self.close()

    calls = []

    def fake_open(target, extra_headers=None):
        calls.append(extra_headers)
        if len(calls) == 1:
            return FakeResp(b'{"tag_name": "v2026.12.09"}')
        raise HTTPError(target, 304, "Not Modified", {}, io.BytesIO(b""))

    monkeypatch.setattr(updater, "_open", fake_open)
    first = updater._read_json(url)
    second = updater._read_json(url)
    assert first == {"tag_name": "v2026.12.09"}
    assert second == first
    assert calls[1] == {"If-None-Match": '"v1"'}
