import importlib
import sys
from types import ModuleType

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from relationship_fixture import make_dataset


CANDIDATES = "/part/3/sample-statistics/experiments"
SAMPLES = "/part/3/experiments/1/sample-statistics"
VERSION = "/part/3/sample-statistics/version"
DEFAULT = "/part/3/sample-statistics/default"


@pytest.fixture
def sample_client(tmp_path, monkeypatch):
    if "settings" not in sys.modules and importlib.util.find_spec("settings") is None:
        sys.modules["settings"] = ModuleType("settings")
    from context.manager import settings
    from context.middleware import BaseContextMiddleware
    from service import part_sample_statistics, relationship

    for prefix in ("default", "alpha", "beta"):
        (tmp_path / prefix).mkdir()
        make_dataset(str(tmp_path / prefix), records=2, prefix=prefix)
    allowed = {"alpha", "beta", "unknown"}
    monkeypatch.setattr(settings, "LOCAL_RESOURCE_ROOT", str(tmp_path), raising=False)
    monkeypatch.setattr(settings, "LOCALE_DIR", str(tmp_path / "locale"), raising=False)
    monkeypatch.setattr(settings, "REFERENCE_DATABASE_BASEURL", {}, raising=False)
    monkeypatch.setattr(settings, "FILE_EXTERNAL_ENCODINGS", ["UTF-8"], raising=False)
    monkeypatch.setattr(settings, "DEBUG", False, raising=False)
    monkeypatch.setattr(settings, "PART_SAMPLE_STATISTICS_PUBLIC_DEFAULT", True, raising=False)
    monkeypatch.setattr(settings, "PART_SAMPLE_STATISTICS_READ_AUTHORIZER",
                        lambda request, context: context in allowed, raising=False)
    app = FastAPI()
    app.add_middleware(BaseContextMiddleware)
    app.include_router(relationship.router)
    app.include_router(part_sample_statistics.router)
    with TestClient(app) as client:
        yield client, allowed, tmp_path


def test_candidate_page_reuses_direct_relationship_scope(sample_client):
    client, _, _ = sample_client
    response = client.get(CANDIDATES, params={"pageSize": 1})
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    page = response.json()
    version = page.pop("dataVersion")
    assert page == client.get("/part/3/experiments", params={"relation": "direct", "pageSize": 1}).json()
    assert page["total"] == 1
    assert page["items"][0]["experimentId"] == 1
    assert version["indexVersion"] == page["generation"]
    assert client.get(CANDIDATES, params={"pageSize": 51}).status_code == 422


def test_candidate_scope_is_authorized_before_storage_lookup(sample_client):
    client, allowed, root = sample_client
    alpha = {"Authorization": "Context alpha"}
    beta = {"Authorization": "Context beta"}
    first = client.get(CANDIDATES, headers=alpha).json()
    second = client.get(CANDIDATES, headers=beta).json()
    assert first["items"][0]["name"] == "alpha direct experiment"
    assert second["items"][0]["name"] == "beta direct experiment"
    assert first["dataVersion"]["dataset"] != second["dataVersion"]["dataset"]
    allowed.remove("alpha")
    assert client.get(CANDIDATES, headers=alpha).status_code == 403
    assert client.get(CANDIDATES, headers={"Authorization": "Context unknown"}).status_code == 404
    assert client.get(CANDIDATES, headers={"Authorization": "Context unauthorized"}).status_code == 403
    assert client.get(CANDIDATES, headers={"Authorization": "invalid"}).status_code == 403
    assert not (root / "unknown").exists()
    assert not (root / "unauthorized").exists()


def test_selected_experiment_and_version_share_scope_and_generation(sample_client):
    client, _, _ = sample_client
    page = client.get(CANDIDATES).json()
    params = {"generation": page["generation"]}
    response = client.get(SAMPLES, params=params)
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    body = response.json()
    assert body["partID"] == 3
    assert body["experimentID"] == 1
    assert body["dataVersion"] == page["dataVersion"]
    assert client.get(VERSION, params={"experimentID": 1}).json() == body["dataVersion"]
    assert body["groups"][0]["status"] == "records_only"
    assert [str(record["id"]) for record in body["groups"][0]["records"]] == ["10", "11"]
    assert body["groups"][0]["n"] is None
    assert body["groups"][0]["mean"] is None
    assert client.get(SAMPLES, params={"generation": "old-generation"}).status_code == 409
    assert client.get("/part/3/experiments/2/sample-statistics", params=params).status_code == 404
    assert client.get(VERSION, params={"experimentID": 2}).status_code == 404


def test_all_sample_routes_recheck_whole_dataset_read_permission(sample_client, monkeypatch):
    from context.manager import settings

    client, allowed, root = sample_client
    alpha = {"Authorization": "Context alpha"}
    page = client.get(CANDIDATES, headers=alpha).json()
    params = {"generation": page["generation"]}
    assert client.get(SAMPLES, headers=alpha, params=params).is_success
    assert client.get(VERSION, headers=alpha, params={"experimentID": 1}).is_success
    allowed.remove("alpha")
    urls = (DEFAULT, CANDIDATES, SAMPLES + "?generation=" + page["generation"], VERSION + "?experimentID=1")
    for url in urls:
        assert client.get(url, headers=alpha).status_code == 403
    monkeypatch.setattr(settings, "PART_SAMPLE_STATISTICS_PUBLIC_DEFAULT", False, raising=False)
    for url in urls:
        assert client.get(url).status_code == 403
    monkeypatch.setattr(settings, "PART_SAMPLE_STATISTICS_READ_AUTHORIZER",
                        lambda _request, _context: {"part": [3]})
    for url in urls:
        assert client.get(url, headers=alpha).status_code == 403
    assert not (root / "locale").exists()


def test_default_for_raw_records_is_a_scoped_empty_summary(sample_client):
    client, _, _ = sample_client
    versions = []
    for context in ("alpha", "beta"):
        headers = {"Authorization": "Context " + context}
        response = client.get(DEFAULT, headers=headers)
        assert response.status_code == 200, response.text
        assert response.headers["cache-control"] == "no-store"
        version = client.get(CANDIDATES, headers=headers).json()["dataVersion"]
        assert response.json() == {"partID": 3, "status": "empty", "hasExperiments": True, "summary": None, "dataVersion": version}
        versions.append(version["dataset"])
    assert versions[0] != versions[1]
    unrelated = client.get("/part/999004/sample-statistics/default")
    assert unrelated.status_code == 200, unrelated.text
    assert unrelated.json()["hasExperiments"] is False
    assert unrelated.json()["summary"] is None


def test_candidate_budget_checks_source_rows_and_response(sample_client, monkeypatch):
    from context.manager import settings

    client, _, _ = sample_client
    monkeypatch.setattr(settings, "PART_SAMPLE_STATISTICS_READ_LIMITS", {"maxSourceRecords": 1}, raising=False)
    exceeded = client.get(CANDIDATES)
    assert exceeded.status_code == 413
    assert exceeded.json()["detail"]["reason"] == "source_records"
    monkeypatch.setattr(settings, "PART_SAMPLE_STATISTICS_READ_LIMITS", {"maxProjectionBytes": 1})
    exceeded = client.get(CANDIDATES)
    assert exceeded.status_code == 413
    assert exceeded.json()["detail"]["reason"] == "measurement_projection"
    monkeypatch.setattr(settings, "PART_SAMPLE_STATISTICS_READ_LIMITS", {})
    monkeypatch.setattr(settings, "PART_SAMPLE_STATISTICS_RESPONSE_BYTES", 32, raising=False)
    assert client.get(CANDIDATES).status_code == 413
