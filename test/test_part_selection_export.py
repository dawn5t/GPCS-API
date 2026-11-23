import importlib
import sys
from types import ModuleType

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from relationship_fixture import make_dataset
from infrastructure.config.Service import BaseServiceConfig
from infrastructure.database.StaticResource import ExperimentDB, MethodDB
from infrastructure.versioning.Datetime import Date
from model.experiment.ExperimentRepository import BaseExperimentRepository
from model.method.Method import BaseMethod
from model.method.MethodRepository import BaseMethodRepository
from model.method.Operation import BaseOperation


PREPARE = "/export/part-selection/prepare"
VERSION = "/export/part-selection/version"


@pytest.fixture
def selection_client(tmp_path, monkeypatch):
    if "settings" not in sys.modules and importlib.util.find_spec("settings") is None:
        monkeypatch.setitem(sys.modules, "settings", ModuleType("settings"))
    from context.middleware import BaseContextMiddleware
    from context.manager import settings
    from service import context, experiment, method, part, part_selection_export

    for prefix in ("default", "alpha", "beta"):
        (tmp_path / prefix).mkdir()
        make_dataset(str(tmp_path / prefix), records=2, prefix=prefix)
    allowed = {"alpha", "beta", "unknown"}
    monkeypatch.setattr(settings, "LOCAL_RESOURCE_ROOT", str(tmp_path), raising=False)
    monkeypatch.setattr(settings, "LOCALE_DIR", str(tmp_path / "locale"), raising=False)
    monkeypatch.setattr(settings, "REFERENCE_DATABASE_BASEURL", {}, raising=False)
    monkeypatch.setattr(settings, "FILE_EXTERNAL_ENCODINGS", ["UTF-8"], raising=False)
    monkeypatch.setattr(settings, "DEBUG", False, raising=False)
    monkeypatch.setattr(settings, "CONTEXT_DEFAULT_ALLOW_COMMAND", False, raising=False)
    monkeypatch.setattr(settings, "PART_SELECTION_READ_AUTHORIZER", lambda request, context: context in allowed,
                        raising=False)
    app = FastAPI()
    app.add_middleware(BaseContextMiddleware)
    for module in (context, experiment, method, part, part_selection_export):
        app.include_router(module.router)
    with TestClient(app) as client:
        yield client, allowed, tmp_path


def prepare(client, roots, mode="direct", **kwargs):
    return client.post(PREPARE, json={"rootPartIDs": roots, "relationMode": mode}, **kwargs)


def test_prepare_reuses_detail_fields_and_expansion_is_per_root(selection_client):
    client, _, _ = selection_client
    response = prepare(client, [4, 3, 3], "context-expanded")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["scope"] == {"rootPartIDs": [3, 4], "relationMode": "context-expanded"}
    assert [item["ID"] for item in body["parts"]] == [3, 4]
    assert body["parts"][0] == client.get("/part/detail/3").json()
    experiment = client.get("/experiment/detail/1").json()
    assert body["experiments"][0] == experiment
    assert body["contexts"][0] == client.get("/context/detail/2").json()
    assert body["expected"]["methods"] == [99]
    assert any(issue["ID"] == 99 and issue["entityType"] == "method" for issue in body["issues"])
    assert body["relationshipCoverage"]["status"] == "COMPLETE"
    assert response.headers["cache-control"] == "no-store"
    assert client.get(VERSION).json() == body["dataVersion"]
    assert client.get("/openapi.json").json()["paths"][PREPARE]["post"]["requestBody"]["required"]


def test_cross_context_access_and_version_check_use_current_read_authority(selection_client):
    client, allowed, root = selection_client
    alpha = {"Authorization": "Context alpha"}
    beta = {"Authorization": "Context beta"}
    first = prepare(client, [3], headers=alpha).json()
    second = prepare(client, [3], headers=beta).json()
    assert first["parts"][0]["name"] == "alpha part 3"
    assert second["parts"][0]["name"] == "beta part 3"
    assert first["dataVersion"]["dataset"] != second["dataVersion"]["dataset"]
    assert alpha["Authorization"] not in str(first)
    allowed.remove("alpha")
    assert client.get(VERSION, headers=alpha).status_code == 403
    assert prepare(client, [3], headers=alpha).status_code == 403
    unknown = {"Authorization": "Context unknown"}
    assert client.get(VERSION, headers=unknown).status_code == 404
    assert not (root / "unknown").exists()
    assert prepare(client, [3], headers={"Authorization": "invalid"}).status_code == 403


def test_no_partial_preview_for_invalid_root_or_invalid_input(selection_client):
    client, _, root = selection_client
    assert prepare(client, [3, 11111]).status_code == 404
    assert prepare(client, [True]).status_code == 422
    assert prepare(client, [3], "everything").status_code == 422
    excessive = prepare(client, [3] * 2049)
    assert excessive.status_code == 413 and excessive.json()["detail"]["limit"] == 2048
    (root / "default" / "part" / "4" / "meta.txt").unlink()
    assert prepare(client, [3, 4]).status_code == 422


def test_raw_body_limits_and_dirty_index_are_explicit(selection_client):
    client, _, root = selection_client
    response = client.post(PREPARE, content=iter([b" " * 40000, b" " * 30000]))
    assert response.status_code == 413
    (root / "default" / ".relationships" / "state.json").unlink()
    assert client.get(VERSION).status_code == 503
    assert prepare(client, [3]).status_code == 503


def test_valid_null_measure_and_unreadable_method_projection_are_local(selection_client):
    client, _, root = selection_client
    config = BaseServiceConfig(staticResourcePath=str(root / "default"))
    methods = BaseMethodRepository(MethodDB(config.staticResource))
    methods.deposit(BaseMethod(99, "Example", BaseOperation([]), date=Date.fromString("2026-10-14"),
                               author=["historic malformed author"]))
    experiments = BaseExperimentRepository(ExperimentDB(config.staticResource))
    original = experiments.retrieveByID(1)
    original.records[0].result.value.value = None
    experiments.deposit(original)
    response = prepare(client, [3])
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["experiments"][0]["records"][0]["value"] is None
    assert body["expected"]["methods"] == [99]
    assert body["methods"] == []
    assert any(issue["entityType"] == "method" and issue["ID"] == 99 and issue["code"] == "invalid_detail"
               for issue in body["issues"])


def test_permission_callback_must_return_boolean_true(selection_client, monkeypatch):
    from context.manager import settings
    client, _, _ = selection_client
    monkeypatch.setattr(settings, "PART_SELECTION_READ_AUTHORIZER", lambda _request, _scope: "truthy")
    assert client.get(VERSION, headers={"Authorization": "Context alpha"}).status_code == 403


def test_response_budget_rejects_without_a_partial_json(selection_client, monkeypatch):
    from context.manager import settings
    client, _, _ = selection_client
    monkeypatch.setattr(settings, "PART_SELECTION_RESPONSE_BYTES", 163, raising=False)
    response = prepare(client, [3])
    assert response.status_code == 413
    assert response.json()["detail"]["code"] == "selection_response_too_large"
