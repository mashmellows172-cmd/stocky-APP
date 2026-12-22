from __future__ import annotations

import base64
import csv
import hashlib
import io
import json
import threading
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request

import pytest

import stocky.sync_csv as sync_csv
from stocky.presets import Config
from stocky.sync_csv import (
    CSV_COLUMNS,
    SCHEMA_VERSION,
    SYNC_CLOUD_PROVIDERS,
    SYNC_WEBHOOK_METHODS,
    FolderWatcher,
    SyncBundle,
    SyncConfigError,
    SyncDeliveryError,
    SyncSecurityError,
    SyncSummary,
    _SafeRedirectHandler,
    atomic_write_bytes,
    detect_telegram_chat_id,
    build_normalized_csv,
    build_normalized_json,
    build_sync_bundle,
    export_normalized_files,
    run_sync,
    sync_to_folder,
    sync_to_github,
    sync_to_telegram,
    sync_to_webhook,
    test_cloud_connection as _test_cloud_connection,
    test_telegram_connection as _test_telegram_connection,
    validate_https_url,
)


class _FakeResponse:
    def __init__(self, body: bytes = b"{}", status: int = 200) -> None:
        self._body = body
        self.status = status

    def getcode(self) -> int:
        return self.status

    def read(self, amt: int | None = None) -> bytes:
        return self._body if amt is None else self._body[:amt]

    def __enter__(self) -> "_FakeResponse":
        return self

    def __exit__(self, *args) -> None:
        return None


def _mock_opener(monkeypatch, handler):
    calls: list[tuple[Request, float | None]] = []

    class FakeOpener:
        def open(self, req: Request, timeout: float | None = None):
            calls.append((req, timeout))
            return handler(req)

    monkeypatch.setattr(sync_csv, "build_opener", lambda *handlers: FakeOpener())
    return calls


def test_public_constants_and_exceptions():
    assert len(CSV_COLUMNS) == 13
    assert SCHEMA_VERSION == 1
    assert SYNC_CLOUD_PROVIDERS == ("webhook", "github")
    assert SYNC_WEBHOOK_METHODS == ("POST", "PUT")
    assert issubclass(SyncConfigError, ValueError)
    assert issubclass(SyncSecurityError, ValueError)
    assert issubclass(SyncDeliveryError, RuntimeError)


def test_build_normalized_csv_format_and_zero_stock(report_mini):
    csv_all = build_normalized_csv(report_mini, include_zero_stock=True)
    assert csv_all.startswith(b"\xef\xbb\xbf")
    text = csv_all.decode("utf-8-sig")
    assert "\r\n" in text
    assert "\n" not in text.replace("\r\n", "")

    reader = list(csv.reader(io.StringIO(text)))
    assert tuple(reader[0]) == CSV_COLUMNS
    assert len(reader) == 6  # header + 5 items (including 2 zero-stock)

    # ALFA row has area 9 (TELEFONIA) and alt barcode
    alfa = next(r for r in reader[1:] if r[3] == "00001234")
    assert alfa[0] == "9"
    assert alfa[1] == "TELEFONIA"
    assert alfa[5] == "07501068898989"
    assert alfa[10] == "1"
    assert alfa[11] == "59990"

    csv_nonzero = build_normalized_csv(report_mini, include_zero_stock=False)
    reader_nz = list(csv.reader(io.StringIO(csv_nonzero.decode("utf-8-sig"))))
    assert len(reader_nz) == 4  # header + 3 items with disponible > 0


def test_build_normalized_json_schema(report_mini):
    raw = build_normalized_json(
        report_mini,
        include_zero_stock=False,
        generated_at="2026-12-08T12:00:00+00:00",
        source_file=r"C:\privado\reporte.csv",
    )
    doc = json.loads(raw.decode("utf-8"))
    assert doc["schema_version"] == 1
    assert doc["generated_at"] == "2026-12-08T12:00:00+00:00"
    assert doc["source_file"] == "reporte.csv"
    assert doc["dependencia"] == "10 MAIPU"
    assert doc["fecha"] == "17/06/2026"
    assert doc["hora"] == "10:06:36"
    assert doc["item_count"] == 3
    assert doc["unknown_lines"] == 0
    assert doc["conflicts"] == 0
    assert len(doc["items"]) == 3
    assert doc["items"][1]["codigos_alternativos"] == ["07501068898989"]


def test_build_sync_bundle_and_export_normalized_files(report_mini, tmp_path):
    raw_csv = tmp_path / "origen" / "stock_tienda.csv"
    raw_csv.parent.mkdir()
    raw_csv.write_bytes(b"RAW|DATA\n")

    bundle = build_sync_bundle(report_mini, raw_csv_path=raw_csv, include_raw_csv=True)
    assert isinstance(bundle, SyncBundle)
    assert bundle.sha256 == hashlib.sha256(bundle.csv_bytes).hexdigest()
    assert bundle.raw_csv_bytes == b"RAW|DATA\n"
    assert bundle.raw_csv_name == "stock_tienda.csv"

    dest = tmp_path / "destino"
    written = export_normalized_files(bundle, dest)
    names = {p.name for p in written}
    assert names == {"stock_actual.csv", "stock_actual.json", "stock_tienda.csv"}
    assert [p.name for p in dest.iterdir() if p.suffix == ".tmp"] == []


def test_atomic_write_bytes_replaces_cleanly(tmp_path):
    target = tmp_path / "sub" / "data.bin"
    atomic_write_bytes(target, b"primero")
    assert target.read_bytes() == b"primero"
    atomic_write_bytes(target, b"segundo")
    assert target.read_bytes() == b"segundo"
    assert [p.name for p in target.parent.iterdir()] == ["data.bin"]


def test_validate_https_url_rules():
    assert validate_https_url("https://example.com/hook") == "https://example.com/hook"
    assert validate_https_url("http://localhost:8080/hook") == "http://localhost:8080/hook"
    assert validate_https_url("http://127.0.0.1:9000") == "http://127.0.0.1:9000"
    assert validate_https_url("http://[::1]:5000/a") == "http://[::1]:5000/a"

    for bad in (
        "",
        "http://example.com/hook",
        "ftp://example.com/file",
        "https://user:pass@example.com/hook",
        "https://user@example.com/hook",
        "https://example.com/bad\nheader",
        "https://example.com:notaport/hook",
        "javascript:alert(1)",
    ):
        with pytest.raises(SyncSecurityError):
            validate_https_url(bad)


def test_sync_to_folder_dedupe_and_force(report_mini, tmp_path):
    cfg_dir = tmp_path / "cfg"
    out_dir = tmp_path / "out"
    bundle = build_sync_bundle(report_mini)

    r1 = sync_to_folder(bundle, out_dir, config_dir=cfg_dir)
    assert r1.ok and not r1.skipped
    assert (out_dir / "stock_actual.csv").is_file()
    assert (out_dir / "stock_actual.json").is_file()
    assert [p.name for p in out_dir.iterdir() if p.suffix == ".tmp"] == []

    state_file = cfg_dir / "sync" / "state.json"
    assert state_file.is_file()
    state = json.loads(state_file.read_text(encoding="utf-8"))
    expected_key = hashlib.sha256(f"folder:{out_dir.resolve()}".encode("utf-8")).hexdigest()
    assert expected_key in state["entries"]

    r2 = sync_to_folder(bundle, out_dir, config_dir=cfg_dir)
    assert r2.ok and r2.skipped

    r3 = sync_to_folder(bundle, out_dir, config_dir=cfg_dir, force=True)
    assert r3.ok and not r3.skipped


def test_telegram_connection_send_and_token_redaction(report_mini, tmp_path, monkeypatch):
    secret_token = "123456:ABC-DEF_secret_token"
    bad_token = "999999:BAD_TOKEN_XYZ"
    sent_posts: list[tuple[str, str, bytes]] = []

    def handler(req: Request):
        url = req.full_url
        method = req.get_method()
        if method == "GET" and f"/bot{secret_token}/getMe" in url:
            return _FakeResponse(json.dumps({"ok": True, "result": {"username": "stocky_bot"}}).encode())
        if method == "GET" and f"/bot{secret_token}/getChat" in url:
            return _FakeResponse(json.dumps({"ok": True, "result": {"title": "Tienda Central"}}).encode())
        if method == "GET" and bad_token in url:
            raise HTTPError(
                url,
                401,
                "Unauthorized",
                {},
                io.BytesIO(f"unauthorized for bot{bad_token}".encode()),
            )
        if method == "POST" and f"/bot{secret_token}/sendDocument" in url:
            sent_posts.append((url, req.get_header("Content-type") or "", req.data or b""))
            return _FakeResponse(json.dumps({"ok": True, "result": {"message_id": 42}}).encode())
        raise URLError(f"unexpected {url}")

    _mock_opener(monkeypatch, handler)

    ok, msg = _test_telegram_connection(secret_token, "-100999")
    assert ok is True
    assert "stocky_bot" in msg and "Tienda Central" in msg

    ok_bad, err_msg = _test_telegram_connection(bad_token)
    assert ok_bad is False
    assert bad_token not in err_msg
    assert f"bot{bad_token}" not in err_msg
    assert "<REDACTED>" in err_msg

    bundle = build_sync_bundle(report_mini)
    cfg_dir = tmp_path / "cfg"
    res = sync_to_telegram(
        bundle,
        secret_token,
        "-100999",
        send_json=True,
        config_dir=cfg_dir,
    )
    assert res.ok and not res.skipped
    assert res.files == ("stock_actual.csv", "stock_actual.json")
    assert len(sent_posts) == 2
    assert "multipart/form-data; boundary=" in sent_posts[0][1]
    assert b'filename="stock_actual.csv"' in sent_posts[0][2]
    assert b'filename="stock_actual.json"' in sent_posts[1][2]

    # Deduplicación y force=True
    res_dup = sync_to_telegram(bundle, secret_token, "-100999", send_json=True, config_dir=cfg_dir)
    assert res_dup.ok and res_dup.skipped
    assert len(sent_posts) == 2

    res_force = sync_to_telegram(
        bundle, secret_token, "-100999", send_json=True, config_dir=cfg_dir, force=True
    )
    assert res_force.ok and not res_force.skipped
    assert len(sent_posts) == 4


def test_sync_to_telegram_redacts_token_on_network_and_http_errors(report_mini, tmp_path, monkeypatch):
    secret_token = "555777:SUPER_SECRET_BOT_KEY"
    bundle = build_sync_bundle(report_mini)

    def fail_network(req: Request):
        raise URLError(f"timeout reaching https://api.telegram.org/bot{secret_token}/sendDocument")

    _mock_opener(monkeypatch, fail_network)
    with pytest.raises(SyncDeliveryError) as exc_info:
        sync_to_telegram(bundle, secret_token, "-100999", config_dir=tmp_path / "cfg1")
    assert secret_token not in str(exc_info.value)
    assert "<REDACTED>" in str(exc_info.value)

    def fail_http(req: Request):
        raise HTTPError(
            req.full_url,
            403,
            "Forbidden",
            {},
            io.BytesIO(f"token bot{secret_token} rejected".encode()),
        )

    _mock_opener(monkeypatch, fail_http)
    with pytest.raises(SyncDeliveryError) as exc_http:
        sync_to_telegram(bundle, secret_token, "-100999", config_dir=tmp_path / "cfg2")
    assert secret_token not in str(exc_http.value)
    assert "<REDACTED>" in str(exc_http.value)


def test_github_sanitization_create_and_update_sha(report_mini, tmp_path, monkeypatch):
    bundle = build_sync_bundle(report_mini)

    with pytest.raises(SyncSecurityError):
        sync_to_github(bundle, "../bad", "repo", "tok", config_dir=tmp_path)
    with pytest.raises(SyncSecurityError):
        sync_to_github(bundle, "acme", "bad/repo", "tok", config_dir=tmp_path)
    with pytest.raises(SyncSecurityError):
        sync_to_github(bundle, "acme", "repo", "tok", branch="main..evil", config_dir=tmp_path)
    with pytest.raises(SyncSecurityError):
        sync_to_github(bundle, "acme", "repo", "tok", remote_dir="../escape", config_dir=tmp_path)

    requests_log: list[tuple[str, str, dict | None]] = []
    blob_seq = 0

    def handler(req: Request):
        nonlocal blob_seq
        url = req.full_url
        method = req.get_method()
        if method == "GET" and url.endswith("/branches/main"):
            requests_log.append(("GET", url, None))
            return _FakeResponse(b'{"name": "main"}')
        if method == "GET" and url.endswith("/git/ref/heads/main"):
            requests_log.append(("GET", url, None))
            return _FakeResponse(b'{"object": {"sha": "head_sha_1"}}')
        if method == "GET" and url.endswith("/git/commits/head_sha_1"):
            requests_log.append(("GET", url, None))
            return _FakeResponse(b'{"tree": {"sha": "base_tree_1"}}')
        if method == "POST" and url.endswith("/git/blobs"):
            blob_seq += 1
            payload = json.loads((req.data or b"{}").decode("utf-8"))
            requests_log.append(("POST", url, payload))
            return _FakeResponse(json.dumps({"sha": f"blob_{blob_seq}"}).encode("utf-8"))
        if method == "POST" and url.endswith("/git/trees"):
            payload = json.loads((req.data or b"{}").decode("utf-8"))
            requests_log.append(("POST", url, payload))
            return _FakeResponse(b'{"sha": "tree_new_1"}')
        if method == "POST" and url.endswith("/git/commits"):
            payload = json.loads((req.data or b"{}").decode("utf-8"))
            requests_log.append(("POST", url, payload))
            return _FakeResponse(b'{"sha": "commit_new_1"}')
        if method == "PATCH" and url.endswith("/git/refs/heads/main"):
            payload = json.loads((req.data or b"{}").decode("utf-8"))
            requests_log.append(("PATCH", url, payload))
            return _FakeResponse(b'{"object": {"sha": "commit_new_1"}}')
        raise AssertionError(f"Unexpected request: {method} {url}")

    _mock_opener(monkeypatch, handler)

    ok, msg = _test_cloud_connection(
        provider="github",
        github_owner="acme",
        github_repo="stock",
        github_branch="main",
        github_token="ghp_testtoken",
    )
    assert ok is True
    assert "acme/stock@main" in msg

    cfg_dir = tmp_path / "cfg"
    res = sync_to_github(
        bundle,
        "acme",
        "stock",
        "ghp_testtoken",
        branch="main",
        remote_dir="exports",
        config_dir=cfg_dir,
    )
    assert res.ok and not res.skipped
    blobs = [entry for entry in requests_log if entry[0] == "POST" and entry[1].endswith("/git/blobs")]
    trees = [entry for entry in requests_log if entry[0] == "POST" and entry[1].endswith("/git/trees")]
    commits = [entry for entry in requests_log if entry[0] == "POST" and entry[1].endswith("/git/commits")]
    patches = [entry for entry in requests_log if entry[0] == "PATCH"]
    assert len(blobs) == 2
    assert len(trees) == 1 and len(commits) == 1 and len(patches) == 1
    assert [item["path"] for item in trees[0][2]["tree"]] == [
        "exports/stock_actual.csv",
        "exports/stock_actual.json",
    ]
    assert base64.b64decode(blobs[0][2]["content"]) == bundle.csv_bytes
    assert base64.b64decode(blobs[1][2]["content"]) == bundle.json_bytes
    assert patches[0][2]["sha"] == "commit_new_1"


def test_webhook_sync_and_cross_origin_redirect_strips_auth(report_mini, tmp_path, monkeypatch):
    bundle = build_sync_bundle(report_mini)
    captured: list[tuple[dict[str, str], dict]] = []

    def handler(req: Request):
        body = json.loads((req.data or b"{}").decode("utf-8"))
        captured.append((dict(req.header_items()), body))
        return _FakeResponse(b"ok", status=200)

    _mock_opener(monkeypatch, handler)

    res = sync_to_webhook(
        bundle,
        "https://api.example.com/hook",
        method="PUT",
        auth_header="X-API-Key",
        token="super-secret-key",
        config_dir=tmp_path / "cfg",
    )
    assert res.ok and not res.skipped
    assert len(captured) == 1
    hdrs, payload = captured[0]
    lower_hdrs = {k.lower(): v for k, v in hdrs.items()}
    assert lower_hdrs["x-api-key"] == "super-secret-key"
    assert lower_hdrs["x-stocky-sha256"] == bundle.sha256
    assert payload["sha256"] == bundle.sha256
    assert payload["json"]["item_count"] == bundle.item_count
    assert base64.b64decode(payload["csv_base64"]) == bundle.csv_bytes

    # Cross-origin redirect strips sensitive headers while same-origin keeps them
    redirect_handler = _SafeRedirectHandler(sensitive_headers=("Authorization", "X-API-Key"))
    orig_req = Request(
        "https://origin-a.example.com/hook",
        headers={"Authorization": "Bearer secret", "X-API-Key": "secret", "X-Trace": "1"},
        method="GET",
    )
    orig_req.add_unredirected_header("Cookie", "sid=abc")

    cross_req = redirect_handler.redirect_request(
        orig_req,
        None,
        307,
        "Temporary Redirect",
        {},
        "https://origin-b.example.com/final",
    )
    assert cross_req is not None
    cross_headers = {k.lower() for k in cross_req.headers} | {k.lower() for k in cross_req.unredirected_hdrs}
    assert "authorization" not in cross_headers
    assert "x-api-key" not in cross_headers
    assert "cookie" not in cross_headers
    assert "x-trace" in cross_headers

    same_origin_source = Request(
        "https://origin-a.example.com/hook",
        headers={"Authorization": "Bearer secret", "X-API-Key": "secret"},
        method="GET",
    )
    same_req = redirect_handler.redirect_request(
        same_origin_source,
        None,
        307,
        "Temporary Redirect",
        {},
        "/v2/hook",
    )
    assert same_req is not None
    same_headers = {k.lower() for k in same_req.headers}
    assert "authorization" in same_headers
    assert "x-api-key" in same_headers

    with pytest.raises(SyncSecurityError):
        redirect_handler.redirect_request(
            same_origin_source,
            None,
            307,
            "Temporary Redirect",
            {},
            "http://insecure.example.com/hook",
        )


def test_cloud_connection_webhook_and_config_variants(monkeypatch):
    def handler(req: Request):
        body = json.loads((req.data or b"{}").decode("utf-8"))
        assert body["event"] == "stocky_ping"
        assert req.get_header("X-stocky-test") == "1"
        return _FakeResponse(b"pong", status=202)

    _mock_opener(monkeypatch, handler)

    cfg = Config(
        sync_cloud_provider="webhook",
        sync_webhook_url="https://hooks.example.com/stock",
        sync_webhook_method="POST",
        sync_webhook_auth_header="X-Webhook-Token",
        sync_webhook_token="wh_secret",
    )
    ok, msg = _test_cloud_connection(cfg)
    assert ok is True
    assert "HTTP 202" in msg

    ok_bad, bad_msg = _test_cloud_connection(provider="s3")
    assert ok_bad is False
    assert "no soportado" in bad_msg.lower()


def test_run_sync_aggregates_partial_failures(report_mini, tmp_path):
    cfg = Config(
        sync_folder_enabled=True,
        sync_folder_path=str(tmp_path / "sync_out"),
        sync_telegram_enabled=True,
        sync_telegram_token="12345:SECRET",
        sync_telegram_chat_id="",  # missing chat_id -> config error
        sync_cloud_enabled=True,
        sync_cloud_provider="webhook",
        sync_webhook_url="http://evil.com/insecure",  # security error
    )
    summary = run_sync(report_mini, cfg, config_dir=tmp_path / "cfg")
    assert isinstance(summary, SyncSummary)
    assert not summary.ok
    assert summary.sent_count == 1
    assert summary.error_count == 2
    assert (tmp_path / "sync_out" / "stock_actual.csv").is_file()
    for err in summary.errors:
        assert "12345:SECRET" not in err.message


def test_run_sync_emite_progreso_por_canal(report_mini, tmp_path):
    steps: list[tuple[str, int, int]] = []
    cfg = Config(
        sync_folder_enabled=True,
        sync_folder_path=str(tmp_path / "sync_out"),
    )
    summary = run_sync(
        report_mini,
        cfg,
        config_dir=tmp_path / "cfg",
        on_step=lambda text, done, total: steps.append((text, done, total)),
    )
    assert summary.ok
    assert any(done == 0 and total == 1 for _, done, total in steps)
    assert any(done == 1 and total == 1 for _, done, total in steps)


def test_folder_watcher_debounce_ignore_and_shutdown(tmp_path):
    watch_dir = tmp_path / "watch"
    watch_dir.mkdir()
    (watch_dir / "stock_actual.csv").write_text("ignored", encoding="utf-8")
    (watch_dir / "stock_actual.json").write_text("{}", encoding="utf-8")
    (watch_dir / ".hidden.csv").write_text("ignored", encoding="utf-8")
    (watch_dir / "~$temp.xlsx").write_text("ignored", encoding="utf-8")
    (watch_dir / "draft.tmp").write_text("ignored", encoding="utf-8")
    (watch_dir / "readme.md").write_text("ignored", encoding="utf-8")

    seen_files: list[Path] = []
    done_event = threading.Event()

    def on_file(path: Path):
        seen_files.append(path)
        done_event.set()

    watcher = FolderWatcher(
        watch_dir,
        on_file,
        interval_sec=0.05,
        debounce_sec=0.08,
    )
    watcher.start()
    try:
        assert watcher.is_running
        report_file = watch_dir / "existencias.csv"
        report_file.write_text("|09|RUBRO|1|002|DESC|1|1|1|1|100|0|\n", encoding="utf-8")
        assert done_event.wait(timeout=2.0)
        time.sleep(0.15)
        assert seen_files == [report_file]
    finally:
        watcher.stop(timeout=2.0)
    assert not watcher.is_running


def test_detect_telegram_chat_id_encuentra_ultimo_chat_y_maneja_vacio(monkeypatch):
    def handler_ok(req: Request):
        assert "/getUpdates" in req.full_url
        payload = {
            "ok": True,
            "result": [
                {"update_id": 1, "message": {"chat": {"id": 111, "first_name": "Viejo"}}},
                {"update_id": 2, "message": {"chat": {"id": -100777, "title": "Stocky Móvil"}}},
            ],
        }
        return _FakeResponse(json.dumps(payload).encode("utf-8"), status=200)

    _mock_opener(monkeypatch, handler_ok)
    ok, chat_id, msg = detect_telegram_chat_id("12345:MI_TOKEN")
    assert ok is True
    assert chat_id == "-100777"
    assert "Stocky Móvil" in msg

    def handler_empty(req: Request):
        return _FakeResponse(json.dumps({"ok": True, "result": []}).encode("utf-8"), status=200)

    _mock_opener(monkeypatch, handler_empty)
    ok_empty, cid_empty, msg_empty = detect_telegram_chat_id("12345:MI_TOKEN")
    assert ok_empty is False
    assert cid_empty == ""
    assert "hola" in msg_empty.lower()
