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
BATCH_HEADERS = {"X-GPCS-Selection-Batches": "1"}


@pytest.fixture
def selection_client(tmp_path, monkeypatch):
    if "settings" not in sys.modules and importlib.util.find_spec("settings") is None:
        # Imported routes and middleware retain this settings module for the test process.
        sys.modules["settings"] = ModuleType("settings")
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


def read_batch(client, plan, entity, ids, headers=None):
    return client.post(PREPARE, json={
        **plan["scope"], "batch": {"entity": entity, "ids": ids, "dataVersion": plan["dataVersion"]},
    }, headers={**BATCH_HEADERS, **(headers or {})})


def test_opt_in_returns_plan_then_exact_version_batches(selection_client, monkeypatch):
    from service.part_selection_export import settings

    client, _, tmp_path = selection_client
    normal = prepare(client, [3], "context-expanded")
    assert normal.status_code == 200 and "kind" not in normal.json()
    assert prepare(client, [3], "context-expanded", headers=BATCH_HEADERS).json()["expected"] == normal.json()["expected"]
    # Core can prepare the whole selection; its exact encoded response cannot fit.
    monkeypatch.setattr(settings, "PART_SELECTION_RESPONSE_BYTES", len(normal.content) - 1, raising=False)
    assert prepare(client, [3], "context-expanded").status_code == 413
    planned = prepare(client, [3], "context-expanded", headers=BATCH_HEADERS)
    assert planned.status_code == 200, planned.text
    plan = planned.json()
    assert plan["kind"] == "batch-plan"
    assert plan["dataVersion"] == normal.json()["dataVersion"]
    assert plan["expected"] == normal.json()["expected"]
    assert plan["experimentEvidence"][1]["records"] == [[0, "11", 2, None, [[3, "context", 2]]]]
    assert plan["directExpected"] == {"experiments": [1], "contexts": [2], "methods": [99]}
    assert int(planned.headers["X-GPCS-Selection-Bytes"]) == len(planned.content)
    rows = []
    for entity, ids in (("parts", [3]), ("experiments", [1]), ("experiments", [2]),
                        ("contexts", [2]), ("methods", [99])):
        response = read_batch(client, plan, entity, ids)
        assert response.status_code == 200, response.text
        assert response.headers["Cache-Control"] == "no-store"
        assert int(response.headers["X-GPCS-Selection-Bytes"]) == len(response.content)
        body = response.json()
        assert body["kind"] == "batch" and body["batch"] == {"entity": entity, "ids": ids}
        assert body["dataVersion"] == plan["dataVersion"] and body["scope"] == plan["scope"]
        if entity == "methods":
            assert body["methods"] == []
            assert [(issue["ID"], issue["code"]) for issue in body["issues"]] == [(99, "missing")]
        else:
            assert [item["ID"] for item in body[entity]] == ids
        rows.extend(body["recordScope"])
    assert rows == normal.json()["recordScope"]

    config = BaseServiceConfig(staticResourcePath=str(tmp_path / "default"))
    repository = BaseExperimentRepository(ExperimentDB(config.staticResource))
    repository.deposit(repository.retrieveByID(1))
    stale = read_batch(client, plan, "parts", [3])
    assert stale.status_code == 409 and stale.json()["detail"]["code"] == "selection_source_changed"


def test_batches_reauthorize_and_cannot_cross_datasets(selection_client, monkeypatch):
    from service.part_selection_export import settings

    client, allowed, tmp_path = selection_client
    alpha = {"Authorization": "Context alpha"}
    beta = {"Authorization": "Context beta"}
    scope = prepare(client, [3], headers=alpha).json()
    assert read_batch(client, scope, "parts", [3], alpha).json()["parts"][0]["name"] == "alpha part 3"
    cross = read_batch(client, scope, "parts", [3], beta)
    assert cross.status_code == 409 and set(cross.json()) == {"detail"}
    no_capability = client.post(PREPARE, headers=alpha, json={
        **scope["scope"], "batch": {"entity": "parts", "ids": [3], "dataVersion": scope["dataVersion"]},
    })
    assert no_capability.status_code == 422
    assert read_batch(client, scope, "experiments", [2], alpha).status_code == 422
    assert read_batch(client, scope, "parts", [3], {**alpha, "Authorization": "invalid"}).status_code == 403
    assert read_batch(client, {**scope, "scope": {**scope["scope"], "rootPartIDs": [3, 11111]}},
                      "parts", [3], alpha).status_code == 404
    monkeypatch.setattr(settings, "PART_SELECTION_READ_LIMITS", {"maxLinks": 1}, raising=False)
    assert read_batch(client, scope, "parts", [3], alpha).json()["detail"]["reason"] == "relationship_rows"
    monkeypatch.setattr(settings, "PART_SELECTION_READ_LIMITS", {})
    (tmp_path / "alpha" / "strength-display.json").write_text('{"version":1,"rules":[]}', encoding="utf-8")
    assert read_batch(client, scope, "parts", [3], alpha).status_code == 409
    scope = prepare(client, [3], headers=alpha).json()
    allowed.remove("alpha")
    assert read_batch(client, scope, "parts", [3], alpha).status_code == 403
    state = iter((True, False))
    monkeypatch.setattr(settings, "PART_SELECTION_READ_AUTHORIZER", lambda _request, _context: next(state))
    revoked = read_batch(client, scope, "parts", [3], alpha)
    assert revoked.status_code == 403 and set(revoked.json()) == {"detail"}


def test_batch_context_projection_failure_preserves_coverage_semantics(selection_client, monkeypatch):
    from service import part_selection_export

    def invalid_context(_context):
        raise ValueError("Context cannot be projected")

    monkeypatch.setattr(part_selection_export, "contextDetail", invalid_context)
    client, _, _ = selection_client
    for root, coverage in ((3, "INCOMPLETE"), (4, "COMPLETE")):
        single = prepare(client, [root]).json()
        assert single["expected"]["contexts"] == [2] and single["contexts"] == []
        assert single["relationshipCoverage"]["status"] == coverage
        batch = read_batch(client, single, "contexts", [2]).json()
        assert batch["issues"] == [issue for issue in single["issues"] if issue["entityType"] == "context"]
        assert batch["coverageIssues"] == single["relationshipCoverage"]["issues"]


def test_batch_contract_reports_limits_and_openapi_shapes(selection_client, monkeypatch):
    from service.part_selection_export import settings

    client, _, _ = selection_client
    operation = client.get("/openapi.json").json()["paths"][PREPARE]["post"]
    assert any(item["name"] == "X-GPCS-Selection-Batches" for item in operation["parameters"])
    request = operation["requestBody"]["content"]["application/json"]["schema"]
    assert "batch" in request["anyOf"][1]["properties"]
    success = operation["responses"]["200"]["content"]["application/json"]["schema"]["anyOf"]
    assert {item["$ref"].split("/")[-1] for item in success} == {
        "SelectionResponse", "SelectionBatchPlanResponse", "SelectionBatchResponse",
    }
    scope = prepare(client, [3]).json()
    monkeypatch.setattr(settings, "PART_SELECTION_RESPONSE_BYTES", 100, raising=False)
    for outcome in (prepare(client, [3], headers=BATCH_HEADERS), read_batch(client, scope, "parts", [3])):
        assert outcome.status_code == 413
        assert outcome.json() == {"detail": {"code": "selection_response_too_large"}}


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
    assert prepare(client, [3], headers={"Authorization": "invalid"}).status_code == 403
    assert client.get(VERSION, headers={"Authorization": "Context unauthorized"}).status_code == 403
    assert not (root / "unauthorized").exists()
    unknown = {"Authorization": "Context unknown"}
    assert client.get(VERSION, headers=unknown).status_code == 503
    assert (root / "unknown").is_dir()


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
