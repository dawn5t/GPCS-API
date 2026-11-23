from datetime import datetime, timezone
import hashlib
from inspect import iscoroutinefunction
import json
import os
from time import perf_counter
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect

import settings
from application.query.PartSelectionExport import (
    ExpansionAdditions, ExportBudgetExceeded, ExportRootUnavailable,
    PartSelectionExportQuery, RelationMode, SelectionExportLimits, SelectionIssue, SelectionRecord,
)
from infrastructure.relationship.Index import RelationshipIndexUnavailable
from .context import ContextDetail, contextDetail
from .experiment import ExperimentDetail, ExperimentRecord, experimentDetail
from .method import MethodDetail, methodDetail
from .part import PartDetail, partDetail


router = APIRouter(prefix="/export/part-selection", tags=["selection export"])
_NO_STORE = {"Cache-Control": "no-store"}
_MAX_ROOTS = 2048
_JSON = json.JSONEncoder(ensure_ascii=False, allow_nan=False, separators=(",", ":"))


class SelectionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rootPartIDs: list[Annotated[int, Field(strict=True, gt=0, le=2**53 - 1)]] = Field(
        min_length=1, max_length=_MAX_ROOTS,
    )
    relationMode: RelationMode


class SelectionScope(BaseModel):
    rootPartIDs: tuple[int, ...]
    relationMode: RelationMode


class DataVersion(BaseModel):
    dataset: str
    indexVersion: str
    strengthPreferencesVersion: str


class ExpectedObjects(BaseModel):
    parts: tuple[int, ...]
    sequences: tuple[int, ...]
    experiments: list[int]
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


def _dataVersion(config, generation: str, preferences: str) -> DataVersion:
    # Namespaces are authorized before fingerprinting. This digest is an identity, not a credential.
    dataset = hashlib.sha256(os.path.normcase(config.staticResource.staticPath).encode("utf-8")).hexdigest()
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
        return SelectionRequest.model_validate_json(body)
    except ValidationError as error:
        if any(issue["loc"] == ("rootPartIDs",) and issue["type"] == "too_long"
               for issue in error.errors(include_input=False, include_url=False)):
            raise _failure(413, "selection_too_many_roots", limit=_MAX_ROOTS) from error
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

    def response(self, metadata: SelectionMetadata, objects: dict[str, list[bytes]], readMs: float) -> Response:
        items = [self.encode(metadata)[:-1]]
        for field, rows in objects.items():
            items.extend((b',"' + field.encode("ascii") + b'":[', b",".join(rows), b"]"))
        items.append(b"}")
        if sum(map(len, items)) > self.maximum:
            raise _failure(413, "selection_response_too_large")
        return Response(b"".join(items), media_type="application/json", headers={
            **_NO_STORE, "Server-Timing": f"selection-read;dur={readMs:.2f}",
        })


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


def _prepare(request: Request, data: SelectionRequest) -> Response:
    config = _readConfig(request)
    started = datetime.now(timezone.utc)
    start = perf_counter()
    limits = SelectionExportLimits(**getattr(settings, "PART_SELECTION_READ_LIMITS", {}))
    try:
        selection = PartSelectionExportQuery(config, limits).prepare(data.rootPartIDs, data.relationMode)
    except ExportRootUnavailable as error:
        status = 404 if error.code == "missing" else 422
        raise _failure(status, "selection_root_unavailable", ID=error.ID, reason=error.code) from error
    except ExportBudgetExceeded as error:
        deadline = str(error) == "read_deadline"
        raise _failure(503 if deadline else 413, "selection_read_budget_exceeded", reason=str(error)) from error
    except RelationshipIndexUnavailable as error:
        raise _failure(503, "selection_index_unavailable") from error
    readMs = (perf_counter() - start) * 1000
    budget = _ResponseBudget()
    issues = list(selection.issues)
    coverageIssues = list(selection.coverageIssues)
    parts, _ = _encodeObjects(selection.parts, "part",
                              lambda item: partDetail(config, item, selection.strengthPreferences), budget, issues)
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
                          for ID in sorted(lostContexts & selection.structuralContextIDs))
    additions = selection.expandedAdditions
    if selection.relationMode == "context-expanded" and (lostExperiments or lostContexts or lostMethods):
        # Presence of a projection gap makes object additions conditional. Count the actual surviving rows.
        direct = [record for record in selection.recordScope
                  if any(match.kind == "direct" for match in record.matches)]
        directExperiments = {record.experimentID for record in direct}
        directContexts = selection.structuralContextIDs | {record.contextID for record in direct}
        directMethods = {record.methodID for record in direct}
        additions = ExpansionAdditions(
            sum(record.recordIndex is not None and all(match.kind != "direct" for match in record.matches)
                for record in selection.recordScope),
            additions.experiments - len(lostExperiments - directExperiments),
            additions.contexts - len(lostContexts - directContexts),
            additions.methods - len(lostMethods - directMethods),
        )
    result = SelectionMetadata(
        scope=SelectionScope(rootPartIDs=selection.rootPartIDs, relationMode=selection.relationMode),
        dataVersion=_dataVersion(config, selection.generation, selection.strengthPreferences.version),
        startedAt=started.isoformat(), finishedAt=datetime.now(timezone.utc).isoformat(),
        expected=ExpectedObjects(parts=selection.rootPartIDs, sequences=selection.rootPartIDs,
                                 experiments=sorted({record.experimentID for record in selection.recordScope}),
                                 contexts=selection.contextIDs, methods=selection.methodIDs),
        recordScope=selection.recordScope, issues=issues,
        relationshipCoverage=RelationshipCoverage(
            status="INCOMPLETE" if coverageIssues else "COMPLETE",
            issues=coverageIssues,
        ),
        expandedAdditions=additions,
    )
    return budget.response(result, {"parts": parts, "experiments": experiments,
                                    "contexts": contexts, "methods": methods}, readMs)


@router.post("/prepare", response_model=SelectionResponse, openapi_extra={
    "requestBody": {"required": True, "content": {"application/json": {
        "schema": SelectionRequest.model_json_schema(),
    }}},
})
async def prepare(request: Request) -> Response:
    data = await _requestData(request)
    return await run_in_threadpool(_prepare, request, data)


@router.get("/version", response_model=DataVersion)
def version(request: Request, response: Response) -> DataVersion:
    config = _readConfig(request)
    try:
        current = PartSelectionExportQuery(config).version()
    except RelationshipIndexUnavailable as error:
        raise _failure(503, "selection_index_unavailable") from error
    response.headers.update(_NO_STORE)
    return _dataVersion(config, current.generation, current.strengthPreferencesVersion)
