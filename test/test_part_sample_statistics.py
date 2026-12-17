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
    assert client.get(CANDIDATES, headers={"Authorization": "Context unauthorized"}).status_code == 403
    assert client.get(CANDIDATES, headers={"Authorization": "invalid"}).status_code == 403
    assert not (root / "unauthorized").exists()
    # An authorized brand-new context delegates to staticResourcePath() to initialize its directory.
    assert client.get(CANDIDATES, headers={"Authorization": "Context unknown"}).status_code == 503
    assert (root / "unknown").is_dir()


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


def test_all_four_routes_share_engine_rule_version_and_ignore_deprecated_rules_dict(sample_client, monkeypatch):
    from context.manager import settings

    client, _, _ = sample_client
    for configured in (None, {}, {"stale-dataset": {"version": "v1", "methodFingerprint": "0" * 64}}):
        monkeypatch.setattr(settings, "PART_SAMPLE_STATISTICS_RULES", configured, raising=False)
        page = client.get(CANDIDATES)
        assert page.status_code == 200, page.text
        version = page.json()["dataVersion"]
        assert version["ruleVersion"] == "gpcs-sample-v2"
        default = client.get(DEFAULT)
        assert default.status_code == 200 and default.json()["dataVersion"] == version
        detail = client.get(SAMPLES, params={"generation": version["indexVersion"]})
        assert detail.status_code == 200 and detail.json()["dataVersion"] == version
        assert detail.json()["groups"][0]["ruleProfile"] is None
        ver = client.get(VERSION, params={"experimentID": 1})
        assert ver.status_code == 200 and ver.json() == version

    monkeypatch.setattr(settings, "PART_SAMPLE_STATISTICS_RULES", "invalid", raising=False)
    invalid = client.get(DEFAULT)
    assert invalid.status_code == 503
    assert invalid.json()["detail"]["code"] == "sample_statistics_rule_configuration_invalid"


def test_generic_contract_default_conditions_rule_profile_openapi_and_revision_gate(sample_client):
    import json
    import sqlite3
    from application.maintenance.RebuildRelationships import rebuildRelationships
    from infrastructure.config.Service import BaseServiceConfig
    from infrastructure.database.StaticResource import ExperimentDB
    from infrastructure.versioning.Datetime import Date
    from model.environment.Environment import BaseEnvironment
    from model.experiment.Experiment import BaseExperiment
    from model.experiment.ExperimentRepository import BaseExperimentRepository
    from model.experiment.Gene import BaseGene
    from model.experiment.Measurement import BaseMeasurement
    from model.quantity.Measure import BaseMeasure

    client, _, root = sample_client
    dataset = root / "default"
    config = BaseServiceConfig(staticResourcePath=str(dataset), temporaryResourcePath=str(dataset))
    experiments = BaseExperimentRepository(ExperimentDB(config.staticResource))

    exp = BaseExperiment(
        10,
        date=Date.fromString("2026-12-01"),
        name="E. coli generic RRU",
        methodID=None,
        globalEnvironment=BaseEnvironment({BaseMeasure("ReplicateBasis", "biological", "")}),
    )
    for rep, value in ((1, 0.25), (2, 0.75)):
        exp.addRecord(BaseMeasurement(
            f"r{rep}", BaseMeasure("RRU", value, "RRU"), f"s{rep}",
            gene=BaseGene(contextID=2, partIDs={3}),
            environment=BaseEnvironment({
                BaseMeasure("BiologicalReplicate", rep, ""),
                BaseMeasure("SampleQC", "pass", ""),
                BaseMeasure("Medium", "M9(gly)", ""),
                BaseMeasure("Addition:IPTG", 1, "mmol/L"),
                BaseMeasure("Temperature", 37, "°C"),
            }),
        ))
    experiments.deposit(exp)

    default = client.get(DEFAULT)
    assert default.status_code == 200, default.text
    body = default.json()
    assert body["status"] == "ready"
    assert body["dataVersion"]["ruleVersion"] == "gpcs-sample-v2"
    summary = body["summary"]
    assert summary["experimentID"] == 10 and summary["methodID"] is None
    group = summary["group"]
    assert group["mean"] == 0.5 and group["n"] == 2
    assert any(c["name"] == "Addition:IPTG" and c["value"] == 1 and c["unit"] == "mmol/L" for c in group["conditions"])
    assert any(c["name"] == "Temperature" and c["value"] == 37 and c["unit"] == "°C" for c in group["conditions"])

    detail = client.get("/part/3/experiments/10/sample-statistics", params={"generation": body["dataVersion"]["indexVersion"]})
    assert detail.status_code == 200, detail.text
    detailBody = detail.json()
    assert detailBody["groups"][0]["ruleProfile"] == "gpcs-sample-v1"
    assert detailBody["groups"][0]["conditions"] == group["conditions"]

    # OpenAPI exposes additive optional fields with defaults
    schemas = client.get("/openapi.json").json()["components"]["schemas"]
    assert "conditions" in schemas["DefaultStrengthGroup"]["properties"]
    assert "conditions" not in schemas["DefaultStrengthGroup"].get("required", [])
    assert "ruleProfile" in schemas["SampleGroup"]["properties"]
    assert "ruleProfile" not in schemas["SampleGroup"].get("required", [])

    # Un-rebuilt revision 1 index fails closed with 503 until explicit rebuild
    dbFile = dataset / ".relationships" / "strength-defaults.sqlite3"
    with sqlite3.connect(dbFile) as conn:
        conn.execute("UPDATE publication SET revision=1")
    stale = client.get(DEFAULT)
    assert stale.status_code == 503
    assert stale.json()["detail"]["code"] == "sample_statistics_index_unavailable"
    assert rebuildRelationships(config)["status"] == "ready"
    assert client.get(DEFAULT).status_code == 200

    # Corrupt conditions payload maps cleanly to 503 instead of 500
    with sqlite3.connect(dbFile) as conn:
        raw, = conn.execute("SELECT payload FROM candidates WHERE partID=3 AND experimentID=10").fetchone()
        broken = json.loads(raw)
        broken["conditions"] = "bad"
        conn.execute("UPDATE candidates SET payload=? WHERE partID=3 AND experimentID=10", (json.dumps(broken),))
    corrupt = client.get(DEFAULT)
    assert corrupt.status_code == 503
    assert corrupt.json()["detail"]["code"] == "sample_statistics_index_unavailable"


CONTRACT_SPEC = "/experiment/specs/sample-statistics"


def _tuples_to_lists(value):
    if isinstance(value, tuple):
        return [_tuples_to_lists(item) for item in value]
    if isinstance(value, list):
        return [_tuples_to_lists(item) for item in value]
    if isinstance(value, dict):
        return {key: _tuples_to_lists(item) for key, item in value.items()}
    return value


def test_contract_spec_route_returns_live_spec_without_dataset_access(tmp_path, monkeypatch):
    from dataclasses import asdict
    from application.query.SampleStatisticsSpec import sampleStatisticsContractSpec
    if "settings" not in sys.modules and importlib.util.find_spec("settings") is None:
        sys.modules["settings"] = ModuleType("settings")
    from context.manager import settings
    from context.middleware import BaseContextMiddleware
    from service import part_sample_statistics

    missing_root = tmp_path / "missing-root"
    monkeypatch.setattr(settings, "LOCAL_RESOURCE_ROOT", str(missing_root), raising=False)
    monkeypatch.setattr(settings, "LOCALE_DIR", str(tmp_path / "locale"), raising=False)
    monkeypatch.setattr(settings, "REFERENCE_DATABASE_BASEURL", {}, raising=False)
    monkeypatch.setattr(settings, "FILE_EXTERNAL_ENCODINGS", ["UTF-8"], raising=False)
    monkeypatch.setattr(settings, "DEBUG", False, raising=False)
    monkeypatch.setattr(settings, "PART_SAMPLE_STATISTICS_PUBLIC_DEFAULT", False, raising=False)
    monkeypatch.setattr(settings, "PART_SAMPLE_STATISTICS_READ_AUTHORIZER", None, raising=False)
    monkeypatch.setattr(settings, "PART_SAMPLE_STATISTICS_RULES", "invalid-rules-type", raising=False)

    app = FastAPI()
    app.add_middleware(BaseContextMiddleware)
    app.include_router(part_sample_statistics.router)
    with TestClient(app) as client:
        anonymous = client.get(CONTRACT_SPEC)
        unknown_ctx = client.get(CONTRACT_SPEC, headers={"Authorization": "Context nonexistent"})
        malformed_auth = client.get(CONTRACT_SPEC, headers={"Authorization": "invalid"})

    for response in (anonymous, unknown_ctx, malformed_auth):
        assert response.status_code == 200, response.text
        assert response.headers["cache-control"] == "no-store"
    payload = anonymous.json()
    assert payload == unknown_ctx.json() == malformed_auth.json()
    assert not missing_root.exists()

    expected = _tuples_to_lists(asdict(sampleStatisticsContractSpec()))
    assert payload == expected
    fields_by_name = {field["name"]: field for field in payload["fields"]}
    assert fields_by_name["NormalizationStatus"]["valueType"] == "text"
    assert fields_by_name["NormalizationStatus"]["allowedValues"] == []
    assert fields_by_name["NormalizationStatus"]["admittedValues"] == ["COMPUTED"]
    assert payload["controlProofBundle"]["allOrNothing"] is True
    assert payload["strengthMetrics"]["customOverridesDefaults"] is True
    assert payload["strengthMetrics"]["singleMetricRoleAllowedOnMultiTarget"] is False
    assert payload["guardrails"]["maxSafeInteger"] == 9007199254740991


def test_symlinked_default_and_nested_prefix_work_for_sample_statistics(tmp_path, monkeypatch):
    if "settings" not in sys.modules and importlib.util.find_spec("settings") is None:
        sys.modules["settings"] = ModuleType("settings")
    import os
    import subprocess
    from context.manager import settings
    from context.middleware import BaseContextMiddleware
    from service import part_sample_statistics

    real_default = tmp_path / "real-storage" / "default"
    real_default.mkdir(parents=True)
    make_dataset(str(real_default), records=2, prefix="linked-default")

    root = tmp_path / "resource-root"
    root.mkdir()
    nested = root / "tenants" / "team-a"
    nested.mkdir(parents=True)
    make_dataset(str(nested), records=2, prefix="team-a")

    linked_default = root / "default"
    try:
        os.symlink(str(real_default), str(linked_default), target_is_directory=True)
    except OSError:
        if os.name != "nt":
            raise
        subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(linked_default), str(real_default)],
            check=True,
            capture_output=True,
        )
    assert linked_default.resolve() == real_default.resolve()

    monkeypatch.setattr(settings, "LOCAL_RESOURCE_ROOT", str(root), raising=False)
    monkeypatch.setattr(settings, "LOCALE_DIR", str(tmp_path / "locale"), raising=False)
    monkeypatch.setattr(settings, "REFERENCE_DATABASE_BASEURL", {}, raising=False)
    monkeypatch.setattr(settings, "FILE_EXTERNAL_ENCODINGS", ["UTF-8"], raising=False)
    monkeypatch.setattr(settings, "DEBUG", False, raising=False)
    monkeypatch.setattr(settings, "PART_SAMPLE_STATISTICS_PUBLIC_DEFAULT", True, raising=False)
    monkeypatch.setattr(
        settings,
        "PART_SAMPLE_STATISTICS_READ_AUTHORIZER",
        lambda request, context: context == "tenants/team-a",
        raising=False,
    )

    app = FastAPI()
    app.add_middleware(BaseContextMiddleware)
    app.include_router(part_sample_statistics.router)
    with TestClient(app) as client:
        default_res = client.get(DEFAULT)
        assert default_res.status_code == 200, default_res.text
        assert default_res.json()["status"] == "empty"
        cand_res = client.get(CANDIDATES)
        assert cand_res.status_code == 200, cand_res.text
        assert cand_res.json()["items"][0]["name"] == "linked-default direct experiment"

        nested_res = client.get(CANDIDATES, headers={"Authorization": "Context tenants/team-a"})
        assert nested_res.status_code == 200, nested_res.text
        assert nested_res.json()["items"][0]["name"] == "team-a direct experiment"


def test_contract_spec_route_mounts_on_main_app_without_openapi_collisions(tmp_path, monkeypatch):
    if "settings" not in sys.modules and importlib.util.find_spec("settings") is None:
        sys.modules["settings"] = ModuleType("settings")
    from context.manager import settings
    monkeypatch.setattr(settings, "LOCAL_RESOURCE_ROOT", str(tmp_path / "missing"), raising=False)
    monkeypatch.setattr(settings, "LOCALE_DIR", str(tmp_path / "locale"), raising=False)
    monkeypatch.setattr(settings, "REFERENCE_DATABASE_BASEURL", {}, raising=False)
    monkeypatch.setattr(settings, "FILE_EXTERNAL_ENCODINGS", ["UTF-8"], raising=False)
    monkeypatch.setattr(settings, "DEBUG", False, raising=False)

    import main as api_main
    openapi = api_main.app.openapi()
    paths = openapi["paths"]
    assert CONTRACT_SPEC in paths
    assert "/experiment/specs/file" in paths
    assert "/experiment/specs/metadata/{fileType}" in paths
    assert "/experiment/templates/{fileType}" in paths
    tags = paths[CONTRACT_SPEC]["get"]["tags"]
    assert len(tags) == len(set(tags))
    assert set(tags) == {"experiment", "part sample statistics"}

    with TestClient(api_main.app) as client:
        response = client.get(CONTRACT_SPEC)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.json()["ruleVersion"] == "gpcs-sample-v2"


def test_contract_spec_csv_examples_register_and_read_ready_via_http(tmp_path, monkeypatch):
    import json
    from infrastructure.database.StaticResource import TemplateDB
    from infrastructure.localization.Lookup import LookupTranslation
    from infrastructure.reference.ReferenceCollection import ReferenceList
    from model.context.Translation import TranslationalContext
    from model.context.Unit import BaseUnit, TranslationUnit
    from model.part.Functionality import BaseFunctionality
    from model.part.Part import BasePart
    from model.template.FileTemplate import FileTemplate, TemplateFile
    from model.template.TemplateRepository import FileTemplateRepository

    if "settings" not in sys.modules and importlib.util.find_spec("settings") is None:
        sys.modules["settings"] = ModuleType("settings")
    from context.manager import BaseContextManager, settings
    from context.middleware import BaseContextMiddleware
    from service import experiment, part_sample_statistics

    default_dir = tmp_path / "default"
    default_dir.mkdir()
    config, parts, contexts, _ = make_dataset(str(default_dir), records=2)
    for part_id in (706, 1529):
        parts.deposit(BasePart(part_id, BaseFunctionality(), name=f"Synthetic Part {part_id}"))
    unit = TranslationUnit("Container", RBS=BaseUnit("Component", references=ReferenceList([])))
    contexts.deposit(TranslationalContext(675, "E. coli", unit, "Synthetic Context 675"))
    csv_template = TemplateFile(
        "synthetic-csv", ".csv",
        staticPath=str(tmp_path / "nonexistent-template"),
        translation=LookupTranslation({}),
    )
    FileTemplateRepository(TemplateDB(config.staticResource)).deposit(
        FileTemplate(1, "CSV", "experiment", [csv_template], subtype="CSV")
    )

    monkeypatch.setattr(settings, "LOCAL_RESOURCE_ROOT", str(tmp_path), raising=False)
    monkeypatch.setattr(settings, "LOCALE_DIR", str(tmp_path / "locale"), raising=False)
    monkeypatch.setattr(settings, "REFERENCE_DATABASE_BASEURL", {}, raising=False)
    monkeypatch.setattr(settings, "FILE_EXTERNAL_ENCODINGS", ["UTF-8"], raising=False)
    monkeypatch.setattr(settings, "DEBUG", False, raising=False)
    monkeypatch.setattr(settings, "PART_SAMPLE_STATISTICS_PUBLIC_DEFAULT", True, raising=False)
    monkeypatch.setattr(settings, "PART_SAMPLE_STATISTICS_READ_AUTHORIZER", None, raising=False)
    monkeypatch.setattr(BaseContextManager, "allowCommand", lambda self: True)

    app = FastAPI()
    app.add_middleware(BaseContextMiddleware)
    app.include_router(experiment.router)
    app.include_router(part_sample_statistics.router)

    with TestClient(app) as client:
        spec_resp = client.get(CONTRACT_SPEC)
        assert spec_resp.status_code == 200
        spec = spec_resp.json()
        assert spec["ruleVersion"] == client.get("/part/706/sample-statistics/default").json()["dataVersion"]["ruleVersion"]
        meta_specs = client.get("/experiment/specs/metadata/CSV")
        assert meta_specs.status_code == 200
        meta_ids = {entry["ID"] for entry in meta_specs.json()}
        assert {1, 2, 3, 4, 8, 10, 14, 15, 16, 17, 19, 21, 22}.issubset(meta_ids)

        examples = {item["id"]: item for item in spec["csvExamples"]}

        def register_csv(example):
            payload = {
                "fileType": "CSV",
                "metadata": [
                    {"ID": 1, "value": example["title"]},
                    {"ID": 2, "value": "2026-12-15"},
                    {"ID": 3, "value": "External User"},
                    {"ID": 4, "value": 1},
                    {"ID": 8, "value": example["partIdByName"]},
                    {"ID": 10, "value": example["contextIdByName"]},
                    {"ID": 14, "value": example["recordIdColumn"]},
                    {"ID": 15, "value": example["sampleIdColumn"]},
                    {"ID": 16, "value": example["targetColumns"]},
                    {"ID": 17, "value": example["partIdColumns"]},
                    {"ID": 19, "value": example["contextIdColumn"]},
                    {"ID": 21, "value": example["conditionColumns"]},
                    {"ID": 22, "value": example["globalColumns"]},
                ],
            }
            resp = client.post(
                "/experiment/register",
                data={"data": json.dumps(payload)},
                files={"files": (f"{example['id']}.csv", example["csv"].encode("utf-8"), "text/csv")},
            )
            assert resp.status_code == 200, resp.text
            body = resp.json()
            assert body["experimentID"] > 0, body
            return body["experimentID"]

        single_exp = register_csv(examples["single-part-rru"])
        assert client.get(f"/experiment/detail/{single_exp}").status_code == 200
        single_ver = client.get(f"/part/706/sample-statistics/version", params={"experimentID": single_exp}).json()
        assert "dataVersion" not in single_ver
        assert single_ver["ruleVersion"] == spec["ruleVersion"]
        single_stats = client.get(
            f"/part/706/experiments/{single_exp}/sample-statistics",
            params={"generation": single_ver["indexVersion"]},
        ).json()
        assert single_stats["issues"] == []
        single_group, = single_stats["groups"]
        assert single_group["status"] == "ready"
        assert single_group["n"] == 3
        assert single_group["ruleProfile"] == "gpcs-sample-v1"
        assert [(r["id"], r["included"], r["reason"]) for r in single_group["records"]] == [
            ("R1_1", True, None), ("R2_1", True, None), ("R3_1", True, None), ("R4_1", False, "qc_excluded"),
        ]

        multi_exp = register_csv(examples["multipart-custom-metric"])
        assert client.get(f"/experiment/detail/{multi_exp}").status_code == 200
        target_ver = client.get(f"/part/1529/sample-statistics/version", params={"experimentID": multi_exp}).json()
        target_stats = client.get(
            f"/part/1529/experiments/{multi_exp}/sample-statistics",
            params={"generation": target_ver["indexVersion"]},
        ).json()
        by_metric = {group["measurementName"]: group for group in target_stats["groups"]}
        assert by_metric["MEFL"]["status"] == "ready"
        assert by_metric["MEFL"]["n"] == 3
        assert by_metric["MEFL"]["mean"] == pytest.approx(120.0)
        assert by_metric["OD600"]["status"] == "records_only"
        assert {i["code"] for i in by_metric["OD600"]["issues"]} == {"measurement_not_supported"}

        backbone_ver = client.get(f"/part/706/sample-statistics/version", params={"experimentID": multi_exp}).json()
        backbone_stats = client.get(
            f"/part/706/experiments/{multi_exp}/sample-statistics",
            params={"generation": backbone_ver["indexVersion"]},
        ).json()
        backbone_by_metric = {group["measurementName"]: group for group in backbone_stats["groups"]}
        assert backbone_by_metric["MEFL"]["status"] == "records_only"
        assert {i["code"] for i in backbone_by_metric["MEFL"]["issues"]} == {"combined_parts"}
        assert backbone_by_metric["OD600"]["status"] == "records_only"
        assert {i["code"] for i in backbone_by_metric["OD600"]["issues"]} == {"measurement_not_supported"}


