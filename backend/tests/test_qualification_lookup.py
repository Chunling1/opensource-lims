"""Unit and live-integration tests for the generic external qualification lookup adapter."""

from __future__ import annotations

import json
import logging
import os
import urllib.error
import urllib.parse
import urllib.request
from io import BytesIO
from pathlib import Path

import pytest

from app.adapters.integrations.qualification_lookup import (
    QualificationLookupClient,
    QualificationLookupConfig,
    QualificationLookupError,
    parse_locations_config,
)
from app.security import issue_token

pytest_plugins = ("testkit.fixtures",)


class _FakeResponse:
    def __init__(self, body: bytes, status: int = 200) -> None:
        self._body = body
        self.status = status

    def read(self) -> bytes:
        return self._body

    def __enter__(self) -> "_FakeResponse":
        return self

    def __exit__(self, *_args: object) -> None:
        return None


def _auth_header(scenario_factory) -> dict[str, str]:
    dept = scenario_factory.department(name="外部资质联调测试室")
    user = scenario_factory.user(dept, permissions=["entrust.registration.view"])
    return {"Authorization": "Bearer " + issue_token(user)}


def _sample_upstream_payload(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "library_id": "00000000-0000-4000-8000-000000000001",
        "page": 1,
        "page_size": 50,
        "total": 1,
        "future_root_field": {"ignored": True},
        "items": [
            {
                "id": "item-001",
                "lock_token": 2,
                "object_no": "1",
                "item_no": "1",
                "onsite_allowed": True,
                "object_name": "建筑材料",
                "item_name": "氧指数",
                "note": "通用备注",
                "category": "一、建筑材料",
                "category_path": ["一、建筑材料"],
                "locale": "en",
                "matched_locale": "zh-CN",
                "requested_locale": "en",
                "fallback": True,
                "available_locales": ["zh-CN"],
                "future_item_field": "tolerated",
                "details": [
                    {
                        "id": "det-001",
                        "effective_date": "2026-06-09",
                        "restriction_text": "仅限于室内常温样品，不得用于超高温试样",
                        "note": "明细备注",
                        "restriction_fallback": True,
                        "future_detail_field": [1, 2, 3],
                        "standards": [
                            {
                                "id": "std-001",
                                "raw": "《塑料 用氧指数法测定燃烧行为 第1部分：导则》 GB/T 2406.1-2008",
                                "name": "塑料 用氧指数法测定燃烧行为 第1部分：导则",
                                "code_raw": "GB/T 2406.1-2008",
                                "code_normalized": "GB/T2406.1-2008",
                                "edition_text": "2008",
                                "clauses_raw": "第 4 章",
                                "future_std_field": "ok",
                            }
                        ],
                        "calibration_segments": [],
                    }
                ],
            }
        ],
    }
    payload.update(overrides)
    return payload


def test_parse_locations_config_handles_valid_and_invalid_inputs() -> None:
    assert parse_locations_config("") == []
    assert parse_locations_config("not-json") == []
    assert parse_locations_config(
        json.dumps(
            [
                {"id": "loc-a", "label": "实验室 A"},
                {"id": "loc-a", "label": "重复忽略"},
                {"id": "", "label": "空ID忽略"},
                {"id": "loc-b"},
            ]
        )
    ) == [{"id": "loc-a", "label": "实验室 A"}, {"id": "loc-b", "label": "loc-b"}]


def test_client_disabled_and_param_validation() -> None:
    cfg = QualificationLookupConfig(base_url="", api_key="")
    client = QualificationLookupClient(cfg)

    with pytest.raises(QualificationLookupError) as exc_unconf:
        client.lookup(location_id="loc-1", category="cnas-testing", date="2026-10-01")
    assert exc_unconf.value.status_code == 503
    assert exc_unconf.value.error_code == "not_configured"

    configured = QualificationLookupClient(
        QualificationLookupConfig(base_url="http://127.0.0.1:59999", api_key="dummy-key")
    )
    bad_cases = [
        {"location_id": "", "category": "cnas-testing", "date": "2026-10-01"},
        {"location_id": "loc-1", "category": "unknown-cat", "date": "2026-10-01"},
        {"location_id": "loc-1", "category": "cnas-testing", "date": "2026/10/01"},
        {"location_id": "loc-1", "category": "cnas-testing", "date": "2026-02-30"},
        {"location_id": "loc-1", "category": "cnas-testing", "date": "2026-10-01", "locale": "xx"},
        {"location_id": "loc-1", "category": "cnas-testing", "date": "2026-10-01", "page": 0},
        {"location_id": "loc-1", "category": "cnas-testing", "date": "2026-10-01", "page_size": 101},
    ]
    for kwargs in bad_cases:
        with pytest.raises(QualificationLookupError) as exc:
            configured.lookup(**kwargs)
        assert exc.value.status_code == 400
        assert exc.value.error_code == "invalid_params"


def test_client_forward_compatibility_fallback_and_secret_redaction(caplog: pytest.LogCaptureFixture) -> None:
    secret = "secret_mock_token_never_log_me"
    captured: dict[str, object] = {}

    def fake_open(req: urllib.request.Request, timeout: float = 10.0) -> _FakeResponse:
        captured["url"] = req.full_url
        captured["auth"] = req.get_header("Authorization")
        captured["timeout"] = timeout
        return _FakeResponse(json.dumps(_sample_upstream_payload()).encode("utf-8"), 200)

    client = QualificationLookupClient(
        QualificationLookupConfig(base_url="https://qual.example.invalid", api_key=secret, timeout=7.5),
        opener=fake_open,
    )
    result = client.lookup(
        location_id="loc-1",
        category="cnas-testing",
        date="2026-10-01",
        locale="en",
        page=1,
        page_size=20,
    )
    assert captured["auth"] == f"Bearer {secret}"
    assert "locale=en" in str(captured["url"])
    assert captured["timeout"] == 7.5
    assert result["total"] == 1
    item = result["items"][0]
    assert item["fallback"] is True
    assert item["onsiteAllowed"] is True
    assert item["details"][0]["restrictionFallback"] is True
    assert "仅限于室内常温样品" in item["details"][0]["restrictionText"]
    assert item["details"][0]["standards"][0]["codeNormalized"] == "GB/T2406.1-2008"

    # Secret must never appear in logs even on 401/403/404 errors
    def fail_401(req: urllib.request.Request, timeout: float = 10.0) -> _FakeResponse:
        raise urllib.error.HTTPError(
            req.full_url, 401, "Unauthorized", {}, BytesIO(b'{"error":"authentication_required"}')
        )

    failing_client = QualificationLookupClient(
        QualificationLookupConfig(base_url="https://qual.example.invalid", api_key=secret),
        opener=fail_401,
    )
    with caplog.at_level(logging.DEBUG):
        with pytest.raises(QualificationLookupError) as exc:
            failing_client.lookup(location_id="loc-1", category="cnas-testing", date="2026-10-01")
    assert exc.value.status_code == 401
    assert secret not in str(exc.value)
    assert secret not in caplog.text


def test_client_iter_pages_collects_all_without_duplicates() -> None:
    pages = {
        "1": {"library_id": "lib-1", "page": 1, "page_size": 2, "total": 3, "items": [{"id": "a"}, {"id": "b"}]},
        "2": {"library_id": "lib-1", "page": 2, "page_size": 2, "total": 3, "items": [{"id": "c"}]},
    }

    def fake_open(req: urllib.request.Request, timeout: float = 10.0) -> _FakeResponse:
        qs = urllib.parse.parse_qs(urllib.parse.urlparse(req.full_url).query)
        pno = qs["page"][0]
        return _FakeResponse(json.dumps(pages[pno]).encode("utf-8"), 200)

    client = QualificationLookupClient(
        QualificationLookupConfig(base_url="https://qual.example.invalid", api_key="mock-key"),
        opener=fake_open,
    )
    collected_ids = [
        item["id"]
        for page_res in client.iter_pages(
            location_id="loc-1", category="cnas-testing", date="2026-10-01", page_size=2
        )
        for item in page_res["items"]
    ]
    assert collected_ids == ["a", "b", "c"]


def test_blueprint_status_lookup_and_error_isolation(isolated_client, scenario_factory, monkeypatch) -> None:
    hdr = _auth_header(scenario_factory)
    app = isolated_client.application

    # Unconfigured by default -> status.enabled False, lookup -> 503
    app.config["QUALIFICATION_API_BASE_URL"] = ""
    app.config["QUALIFICATION_API_KEY"] = ""
    resp_status = isolated_client.get("/api/integrations/qualification/status", headers=hdr)
    assert resp_status.status_code == 200
    status_data = resp_status.get_json()["data"]
    assert status_data["enabled"] is False
    assert "apiKey" not in status_data

    resp_503 = isolated_client.get(
        "/api/integrations/qualification/lookup?location_id=loc-1&category=cnas-testing&date=2026-10-01",
        headers=hdr,
    )
    assert resp_503.status_code == 503

    # Configure and stub upstream error translations
    secret = "mock_plugin_secret_value"
    app.config["QUALIFICATION_API_BASE_URL"] = "https://qual.example.invalid"
    app.config["QUALIFICATION_API_KEY"] = secret
    app.config["QUALIFICATION_API_LOCATIONS"] = json.dumps([{"id": "loc-1", "label": "示例站点"}])

    resp_enabled = isolated_client.get("/api/integrations/qualification/status", headers=hdr)
    assert resp_enabled.status_code == 200
    assert resp_enabled.get_json()["data"]["enabled"] is True
    assert resp_enabled.get_json()["data"]["locations"] == [{"id": "loc-1", "label": "示例站点"}]
    assert secret not in resp_enabled.get_data(as_text=True)

    # Upstream 401/403 must translate to 502 so client LIMS JWT stays intact
    def raise_auth(self, **_kwargs):
        raise QualificationLookupError(401, "authentication_required", "外部资质服务认证失败")

    monkeypatch.setattr(QualificationLookupClient, "lookup", raise_auth)
    resp_upstream_auth = isolated_client.get(
        "/api/integrations/qualification/lookup?location_id=loc-1&category=cnas-testing&date=2026-10-01",
        headers=hdr,
    )
    assert resp_upstream_auth.status_code == 502
    assert resp_upstream_auth.get_json()["error"] == "upstream_authentication_required"
    assert secret not in resp_upstream_auth.get_data(as_text=True)

    # Timeout -> 504
    def raise_timeout(self, **_kwargs):
        raise QualificationLookupError(504, "upstream_timeout", "外部资质服务请求超时")

    monkeypatch.setattr(QualificationLookupClient, "lookup", raise_timeout)
    resp_timeout = isolated_client.get(
        "/api/integrations/qualification/lookup?location_id=loc-1&category=cnas-testing&date=2026-10-01",
        headers=hdr,
    )
    assert resp_timeout.status_code == 504


def test_env_contract_uses_no_hardcoded_live_keys() -> None:
    sample_env_key = os.environ.get("QUALIFICATION_API_KEY", "")
    repo_root = Path(__file__).resolve().parents[2]
    if sample_env_key and len(sample_env_key) > 12:
        for py_file in (repo_root / "backend" / "app").rglob("*.py"):
            assert sample_env_key not in py_file.read_text(encoding="utf-8")


def test_commercial_search_facets_verify_and_rate_limit(isolated_client, scenario_factory) -> None:
    """Verify commercial anti-scraping search, facets, batch verify, and 429 translation."""
    configured = QualificationLookupClient(
        QualificationLookupConfig(base_url="https://qual.example.invalid", api_key="mock-search-key")
    )
    # Anti-scraping validation before hitting upstream
    with pytest.raises(QualificationLookupError) as e_1char:
        configured.search(query="拉", as_of="2026-10-01")
    assert e_1char.value.status_code == 400
    with pytest.raises(QualificationLookupError) as e_empty_p2:
        configured.search(query="", page=2, page_size=20)
    assert e_empty_p2.value.status_code == 400
    with pytest.raises(QualificationLookupError) as e_depth:
        configured.search(query="拉伸", page=6, page_size=20)
    assert e_depth.value.status_code == 400

    # Mock upstream responses for facets, search (with CMA+CNAS & 一单一库 badges), verify, and 429
    def fake_open(req: urllib.request.Request, timeout: float = 10.0) -> _FakeResponse:
        if "/api/scope/facets" in req.full_url:
            return _FakeResponse(
                json.dumps(
                    {
                        "as_of": "2026-10-01",
                        "locations": [
                            {"id": "loc-1", "name": "实验室A", "address": "测试路1号", "active_categories": ["cma-testing", "cnas-testing"], "has_cma": True, "has_cnas": True}
                        ],
                        "categories": ["金属材料"],
                        "supported_schemes": ["all", "cma", "cnas"],
                        "active_yidan_yiku": {"configured": True, "id": "yy-1", "catalog_month": "2026-07", "effective_date": "2026-07-01", "entry_count": 895},
                        "search_rules": {"min_effective_query_chars": 2, "empty_preview_max_page_size": 20, "max_page": 5, "max_page_size": 50},
                    }
                ).encode("utf-8")
            )
        if "/api/scope/search" in req.full_url:
            if "trigger429" in req.full_url:
                raise urllib.error.HTTPError(
                    req.full_url, 429, "Too Many Requests", {"Retry-After": "42"}, BytesIO(b'{"error":"rate_limit_exceeded"}')
                )
            return _FakeResponse(
                json.dumps(
                    {
                        "as_of": "2026-10-01",
                        "query": "拉伸",
                        "mode": "all",
                        "preview_only": False,
                        "page": 1,
                        "page_size": 20,
                        "max_page": 5,
                        "total": 1,
                        "has_more": False,
                        "yidan_yiku": {"configured": True, "catalog_month": "2026-07", "effective_date": "2026-07-01"},
                        "items": [
                            {
                                "match_key": "loc-1|GB/T228.1-2021|金属材料|拉伸试验",
                                "location_id": "loc-1",
                                "location_name": "实验室A",
                                "object_name": "金属材料",
                                "item_name": "拉伸试验",
                                "category": "金属材料",
                                "category_path": ["金属材料"],
                                "standard_code": "GB/T 228.1-2021",
                                "code_normalized": "GB/T228.1-2021",
                                "standard_name": "金属材料拉伸试验",
                                "locale": "zh-CN",
                                "requested_locale": "zh-CN",
                                "fallback": False,
                                "has_cma": True,
                                "has_cnas": True,
                                "in_yidan_yiku": False,
                                "yidan_yiku_version_mismatch": False,
                                "yidan_yiku_catalog_month": "2026-07",
                                "yidan_yiku_catalog_editions": [],
                                "cma_seal_eligible": False,
                                "cnas_seal_eligible": True,
                                "badges": ["CMA资质", "非一单一库", "CNAS资质"],
                                "has_restriction": True,
                                "schemes": {
                                    "cma": {"qualification_category": "cma-testing", "restriction_text": "CMA限制"},
                                    "cnas": {"qualification_category": "cnas-testing", "restriction_text": "CNAS限制"},
                                },
                            }
                        ],
                    }
                ).encode("utf-8")
            )
        if "/api/scope/verify" in req.full_url:
            return _FakeResponse(
                json.dumps(
                    {
                        "as_of": "2026-10-01",
                        "yidan_yiku": {"configured": True, "catalog_month": "2026-07", "effective_date": "2026-07-01"},
                        "all_passed": False,
                        "results": [
                            {
                                "index": 0,
                                "location_id": "loc-1",
                                "location_name": "实验室A",
                                "standard_code": "GB/T 228.1-2021",
                                "code_normalized": "GB/T228.1-2021",
                                "object_name": "金属材料",
                                "item_name": "拉伸试验",
                                "matched": True,
                                "passed": False,
                                "has_cma": True,
                                "has_cnas": True,
                                "in_yidan_yiku": False,
                                "cma_seal_eligible": False,
                                "cnas_seal_eligible": True,
                                "badges": ["CMA资质", "非一单一库", "CNAS资质"],
                                "reasons": ["非一单一库，禁止盖 CMA 章"],
                                "warnings": ["[CMA限制] CMA限制"],
                                "schemes": {"cma": None, "cnas": None},
                            }
                        ],
                    }
                ).encode("utf-8")
            )
        raise AssertionError(f"unexpected url: {req.full_url}")

    client = QualificationLookupClient(
        QualificationLookupConfig(base_url="https://qual.example.invalid", api_key="mock-search-key"),
        opener=fake_open,
    )
    fac = client.facets(as_of="2026-10-01")
    assert fac["activeCatalog"]["catalogMonth"] == "2026-07"
    assert fac["locations"][0]["hasCma"] is True

    res = client.search(query="拉伸", as_of="2026-10-01")
    assert res["total"] == 1
    row = res["items"][0]
    assert row["badges"] == ["CMA资质", "非一单一库", "CNAS资质"]
    assert row["cmaSealEligible"] is False and row["cnasSealEligible"] is True
    assert row["schemes"]["cma"]["restrictionText"] == "CMA限制"
    assert row["schemes"]["cnas"]["restrictionText"] == "CNAS限制"

    ver = client.verify(
        as_of="2026-10-01",
        items=[{"location_id": "loc-1", "standard_code": "GB/T 228.1-2021", "object_name": "金属材料", "item_name": "拉伸试验", "require_cma_seal": True}],
    )
    assert ver["allPassed"] is False
    assert "非一单一库" in ver["results"][0]["reasons"][0]

    with pytest.raises(QualificationLookupError) as e_429:
        client.search(query="trigger429", as_of="2026-10-01")
    assert e_429.value.status_code == 429 and e_429.value.retry_after == 42

    # Also verify Flask blueprint endpoints expose /status supportsSearch + /facets /search /verify
    hdr = _auth_header(scenario_factory)
    app = isolated_client.application
    app.config["QUALIFICATION_API_BASE_URL"] = ""
    app.config["QUALIFICATION_API_KEY"] = ""
    r_st = isolated_client.get("/api/integrations/qualification/status", headers=hdr)
    assert r_st.status_code == 200 and r_st.get_json()["data"]["supportsSearch"] is True
    assert isolated_client.get("/api/integrations/qualification/facets", headers=hdr).status_code == 503
    assert isolated_client.get("/api/integrations/qualification/search?q=拉伸", headers=hdr).status_code == 503
    assert isolated_client.post("/api/integrations/qualification/verify", headers=hdr, json={"items": []}).status_code == 400


@pytest.mark.skipif(
    os.environ.get("QUALIFICATION_LIVE_TEST") != "1",
    reason="Set QUALIFICATION_LIVE_TEST=1 with runtime env vars to run live plugin integration tests",
)
def test_live_qualification_lookup_end_to_end(isolated_client, scenario_factory, caplog: pytest.LogCaptureFixture) -> None:
    base_url = os.environ["QUALIFICATION_API_BASE_URL"]
    api_key = os.environ["QUALIFICATION_API_KEY"]
    loc_small = os.environ["QUALIFICATION_TEST_LOC_SMALL"]
    loc_large = os.environ["QUALIFICATION_TEST_LOC_LARGE"]

    hdr = _auth_header(scenario_factory)
    app = isolated_client.application
    app.config["QUALIFICATION_API_BASE_URL"] = base_url
    app.config["QUALIFICATION_API_KEY"] = api_key
    app.config["QUALIFICATION_API_TIMEOUT"] = 10.0

    # 1) Small location: total=8 via real Flask proxy
    r_small = isolated_client.get(
        f"/api/integrations/qualification/lookup?location_id={loc_small}&category=cnas-testing&date=2026-10-01&page=1&page_size=20",
        headers=hdr,
    )
    assert r_small.status_code == 200, r_small.get_data(as_text=True)
    small_data = r_small.get_json()["data"]
    assert small_data["total"] == 8
    assert len(small_data["items"]) == 8

    # 2) Large location pagination: total=5255, page 1 & page 2 size=100 disjoint
    r_p1 = isolated_client.get(
        f"/api/integrations/qualification/lookup?location_id={loc_large}&category=cnas-testing&date=2026-10-01&page=1&page_size=100",
        headers=hdr,
    )
    r_p2 = isolated_client.get(
        f"/api/integrations/qualification/lookup?location_id={loc_large}&category=cnas-testing&date=2026-10-01&page=2&page_size=100",
        headers=hdr,
    )
    assert r_p1.status_code == 200 and r_p2.status_code == 200
    d1, d2 = r_p1.get_json()["data"], r_p2.get_json()["data"]
    assert d1["total"] == 5255 and d2["total"] == 5255
    ids1 = {x["id"] for x in d1["items"]}
    ids2 = {x["id"] for x in d2["items"]}
    assert len(ids1) == 100 and len(ids2) == 100 and not (ids1 & ids2)

    # 3) Expired date -> 404
    r_404 = isolated_client.get(
        f"/api/integrations/qualification/lookup?location_id={loc_small}&category=cnas-testing&date=2025-01-01",
        headers=hdr,
    )
    assert r_404.status_code == 404

    # 4) Wrong key -> client 401, proxy 502, secret absent from logs
    bad_client = QualificationLookupClient(
        QualificationLookupConfig(base_url=base_url, api_key="invalid_live_test_key")
    )
    with caplog.at_level(logging.DEBUG):
        with pytest.raises(QualificationLookupError) as exc_401:
            bad_client.lookup(location_id=loc_small, category="cnas-testing", date="2026-10-01")
    assert exc_401.value.status_code == 401
    assert api_key not in caplog.text
    assert "invalid_live_test_key" not in caplog.text

    # 5) Scope enforcement on non-lookup path -> 403 insufficient_scope
    req_403 = urllib.request.Request(
        f"{base_url.rstrip('/')}/api/auth/me",
        headers={"Authorization": f"Bearer {api_key}"},
        method="GET",
    )
    with pytest.raises(urllib.error.HTTPError) as exc_403:
        urllib.request.urlopen(req_403, timeout=10)
    assert exc_403.value.code == 403
    assert "insufficient_scope" in exc_403.value.read().decode("utf-8")
