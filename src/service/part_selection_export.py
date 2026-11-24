from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
from inspect import iscoroutinefunction
import json
import os
from time import perf_counter
from typing import Annotated, Literal

from fastapi import APIRouter, Header, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect

import settings
from application.query.PartSelectionExport import (
    BatchEntity, ExpansionAdditions, ExperimentSelectionEvidence, ExportBudgetExceeded, ExportRootUnavailable,
    MAX_BATCH_OBJECTS, PartSelectionBatch, PartSelectionDetails, PartSelectionExport, PartSelectionExportQuery,
    PartSelectionPlan, RelatedSelectionIDs, RelationMode, SelectionBatchOutOfScope, SelectionExportLimits,
    SelectionIssue, SelectionRecord, SelectionVersion, SelectionVersionChanged,
)
from application.query.StrengthDisplay import StrengthDisplayPreferences
from infrastructure.relationship.Index import RelationshipIndexUnavailable
from .context import ContextDetail, contextDetail
from .experiment import ExperimentDetail, ExperimentRecord, experimentDetail
from .method import MethodDetail, methodDetail
from .part import PartDetail, partDetail


router = APIRouter(prefix="/export/part-selection", tags=["selection export"])
_NO_STORE = {"Cache-Control": "no-store"}
_MAX_ROOTS = 2048
_JSON = json.JSONEncoder(ensure_ascii=False, allow_nan=False, separators=(",", ":"))
_BATCH_HEADER = "X-GPCS-Selection-Batches"
_BYTES_HEADER = "X-GPCS-Selection-Bytes"
SelectionID = Annotated[int, Field(strict=True, gt=0, le=2**53 - 1)]
VersionValue = Annotated[str, Field(strict=True, min_length=1, max_length=128)]


class SelectionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rootPartIDs: list[SelectionID] = Field(min_length=1, max_length=_MAX_ROOTS)
    relationMode: RelationMode


class SelectionScope(BaseModel):
    rootPartIDs: tuple[int, ...]
    relationMode: RelationMode


class DataVersion(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dataset: VersionValue
    indexVersion: VersionValue
    strengthPreferencesVersion: VersionValue


class BatchSelection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    entity: BatchEntity
    ids: list[SelectionID] = Field(min_length=1, max_length=MAX_BATCH_OBJECTS)


class BatchRequest(BatchSelection):
    dataVersion: DataVersion


class BatchSelectionRequest(SelectionRequest):
    batch: BatchRequest


_REQUEST = TypeAdapter(SelectionRequest | BatchSelectionRequest)


def _requestSchema():
    schema = _REQUEST.json_schema()
    definitions = schema.pop("$defs")

    def inline(node):
        if isinstance(node, list):
            return [inline(item) for item in node]
        if not isinstance(node, dict):
            return node
        if "$ref" in node:
            return inline(definitions[node["$ref"].rsplit("/", 1)[-1]])
        return {key: inline(value) for key, value in node.items()}

    return inline(schema)


class ExpectedObjects(BaseModel):
    parts: tuple[int, ...]
    sequences: tuple[int, ...]
    experiments: tuple[int, ...]
    contexts: tuple[int, ...]
    methods: tuple[int, ...]


class RelationshipCoverage(BaseModel):
    status: Literal["COMPLETE", "INCOMPLETE"]
    issues: list[SelectionIssue]


class SelectionMetadata(BaseModel):
    scope: SelectionScope
    dataVersion: DataVersion
    startedAt: str
    finishedAt: str
    expected: ExpectedObjects
    recordScope: list[SelectionRecord]
    issues: list[SelectionIssue]
    relationshipCoverage: RelationshipCoverage
    expandedAdditions: ExpansionAdditions


class SelectedExperimentRecord(ExperimentRecord):
    value: int | float | str | None


class SelectedExperimentDetail(ExperimentDetail):
    records: list[SelectedExperimentRecord]


class SelectionResponse(SelectionMetadata):
    parts: list[PartDetail]
    experiments: list[SelectedExperimentDetail]
    contexts: list[ContextDetail]
    methods: list[MethodDetail]


class SelectionBatchPlanResponse(BaseModel):
    kind: Literal["batch-plan"] = "batch-plan"
    scope: SelectionScope
    dataVersion: DataVersion
    startedAt: str
    expected: ExpectedObjects
    relationshipCoverage: RelationshipCoverage
    directExpected: RelatedSelectionIDs
    experimentEvidence: tuple[ExperimentSelectionEvidence, ...]


class SelectionBatchMetadata(BaseModel):
    kind: Literal["batch"] = "batch"
    scope: SelectionScope
    dataVersion: DataVersion
    batch: BatchSelection
    finishedAt: str
    recordScope: list[SelectionRecord]
    issues: list[SelectionIssue]
    coverageIssues: list[SelectionIssue]


class SelectionBatchResponse(SelectionBatchMetadata):
    parts: list[PartDetail]
    experiments: list[SelectedExperimentDetail]
    contexts: list[ContextDetail]
    methods: list[MethodDetail]


@dataclass
class _EncodedDetails:
    objects: dict[str, list[bytes]]
    issues: list[SelectionIssue]
    coverageIssues: list[SelectionIssue]
    lostExperiments: set[int]
    lostContexts: set[int]
    lostMethods: set[int]


def _failure(status: int, code: str, **details) -> HTTPException:
    return HTTPException(status, detail={"code": code, **details}, headers=_NO_STORE)


def _readConfig(request: Request):
    context = request.state.context
    if request.headers.get("Authorization"):
        authorize = getattr(settings, "PART_SELECTION_READ_AUTHORIZER", None)
        if (not context.contextID or not callable(authorize) or iscoroutinefunction(authorize)
                or authorize(request, context.contextID) is not True):
            raise _failure(403, "selection_read_denied")
    try:
        return context.existingReadConfig()
    except PermissionError as error:
        raise _failure(403, "selection_read_denied") from error
    except (FileNotFoundError, OSError, ValueError) as error:
        raise _failure(404, "selection_dataset_unavailable") from error


def _dataset(config) -> str:
    # Namespaces are authorized before fingerprinting. This digest is an identity, not a credential.
    return hashlib.sha256(os.path.normcase(config.staticResource.staticPath).encode("utf-8")).hexdigest()


def _dataVersion(dataset: str, generation: str, preferences: str) -> DataVersion:
    return DataVersion(dataset=dataset, indexVersion=generation, strengthPreferencesVersion=preferences)


async def _requestData(request: Request) -> SelectionRequest:
    maximum = getattr(settings, "PART_SELECTION_REQUEST_BYTES", 64 * 1024)
    length = request.headers.get("Content-Length")
    if length is not None:
        try:
            if int(length) > maximum:
                raise _failure(413, "selection_request_too_large")
        except ValueError as error:
            raise _failure(422, "invalid_selection_request") from error
    body = bytearray()
    try:
        async for chunk in request.stream():
            if len(body) + len(chunk) > maximum:
                raise _failure(413, "selection_request_too_large")
            body.extend(chunk)
    except ClientDisconnect as error:
        raise _failure(400, "selection_request_interrupted") from error
    try:
        return _REQUEST.validate_json(body)
    except ValidationError as error:
        issues = error.errors(include_input=False, include_url=False)
        if any(issue["loc"][-1:] == ("rootPartIDs",) and issue["type"] == "too_long" for issue in issues):
            raise _failure(413, "selection_too_many_roots", limit=_MAX_ROOTS) from error
        if any("batch" in issue["loc"] and (issue["type"] != "missing" or issue["loc"][-1] != "batch")
               for issue in issues):
            raise _failure(422, "invalid_selection_batch") from error
        raise _failure(422, "invalid_selection_request") from error


class _ResponseBudget:
    def __init__(self):
        self.maximum = getattr(settings, "PART_SELECTION_RESPONSE_BYTES", 32 * 1024**2)
        self.remaining = self.maximum

    def encode(self, model: BaseModel) -> bytes:
        body = bytearray()
        for value in _JSON.iterencode(model.model_dump(mode="json")):
            encoded = value.encode("utf-8")
            if len(body) + len(encoded) > self.remaining:
                raise _failure(413, "selection_response_too_large")
            body.extend(encoded)
        self.remaining -= len(body)
        return bytes(body)

    def response(self, metadata: BaseModel, objects: dict[str, list[bytes]], readMs: float,
                 reportBytes: bool = False) -> Response:
        items = [self.encode(metadata)[:-1]]
        for field, rows in objects.items():
            items.extend((b',"' + field.encode("ascii") + b'":[', b",".join(rows), b"]"))
        items.append(b"}")
        size = sum(map(len, items))
        if size > self.maximum:
            raise _failure(413, "selection_response_too_large")
        headers = {**_NO_STORE, "Server-Timing": f"selection-read;dur={readMs:.2f}"}
        if reportBytes:
            headers[_BYTES_HEADER] = str(size)
        return Response(b"".join(items), media_type="application/json", headers=headers)


def _encodeObjects(items, kind, project, budget: _ResponseBudget,
                   issues: list[SelectionIssue]) -> tuple[list[bytes], set[int]]:
    encoded = []
    failed = set()
    for item in items:
        try:
            encoded.append(budget.encode(project(item)))
        except (ValueError, TypeError, OverflowError, RecursionError):
            if kind == "part":
                raise _failure(422, "selection_root_unavailable", ID=item.ID, reason="unreadable") from None
            failed.add(item.ID)
            issues.append(SelectionIssue(kind, item.ID, "invalid_detail"))
    return encoded, failed


def _encodeDetails(config, selection: PartSelectionDetails | PartSelectionExport,
                   preferences: StrengthDisplayPreferences, structuralContextIDs: set[int],
                   budget: _ResponseBudget) -> _EncodedDetails:
    issues = list(selection.issues)
    coverageIssues = list(selection.coverageIssues)
    parts, _ = _encodeObjects(selection.parts, "part",
                              lambda item: partDetail(config, item, preferences), budget, issues)
    experiments, lostExperiments = _encodeObjects(
        selection.experiments, "experiment",
        lambda item: experimentDetail(item, SelectedExperimentDetail), budget, issues,
    )
    contexts, lostContexts = _encodeObjects(selection.contexts, "context", contextDetail, budget, issues)
    methods, lostMethods = _encodeObjects(selection.methods, "method", methodDetail, budget, issues)
    for record in selection.recordScope:
        if record.experimentID in lostExperiments:
            record.recordIndex = None
    coverageIssues.extend(SelectionIssue("context", ID, "invalid_detail")
                          for ID in sorted(lostContexts & structuralContextIDs))
    return _EncodedDetails(
        {"parts": parts, "experiments": experiments, "contexts": contexts, "methods": methods},
        issues, coverageIssues, lostExperiments, lostContexts, lostMethods,
    )


def _coverage(issues: list[SelectionIssue]) -> RelationshipCoverage:
    return RelationshipCoverage(status="INCOMPLETE" if issues else "COMPLETE", issues=issues)


def _selectionResponse(config, dataset: str, selection: PartSelectionExport, started: datetime,
                       readMs: float) -> Response:
    budget = _ResponseBudget()
    encoded = _encodeDetails(config, selection, selection.strengthPreferences, selection.structuralContextIDs, budget)
    additions = selection.expandedAdditions
    if selection.relationMode == "context-expanded" and (encoded.lostExperiments or encoded.lostContexts or encoded.lostMethods):
        # Presence of a projection gap makes object additions conditional. Count the actual surviving rows.
        direct = [record for record in selection.recordScope
                  if any(match.kind == "direct" for match in record.matches)]
        directExperiments = {record.experimentID for record in direct}
        directContexts = selection.structuralContextIDs | {record.contextID for record in direct}
        directMethods = {record.methodID for record in direct}
        additions = ExpansionAdditions(
            sum(record.recordIndex is not None and all(match.kind != "direct" for match in record.matches)
                for record in selection.recordScope),
            additions.experiments - len(encoded.lostExperiments - directExperiments),
            additions.contexts - len(encoded.lostContexts - directContexts),
            additions.methods - len(encoded.lostMethods - directMethods),
        )
    result = SelectionMetadata(
        scope=SelectionScope(rootPartIDs=selection.rootPartIDs, relationMode=selection.relationMode),
        dataVersion=_dataVersion(dataset, selection.generation, selection.strengthPreferences.version),
        startedAt=started.isoformat(), finishedAt=datetime.now(timezone.utc).isoformat(),
        expected=ExpectedObjects(parts=selection.rootPartIDs, sequences=selection.rootPartIDs,
                                 experiments=tuple(sorted({record.experimentID for record in selection.recordScope})),
                                 contexts=selection.contextIDs, methods=selection.methodIDs),
        recordScope=selection.recordScope, issues=encoded.issues,
        relationshipCoverage=_coverage(encoded.coverageIssues),
        expandedAdditions=additions,
    )
    return budget.response(result, encoded.objects, readMs)


def _planResponse(dataset: str, plan: PartSelectionPlan, started: datetime, readMs: float) -> Response:
    related = plan.expected.related
    result = SelectionBatchPlanResponse(
        scope=SelectionScope(rootPartIDs=plan.rootPartIDs, relationMode=plan.relationMode),
        dataVersion=_dataVersion(dataset, plan.version.generation, plan.version.strengthPreferencesVersion),
        startedAt=started.isoformat(),
        expected=ExpectedObjects(parts=plan.rootPartIDs, sequences=plan.rootPartIDs,
                                 experiments=related.experiments, contexts=related.contexts, methods=related.methods),
        relationshipCoverage=_coverage(list(plan.coverageIssues)), directExpected=plan.directExpected,
        experimentEvidence=plan.experimentEvidence,
    )
    return _ResponseBudget().response(result, {}, readMs, reportBytes=True)


def _batchResponse(config, dataset: str, data: BatchSelectionRequest, batch: PartSelectionBatch,
                   readMs: float) -> Response:
    budget = _ResponseBudget()
    encoded = _encodeDetails(config, batch.details, batch.strengthPreferences, batch.structuralContextIDs, budget)
    result = SelectionBatchMetadata(
        scope=SelectionScope(rootPartIDs=batch.rootPartIDs, relationMode=data.relationMode),
        dataVersion=_dataVersion(dataset, batch.version.generation, batch.version.strengthPreferencesVersion),
        batch=BatchSelection(entity=data.batch.entity, ids=data.batch.ids),
        finishedAt=datetime.now(timezone.utc).isoformat(), recordScope=batch.details.recordScope,
        issues=encoded.issues, coverageIssues=encoded.coverageIssues,
    )
    return budget.response(result, encoded.objects, readMs, reportBytes=True)


def _prepare(request: Request, data: SelectionRequest, allowBatches: bool) -> Response:
    config = _readConfig(request)
    dataset = _dataset(config)
    started = datetime.now(timezone.utc)
    start = perf_counter()
    limits = SelectionExportLimits(**getattr(settings, "PART_SELECTION_READ_LIMITS", {}))
    query = PartSelectionExportQuery(config, limits)
    plan = None
    batch = None
    selection = None
    try:
        if isinstance(data, BatchSelectionRequest):
            requested = data.batch.dataVersion
            if requested.dataset != dataset:
                raise SelectionVersionChanged()
            version = SelectionVersion(requested.indexVersion, requested.strengthPreferencesVersion)
            batch = query.readBatch(data.rootPartIDs, data.relationMode, version, data.batch.entity, data.batch.ids)
        elif allowBatches:
            plan, selection = query.begin(data.rootPartIDs, data.relationMode)
        else:
            selection = query.prepare(data.rootPartIDs, data.relationMode)
    except ExportRootUnavailable as error:
        status = 404 if error.code == "missing" else 422
        raise _failure(status, "selection_root_unavailable", ID=error.ID, reason=error.code) from error
    except ExportBudgetExceeded as error:
        deadline = str(error) == "read_deadline"
        raise _failure(503 if deadline else 413, "selection_read_budget_exceeded", reason=str(error)) from error
    except RelationshipIndexUnavailable as error:
        raise _failure(503, "selection_index_unavailable") from error
    except SelectionVersionChanged as error:
        raise _failure(409, "selection_source_changed") from error
    except SelectionBatchOutOfScope as error:
        raise _failure(422, "invalid_selection_batch") from error
    readMs = (perf_counter() - start) * 1000

    if batch is not None:
        response = _batchResponse(config, dataset, data, batch, readMs)
    elif selection is None:
        response = _planResponse(dataset, plan, started, readMs)
    else:
        try:
            response = _selectionResponse(config, dataset, selection, started, readMs)
        except HTTPException as error:
            if plan is None or error.status_code != 413 or error.detail != {"code": "selection_response_too_large"}:
                raise
            response = _planResponse(dataset, plan, started, readMs)

    if allowBatches and request.headers.get("Authorization") and _dataset(_readConfig(request)) != dataset:
        raise _failure(409, "selection_source_changed")
    return response


@router.post("/prepare", response_model=SelectionResponse | SelectionBatchPlanResponse | SelectionBatchResponse, openapi_extra={
    "requestBody": {"required": True, "content": {"application/json": {
        "schema": _requestSchema(),
    }}},
})
async def prepare(request: Request, selectionBatches: Annotated[str | None, Header(alias=_BATCH_HEADER)] = None) -> Response:
    data = await _requestData(request)
    allowBatches = selectionBatches == "1"
    if selectionBatches not in {None, "1"} or (isinstance(data, BatchSelectionRequest) and not allowBatches):
        raise _failure(422, "invalid_selection_batch")
    return await run_in_threadpool(_prepare, request, data, allowBatches)


@router.get("/version", response_model=DataVersion)
def version(request: Request, response: Response) -> DataVersion:
    config = _readConfig(request)
    try:
        current = PartSelectionExportQuery(config).version()
    except RelationshipIndexUnavailable as error:
        raise _failure(503, "selection_index_unavailable") from error
    response.headers.update(_NO_STORE)
    return _dataVersion(_dataset(config), current.generation, current.strengthPreferencesVersion)
