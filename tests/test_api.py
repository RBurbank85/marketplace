import asyncio
import sqlite3
from typing import Any

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel, create_engine
from sqlmodel.pool import StaticPool

from api.main import app
from api import deps
from api.deps import get_db
from config.settings import settings


@pytest.fixture(name="session")
def session_fixture():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        yield session


@pytest.fixture(name="client")
def client_fixture(session: Session, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(settings, "api_auth_enabled", True)
    monkeypatch.setattr(settings, "api_key", "test-api-key")

    def get_db_override():
        return session

    app.dependency_overrides[get_db] = get_db_override
    client = TestClient(app, headers={"X-API-Key": "test-api-key"})
    yield client
    app.dependency_overrides.clear()


def test_root(client: TestClient):
    response = client.get("/")
    assert response.status_code == 200
    assert "MAIE / Market Desk" in response.text


def test_documented_fastapi_entrypoint_and_public_assets(client: TestClient):
    assert isinstance(app, FastAPI)

    dashboard = client.get("/dashboard")
    assert dashboard.status_code == 200
    assert "MAIE / Market Desk" in dashboard.text

    dashboard_script = client.get("/dashboard/assets/dashboard.js")
    assert dashboard_script.status_code == 200
    assert "loadDashboard" in dashboard_script.text

    openapi = client.get("/openapi.json")
    assert openapi.status_code == 200
    assert openapi.json()["info"]["title"] == "MAIE API"


def test_dashboard_has_accessible_review_semantics(client: TestClient):
    dashboard = client.get("/dashboard").text

    assert '<table class="queue-table">' in dashboard
    assert '<th scope="col">Listing</th>' in dashboard
    assert 'aria-modal="true"' in dashboard
    assert 'aria-describedby="drawer-description"' in dashboard
    assert (
        'id="operations-status" class="operations-status" '
        'role="status" aria-live="polite"' in dashboard
    )
    assert 'id="search-list" class="search-list" aria-live="polite"' in dashboard
    assert 'id="announcements" class="sr-only" role="status" aria-live="polite"' in dashboard


def test_dashboard_includes_collector_and_search_management(client: TestClient):
    dashboard = client.get("/dashboard").text
    script = client.get("/dashboard/assets/dashboard.js").text

    assert 'id="collector-controls"' in dashboard
    assert 'id="search-form"' in dashboard
    assert 'id="search-list"' in dashboard
    assert "saveCollector" in script
    assert 'getJson("/searches/")' in script


def test_dashboard_first_run_sequence_uses_live_data_without_exposing_api_key(
    client: TestClient,
):
    dashboard = client.get("/dashboard").text
    script = client.get("/dashboard/assets/dashboard.js").text

    assert 'aria-labelledby="launch-title"' in dashboard
    for step in ("auth", "collector", "location", "review", "analytics"):
        assert f'id="launch-{step}"' in dashboard
    assert 'href="#collector-controls"' in dashboard
    assert 'href="#search-location"' in dashboard
    assert 'href="#queue"' in dashboard
    assert 'href="#analytics-sync"' in dashboard
    assert (
        '<input id="api-key" name="api-key" type="password" autocomplete="off" '
        'placeholder="Enter API key">' in dashboard
    )
    assert 'apiKeyInput.value = window.localStorage.getItem("maie-api-key")' not in script
    assert 'headers["X-API-Key"] = apiKey' in script
    assert 'split(apiKey).join("[redacted]")' in script
    assert 'result.reason?.code === "analytics_snapshot_required"' in script
    assert "keyAction.hidden = authNotConfigured || authDisabled;" in script
    assert 'keyAction.textContent = authFailure ? "Enter key" : "Change key";' in script


def test_public_dashboard_paths_do_not_require_an_api_key(client: TestClient):
    client.headers.pop("X-API-Key")

    assert client.get("/").status_code == 200
    assert client.get("/dashboard").status_code == 200
    assert client.get("/dashboard/assets/dashboard.js").status_code == 200
    assert client.get("/docs").status_code == 200
    assert client.get("/openapi.json").status_code == 200


def test_protected_endpoint_requires_configured_api_key(client: TestClient):
    client.headers.pop("X-API-Key")
    response = client.get("/listings/")
    assert response.status_code == 401
    assert response.json()["detail"] == {
        "code": "authentication_required",
        "message": "API key required for this endpoint",
    }


def test_protected_endpoint_rejects_invalid_api_key(client: TestClient):
    response = client.get("/listings/", headers={"X-API-Key": "wrong-key"})
    assert response.status_code == 403
    assert response.json()["detail"] == {
        "code": "authentication_failed",
        "message": "Could not validate API key",
    }


def test_protected_endpoint_fails_closed_when_auth_is_enabled_without_key(
    client: TestClient, monkeypatch
):
    monkeypatch.setattr(settings, "api_key", None)
    monkeypatch.setattr(settings, "api_auth_enabled", True)
    client.headers.pop("X-API-Key")

    response = client.get("/listings/")

    assert response.status_code == 503
    assert response.json()["detail"] == {
        "code": "service_unavailable",
        "message": "API authentication is not configured",
    }


def test_protected_endpoint_accepts_configured_api_key(client: TestClient):
    response = client.get("/listings/", headers={"X-API-Key": settings.api_key})
    assert response.status_code == 200


def test_protected_json_endpoint_requires_key_without_dashboard_access(client: TestClient):
    client.headers.pop("X-API-Key")

    response = client.get("/scheduler/status")

    assert response.status_code == 401
    assert response.headers["content-type"].startswith("application/json")


def test_list_listings_empty(client: TestClient):
    response = client.get("/listings/")
    assert response.status_code == 200
    assert response.json()["items"] == []
    assert response.json()["pagination"] == {
        "offset": 0,
        "limit": 50,
        "total": 0,
        "has_more": False,
    }


def test_paginated_lists_validate_bounds_and_return_request_id(client: TestClient):
    response = client.get("/listings/?limit=101")
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "invalid_request"
    assert response.headers["X-Request-ID"] == response.json()["request_id"]


def test_paginated_resource_envelopes_are_documented(client: TestClient):
    openapi = client.get("/openapi.json").json()
    assert "PaginatedResponse_ListingRead_" in str(openapi["components"]["schemas"])
    for path in ("/listings/", "/opportunities/", "/queue/"):
        assert "application/json" in openapi["paths"][path]["get"]["responses"]["200"]["content"]


def test_create_listing(client: TestClient):
    response = client.post(
        "/listings/",
        json={
            "title": "Test Listing",
            "price": 100.0,
            "source": "test",
            "external_id": "test-1",
            "url": "http://test.com",
        },
    )
    assert response.status_code == 201
    data = response.json()
    assert data["title"] == "Test Listing"
    assert data["price"] == 100.0
    assert "id" in data


def test_duplicate_listing_identity_is_a_conflict(client: TestClient):
    payload = {"title": "Duplicate", "price": 10, "source": "test", "external_id": "same"}
    assert client.post("/listings/", json=payload).status_code == 201
    response = client.post("/listings/", json=payload)
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "duplicate_identity"


def test_missing_deletes_are_explicit_404s(client: TestClient):
    missing_id = "00000000-0000-0000-0000-000000000000"
    for resource in ("listings", "opportunities"):
        response = client.delete(f"/{resource}/{missing_id}")
        assert response.status_code == 404
        assert response.json()["detail"]["code"] == "not_found"


def test_invalid_ids_use_stable_validation_error(client: TestClient):
    response = client.get("/listings/not-a-uuid")
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "invalid_request"


def test_queue_invalid_transition_is_a_conflict(client: TestClient):
    created = client.post(
        "/opportunities/", json={"potential_profit": 25, "confidence_score": 0.8}
    )
    assert created.status_code == 201
    queue = client.get("/queue/").json()["items"][0]
    response = client.post(
        f"/queue/{queue['id']}/approve", json={"expected_version": queue["version"]}
    )
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "invalid_queue_transition"


def test_queue_stale_write_is_a_conflict(client: TestClient):
    client.post(
        "/opportunities/", json={"potential_profit": 25, "confidence_score": 0.8}
    )
    queue = client.get("/queue/").json()["items"][0]
    reviewed = client.post(
        f"/queue/{queue['id']}/review", json={"expected_version": queue["version"]}
    )
    assert reviewed.status_code == 200
    stale = client.post(
        f"/queue/{queue['id']}/approve", json={"expected_version": queue["version"]}
    )
    assert stale.status_code == 409
    assert stale.json()["detail"]["code"] == "stale_write"


def test_get_config(client: TestClient):
    response = client.get("/config/")
    assert response.status_code == 200
    data = response.json()
    assert "app_name" in data
    assert "ai_api_key" not in data
    assert "api_key" not in data
    assert "secret_key" not in data


def test_config_public_dump_redacts_configured_secret_values(client: TestClient, monkeypatch):
    monkeypatch.setattr(settings, "api_key", "do-not-return-api-key")
    monkeypatch.setattr(settings, "secret_key", "do-not-return-secret-key")

    response = client.get("/config/", headers={"X-API-Key": "do-not-return-api-key"})

    assert response.status_code == 200
    assert "do-not-return-api-key" not in response.text
    assert "do-not-return-secret-key" not in response.text


def test_api_auth_can_be_intentionally_disabled(client: TestClient, monkeypatch):
    monkeypatch.setattr(settings, "api_auth_enabled", False)
    client.headers.pop("X-API-Key")

    response = client.get("/listings/")

    assert response.status_code == 200


def test_list_collectors(client: TestClient):
    response = client.get("/collectors/")
    assert response.status_code == 200
    data = response.json()
    assert isinstance(data, list)
    # Should have at least one collector if they are discovered
    assert len(data) > 0


def test_list_categories(client: TestClient):
    response = client.get("/categories/")
    assert response.status_code == 200
    data = response.json()
    assert isinstance(data, list)
    assert len(data) > 0


def test_scheduler_status(client: TestClient):
    response = client.get("/scheduler/status")
    assert response.status_code == 200
    data = response.json()
    assert "running" in data


def test_analytics_requires_snapshot_then_syncs_and_reads(
    client: TestClient, tmp_path, monkeypatch
):
    operational = tmp_path / "operational.db"
    warehouse = tmp_path / "analytics.duckdb"
    sqlite3.connect(operational).close()
    monkeypatch.setattr(settings, "sqlite_path", operational)
    monkeypatch.setattr(settings, "analytics_warehouse_path", warehouse)

    missing = client.get("/analytics/daily-listing-volume")
    assert missing.status_code == 409
    assert missing.json()["detail"] == {
        "code": "analytics_snapshot_required",
        "message": "Analytics data is not available yet. Run 'maie analytics sync' and try again.",
    }
    assert missing.json()["request_id"]

    synced = client.post("/analytics/sync")
    assert synced.status_code == 200
    assert synced.json()["tables"] == {}
    assert warehouse.exists()
    assert client.get("/analytics/daily-listing-volume").json() == []


def test_analytics_sync_endpoint_requires_api_key(client: TestClient):
    client.headers.pop("X-API-Key")
    response = client.post("/analytics/sync")
    assert response.status_code == 401


@pytest.mark.parametrize(
    ("status", "expected_code"),
    [("success", 200), ("skipped", 200), ("failed", 500)],
)
def test_scheduler_run_awaits_service_and_maps_result(
    client: TestClient, status: str, expected_code: int
):
    class FakeScheduler:
        async def run_job(self, collector_name: str) -> dict[str, Any]:
            return {"collector": collector_name, "status": status}

    app.dependency_overrides[deps.get_scheduler_service] = FakeScheduler
    response = client.post("/scheduler/run/test")

    assert response.status_code == expected_code
    if expected_code == 200:
        assert response.json()["status"] == status


@pytest.fixture
def isolated_rate_limiter(monkeypatch):
    deps._rate_limiter.clear()
    monkeypatch.setattr(settings, "rate_limit_requests_per_minute", 2)
    yield
    deps._rate_limiter.clear()


def test_rate_limiter_allows_requests_below_limit(
    client: TestClient, isolated_rate_limiter
):
    assert client.get("/listings/").status_code == 200
    assert client.get("/listings/").status_code == 200


def test_rate_limiter_rejects_first_request_over_limit(
    client: TestClient, isolated_rate_limiter
):
    client.get("/listings/")
    client.get("/listings/")

    response = client.get("/listings/")

    assert response.status_code == 429
    assert response.json()["detail"] == {
        "code": "rate_limited",
        "message": "Rate limit exceeded. Try again later.",
    }


def test_rate_limiter_allows_request_after_window_expiry(
    client: TestClient, isolated_rate_limiter, monkeypatch
):
    current_time = [100.0]
    monkeypatch.setattr(deps.time, "monotonic", lambda: current_time[0])
    settings.rate_limit_requests_per_minute = 1

    assert client.get("/listings/").status_code == 200
    assert client.get("/listings/").status_code == 429

    current_time[0] += 60.0
    assert client.get("/listings/").status_code == 200


def test_rate_limiter_tracks_separate_clients(isolated_rate_limiter):
    def request_for(host: str) -> Request:
        return Request(
            {
                "type": "http",
                "method": "GET",
                "path": "/listings/",
                "headers": [],
                "client": (host, 12345),
            }
        )

    settings.rate_limit_requests_per_minute = 1
    asyncio.run(deps.rate_limiter(request_for("192.0.2.1")))
    asyncio.run(deps.rate_limiter(request_for("192.0.2.2")))


@pytest.mark.parametrize("disabled_limit", [None, 0])
def test_rate_limiter_can_be_disabled(disabled_limit, isolated_rate_limiter):
    settings.rate_limit_requests_per_minute = disabled_limit
    request = Request(
        {
            "type": "http",
            "method": "GET",
            "path": "/listings/",
            "headers": [],
            "client": ("192.0.2.3", 12345),
        }
    )

    asyncio.run(deps.rate_limiter(request))
    asyncio.run(deps.rate_limiter(request))


def test_events_recent_endpoint(client: TestClient):
    response = client.get("/events/recent")
    assert response.status_code == 200
    assert isinstance(response.json(), list)


def test_events_stream_endpoint_registered(client: TestClient):
    openapi = client.get("/openapi.json").json()
    assert "/events/stream" in openapi["paths"]
    assert "/events/recent" in openapi["paths"]


def test_scheduler_metrics_endpoint(client: TestClient):
    response = client.get("/scheduler/metrics")
    assert response.status_code == 200
    data = response.json()
    assert "items" in data
    assert "pagination" in data
    assert data["pagination"]["total"] >= 0


def test_scheduler_metrics_pagination(client: TestClient):
    response = client.get("/scheduler/metrics?limit=5&offset=0")
    assert response.status_code == 200
    data = response.json()
    assert data["pagination"]["limit"] == 5


def test_config_update_in_development(client: TestClient, monkeypatch):
    monkeypatch.setattr(settings, "search_interval", settings.search_interval)
    monkeypatch.setattr(settings, "minimum_flipscore", settings.minimum_flipscore)
    response = client.put(
        "/config/",
        json={"search_interval": 30, "minimum_flipscore": 70},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["search_interval"] == 30
    assert data["minimum_flipscore"] == 70


def test_config_update_rejected_outside_development(client: TestClient, monkeypatch):
    monkeypatch.setattr(settings, "environment", "production")
    monkeypatch.setattr(settings, "api_key", "prod-key")
    monkeypatch.setattr(settings, "secret_key", "prod-secret")
    response = client.put(
        "/config/",
        json={"search_interval": 5},
        headers={"X-API-Key": "prod-key"},
    )
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "config_update_forbidden"


def test_config_update_collector_configs(client: TestClient, monkeypatch):
    original_configs = dict(settings.collector_configs)
    response = client.put(
        "/config/",
        json={
            "collector_configs": {
                "craigslist": {"obey_robots": False, "queries": ["laptops"]}
            }
        },
    )
    assert response.status_code == 200
    data = response.json()
    cl = data["collector_configs"]["craigslist"]
    assert cl["obey_robots"] is False
    assert cl["queries"] == ["laptops"]
    settings.collector_configs = original_configs


def test_search_delete_endpoint(client: TestClient):
    created = client.post(
        "/searches/",
        json={"query": "laptops", "source": "craigslist"},
    )
    assert created.status_code == 201
    search_id = created.json()["id"]

    deleted = client.delete(f"/searches/{search_id}")
    assert deleted.status_code == 204

    missing = client.get(f"/searches/{search_id}")
    assert missing.status_code == 404


def test_search_delete_returns_404_for_missing(client: TestClient):
    missing_id = "00000000-0000-0000-0000-000000000000"
    response = client.delete(f"/searches/{missing_id}")
    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "not_found"
