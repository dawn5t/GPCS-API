from dataclasses import asdict
from time import perf_counter
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Path, Query, Request, Response
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictFloat, StrictInt, StrictStr

import settings
from application.query.Association import AssociationCursorExpired, AssociationQuery
from application.query.PartSampleStatistics import (
    PartSampleStatisticsQuery, SAMPLE_STATISTICS_RULE_VERSION,
    SampleStatisticsScopeUnavailable, SampleStatisticsSourceChanged,
)
from application.query.SampleStatisticsSpec import sampleStatisticsContractSpec
from application.query.SelectionRead import ExportBudgetExceeded, SelectionExportLimits
from infrastructure.relationship.Index import RelationshipIndexUnavailable, RelationshipNotFound
from .bounded_json import ResponseBodyTooLarge, encodeBoundedJSON
from .dataset_read import datasetIdentity, existingDatasetReadConfig
from .relationship import AssociationResult


_NO_STORE = {"Cache-Control": "no-store"}
PartID = Annotated[int, Path(ge=1, le=2**53 - 1)]


class _ReadOnlyRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def withCachePolicy(request: Request) -> Response:
            try:
                response = await handler(request)
            except RequestValidationError as error:
                response = await request_validation_exception_handler(request, error)
            response.headers.update(_NO_STORE)
            return response

        return withCachePolicy


router = APIRouter(tags=["part sample statistics"], route_class=_ReadOnlyRoute)


class SampleDataVersion(BaseModel):
    dataset: str
    indexVersion: str
    ruleVersion: str | None


class SampleExperimentPage(AssociationResult):
    dataVersion: SampleDataVersion


class SampleCondition(BaseModel):
    model_config = ConfigDict(from_attributes=True, allow_inf_nan=False)
    name: str
    value: StrictStr | StrictBool | StrictInt | StrictFloat | None
    unit: str | None


class DefaultStrengthGroup(BaseModel):
    model_config = ConfigDict(from_attributes=True, allow_inf_nan=False)
    id: str = Field(validation_alias="groupID")
    status: Literal["ready"] = "ready"
    measurementName: str
    sourceUnit: str | None
    condition: str | None
    contextID: int | None
    contextName: str | None
    host: str | None
    medium: str | None
    cultureHours: int | None
    conditionConflict: bool = False
    conditionInterpreted: bool = False
    conditions: list[SampleCondition] = Field(default_factory=list)
    mean: StrictInt | StrictFloat
    n: int = Field(gt=0)


class DefaultStrengthSummary(BaseModel):
    experimentID: int
    experimentName: str | None
    methodID: int | None
    group: DefaultStrengthGroup


class DefaultStrengthResult(BaseModel):
    partID: int
    hasExperiments: bool
    dataVersion: SampleDataVersion
    status: Literal["ready", "empty", "incomplete"]
    summary: DefaultStrengthSummary | None


class SampleIssue(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    code: str
    recordID: str | None
    sourcePosition: int | None
    detail: str | None


class SampleRecord(BaseModel):
    model_config = ConfigDict(from_attributes=True, allow_inf_nan=False)
    id: str | None
    sourcePosition: int
    sampleID: str | None
    value: StrictInt | StrictFloat | None
    sourceValue: str
    sourceUnit: str | None
    conditions: list[SampleCondition]
    replicate: int | None
    included: bool
    reason: str | None


class SampleGroup(BaseModel):
    model_config = ConfigDict(from_attributes=True, allow_inf_nan=False)
    id: str
    measurementName: str
    sourceUnit: str | None
    condition: str | None
    contextID: int | None
    contextName: str | None
    host: str | None
    partIDs: list[int]
    referenceSampleIDs: list[str]
    backgroundSampleIDs: list[str]
    replicateGroup: str | None
    conditions: list[SampleCondition]
    medium: str | None
    cultureHours: int | None
    conditionConflict: bool = False
    conditionInterpreted: bool = False
    ruleProfile: str | None = None
    status: Literal["ready", "empty", "records_only", "incomplete"]
    n: int | None
    mean: StrictInt | StrictFloat | None
    sd: float | None
    recordCount: int
    records: list[SampleRecord]
    issues: list[SampleIssue]


class SampleExperimentStatistics(BaseModel):
    partID: int
    experimentID: int
    experimentName: str | None
    methodID: int | None
    methodFingerprint: str | None
    dataVersion: SampleDataVersion
    groups: list[SampleGroup]
    issues: list[SampleIssue]


class ContractConditionMatchModel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    name: StrictStr
    value: StrictStr
    unit: StrictStr


class ContractProfileModel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    id: StrictStr
    kind: Literal["generic", "builtin"]
    precedence: StrictInt
    activationKeys: list[StrictStr]
    triggerCondition: ContractConditionMatchModel | None


class ContractFieldModel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    name: StrictStr
    requirement: Literal["required", "conditional", "optional"]
    scope: Literal["record", "global", "record_or_global"]
    recommendedCsvPlacement: Literal["conditionColumns", "globalColumns"]
    unitPolicy: Literal["empty"]
    valueType: Literal["enum", "positive_int", "finite_number", "qc_status", "text", "semicolon_list"]
    allowedValues: list[StrictStr]
    allowedPrefixes: list[StrictStr]
    admittedValues: list[StrictStr]
    aliases: list[StrictStr]
    description: StrictStr


class ControlProofBundleModel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    allOrNothing: StrictBool
    fields: list[StrictStr]
    invariants: list[StrictStr]


class StrengthMetricsSpecModel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    defaultNames: list[StrictStr]
    defaultNameUnitPolicy: Literal["empty_or_equal_to_metric_name"]
    genericNameAliases: list[StrictStr]
    genericNameAllowedUnits: list[StrictStr]
    customDeclarationField: StrictStr
    customOverridesDefaults: StrictBool
    singleMetricRoleField: StrictStr
    singleMetricRoleAllowedOnMultiTarget: StrictBool
    separator: StrictStr


class ComparableConditionsSpecModel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    minNonEmptyCount: StrictInt
    roleConditionsExcludedFromComparable: list[StrictStr]
    recommendedExamples: list[StrictStr]


class ContractGuardrailsModel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    technicalReplicateRequiredToken: StrictStr
    technicalReplicateCompanionTokens: list[StrictStr]
    technicalReplicateBlockedNames: list[StrictStr]
    unclaimedQcBlockedNames: list[StrictStr]
    unclaimedQcTokens: list[StrictStr]
    unclaimedReplicateVariantNames: list[StrictStr]
    blockedNameExemptionsPolicy: StrictStr
    csvParserNullLiterals: list[StrictStr]
    contractDisallowedNullText: StrictStr
    directCsvBlankPartCell: StrictStr
    emptyConditionCell: StrictStr
    csvTextLeadingCharPolicy: Literal["avoid_leading_numeric_or_sign"]
    globalColumnsRequireUniformRows: StrictBool
    groupUniquenessFields: list[StrictStr]
    recordIdMustBeUnique: StrictBool
    scopeAllOrNoneFields: list[StrictStr]
    maxSafeInteger: StrictInt


class CsvExampleModel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    id: StrictStr
    title: StrictStr
    usesSyntheticIds: StrictBool
    recordIdColumn: StrictStr
    sampleIdColumn: StrictStr
    contextIdColumn: StrictStr
    partIdColumns: list[StrictStr]
    targetColumns: list[StrictStr]
    conditionColumns: list[StrictStr]
    globalColumns: list[StrictStr]
    partIdByName: StrictBool
    contextIdByName: StrictBool
    csv: StrictStr


class SampleStatisticsContractResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    ruleVersion: StrictStr
    contractVersion: StrictStr
    profiles: list[ContractProfileModel]
    fields: list[ContractFieldModel]
    controlProofBundle: ControlProofBundleModel
    strengthMetrics: StrengthMetricsSpecModel
    comparableConditionRequirement: ComparableConditionsSpecModel
    guardrails: ContractGuardrailsModel
    csvExamples: list[CsvExampleModel]


def _buildContractResponse() -> SampleStatisticsContractResponse:
    spec = sampleStatisticsContractSpec()
    return SampleStatisticsContractResponse(
        ruleVersion=spec.ruleVersion,
        contractVersion=spec.contractVersion,
        profiles=[
            ContractProfileModel(
                id=profile.id,
                kind=profile.kind,
                precedence=profile.precedence,
                activationKeys=list(profile.activationKeys),
                triggerCondition=(
                    None if profile.triggerCondition is None else ContractConditionMatchModel(
                        name=profile.triggerCondition.name,
                        value=profile.triggerCondition.value,
                        unit=profile.triggerCondition.unit,
                    )
                ),
            )
            for profile in spec.profiles
        ],
        fields=[
            ContractFieldModel(
                name=field.name,
                requirement=field.requirement,
                scope=field.scope,
                recommendedCsvPlacement=field.recommendedCsvPlacement,
                unitPolicy=field.unitPolicy,
                valueType=field.valueType,
                allowedValues=list(field.allowedValues),
                allowedPrefixes=list(field.allowedPrefixes),
                admittedValues=list(field.admittedValues),
                aliases=list(field.aliases),
                description=field.description,
            )
            for field in spec.fields
        ],
        controlProofBundle=ControlProofBundleModel(
            allOrNothing=spec.controlProofBundle.allOrNothing,
            fields=list(spec.controlProofBundle.fields),
            invariants=list(spec.controlProofBundle.invariants),
        ),
        strengthMetrics=StrengthMetricsSpecModel(
            defaultNames=list(spec.strengthMetrics.defaultNames),
            defaultNameUnitPolicy=spec.strengthMetrics.defaultNameUnitPolicy,
            genericNameAliases=list(spec.strengthMetrics.genericNameAliases),
            genericNameAllowedUnits=list(spec.strengthMetrics.genericNameAllowedUnits),
            customDeclarationField=spec.strengthMetrics.customDeclarationField,
            customOverridesDefaults=spec.strengthMetrics.customOverridesDefaults,
            singleMetricRoleField=spec.strengthMetrics.singleMetricRoleField,
            singleMetricRoleAllowedOnMultiTarget=spec.strengthMetrics.singleMetricRoleAllowedOnMultiTarget,
            separator=spec.strengthMetrics.separator,
        ),
        comparableConditionRequirement=ComparableConditionsSpecModel(
            minNonEmptyCount=spec.comparableConditionRequirement.minNonEmptyCount,
            roleConditionsExcludedFromComparable=list(
                spec.comparableConditionRequirement.roleConditionsExcludedFromComparable
            ),
            recommendedExamples=list(spec.comparableConditionRequirement.recommendedExamples),
        ),
        guardrails=ContractGuardrailsModel(
            technicalReplicateRequiredToken=spec.guardrails.technicalReplicateRequiredToken,
            technicalReplicateCompanionTokens=list(spec.guardrails.technicalReplicateCompanionTokens),
            technicalReplicateBlockedNames=list(spec.guardrails.technicalReplicateBlockedNames),
            unclaimedQcBlockedNames=list(spec.guardrails.unclaimedQcBlockedNames),
            unclaimedQcTokens=list(spec.guardrails.unclaimedQcTokens),
            unclaimedReplicateVariantNames=list(spec.guardrails.unclaimedReplicateVariantNames),
            blockedNameExemptionsPolicy=spec.guardrails.blockedNameExemptionsPolicy,
            csvParserNullLiterals=list(spec.guardrails.csvParserNullLiterals),
            contractDisallowedNullText=spec.guardrails.contractDisallowedNullText,
            directCsvBlankPartCell=spec.guardrails.directCsvBlankPartCell,
            emptyConditionCell=spec.guardrails.emptyConditionCell,
            csvTextLeadingCharPolicy=spec.guardrails.csvTextLeadingCharPolicy,
            globalColumnsRequireUniformRows=spec.guardrails.globalColumnsRequireUniformRows,
            groupUniquenessFields=list(spec.guardrails.groupUniquenessFields),
            recordIdMustBeUnique=spec.guardrails.recordIdMustBeUnique,
            scopeAllOrNoneFields=list(spec.guardrails.scopeAllOrNoneFields),
            maxSafeInteger=spec.guardrails.maxSafeInteger,
        ),
        csvExamples=[
            CsvExampleModel(
                id=example.id,
                title=example.title,
                usesSyntheticIds=example.usesSyntheticIds,
                recordIdColumn=example.recordIdColumn,
                sampleIdColumn=example.sampleIdColumn,
                contextIdColumn=example.contextIdColumn,
                partIdColumns=list(example.partIdColumns),
                targetColumns=list(example.targetColumns),
                conditionColumns=list(example.conditionColumns),
                globalColumns=list(example.globalColumns),
                partIdByName=example.partIdByName,
                contextIdByName=example.contextIdByName,
                csv=example.csv,
            )
            for example in spec.csvExamples
        ],
    )


def _failure(status: int, code: str, **details) -> HTTPException:
    return HTTPException(status, detail={"code": code, **details}, headers=_NO_STORE)


def _access(request: Request):
    authorization = request.headers.get("Authorization")
    if authorization is None:
        if getattr(settings, "PART_SAMPLE_STATISTICS_PUBLIC_DEFAULT", False) is not True:
            raise _failure(403, "sample_statistics_read_denied")
    else:
        contextID = request.state.context.contextID
        if not contextID or not authorization.startswith("Context ") or authorization[8:].strip() != contextID:
            raise _failure(403, "sample_statistics_read_denied")
    authorize = getattr(settings, "PART_SAMPLE_STATISTICS_READ_AUTHORIZER", None)
    try:
        config = existingDatasetReadConfig(request, authorize)
    except PermissionError as error:
        raise _failure(403, "sample_statistics_read_denied") from error
    except (OSError, ValueError) as error:
        raise _failure(404, "sample_statistics_dataset_unavailable") from error

    dataset = datasetIdentity(config)
    rules = getattr(settings, "PART_SAMPLE_STATISTICS_RULES", None)
    if rules is not None and not isinstance(rules, dict):
        raise _failure(503, "sample_statistics_rule_configuration_invalid")
    return config, dataset


def _dataVersion(dataset: str, generation: str) -> SampleDataVersion:
    return SampleDataVersion(dataset=dataset, indexVersion=generation, ruleVersion=SAMPLE_STATISTICS_RULE_VERSION)


def _limits() -> SelectionExportLimits:
    return SelectionExportLimits(**getattr(settings, "PART_SAMPLE_STATISTICS_READ_LIMITS", {}))


def _budgetFailure(error: ExportBudgetExceeded) -> HTTPException:
    kind = str(error)
    status = 503 if kind == "read_deadline" else 413
    return _failure(status, "sample_statistics_read_budget_exceeded", reason=kind)


def _response(result: BaseModel, started: float) -> Response:
    maximum = getattr(settings, "PART_SAMPLE_STATISTICS_RESPONSE_BYTES", 32 * 1024**2)
    try:
        encoded = encodeBoundedJSON(result, maximum)
    except ResponseBodyTooLarge as error:
        raise _failure(413, "sample_statistics_response_too_large") from error
    measured = (perf_counter() - started) * 1000
    return Response(encoded, media_type="application/json",
                    headers={"Server-Timing": f"sample-statistics;dur={measured:.2f}"})


@router.get("/part/{ID}/sample-statistics/default", response_model=DefaultStrengthResult)
def defaultStrength(request: Request, ID: PartID) -> Response:
    started = perf_counter()
    config, dataset = _access(request)
    try:
        result = PartSampleStatisticsQuery(config, limits=_limits()).default(ID)
    except SampleStatisticsSourceChanged as error:
        raise _failure(409, "source_changed") from error
    except SampleStatisticsScopeUnavailable as error:
        raise _failure(404, "sample_statistics_scope_unavailable") from error
    except RelationshipIndexUnavailable as error:
        raise _failure(503, "sample_statistics_index_unavailable") from error
    except ExportBudgetExceeded as error:
        raise _budgetFailure(error) from error
    candidate = result.candidate
    summary = None if candidate is None else DefaultStrengthSummary(
        experimentID=candidate.experimentID, experimentName=candidate.experimentName, methodID=candidate.methodID,
        group=DefaultStrengthGroup.model_validate(candidate),
    )
    return _response(DefaultStrengthResult(partID=result.partID, dataVersion=_dataVersion(dataset, result.generation),
                                          status=result.status, hasExperiments=result.hasExperiments, summary=summary), started)


@router.get("/part/{ID}/sample-statistics/experiments", response_model=SampleExperimentPage)
def experiments(request: Request, ID: PartID, pageSize: int = Query(default=20, ge=1, le=50),
                cursor: str | None = Query(default=None, max_length=8192)) -> Response:
    started = perf_counter()
    config, dataset = _access(request)
    try:
        page = AssociationQuery(config, readLimits=_limits()).experiments(ID, "direct", pageSize, cursor)
    except AssociationCursorExpired as error:
        raise _failure(409, "source_changed") from error
    except RelationshipNotFound as error:
        raise _failure(404, "sample_statistics_scope_unavailable") from error
    except RelationshipIndexUnavailable as error:
        raise _failure(503, "sample_statistics_index_unavailable") from error
    except ExportBudgetExceeded as error:
        raise _budgetFailure(error) from error
    except ValueError as error:
        raise _failure(422, "invalid_sample_statistics_request") from error
    result = SampleExperimentPage(**asdict(page), dataVersion=_dataVersion(dataset, page.generation))
    return _response(result, started)


@router.get("/part/{ID}/experiments/{experimentID}/sample-statistics", response_model=SampleExperimentStatistics)
def statistics(request: Request, ID: PartID, experimentID: PartID,
               generation: str = Query(min_length=1, max_length=128)) -> Response:
    started = perf_counter()
    config, dataset = _access(request)
    try:
        result = PartSampleStatisticsQuery(config, limits=_limits()).read(ID, experimentID, generation)
    except SampleStatisticsSourceChanged as error:
        raise _failure(409, "source_changed") from error
    except SampleStatisticsScopeUnavailable as error:
        raise _failure(404, "sample_statistics_scope_unavailable") from error
    except RelationshipIndexUnavailable as error:
        raise _failure(503, "sample_statistics_index_unavailable") from error
    except ExportBudgetExceeded as error:
        raise _budgetFailure(error) from error
    document = SampleExperimentStatistics(
        partID=result.partID, experimentID=result.experimentID, experimentName=result.experimentName,
        methodID=result.methodID, methodFingerprint=result.methodFingerprint,
        dataVersion=_dataVersion(dataset, result.generation), groups=result.groups, issues=result.issues,
    )
    return _response(document, started)


@router.get("/part/{ID}/sample-statistics/version", response_model=SampleDataVersion)
def version(request: Request, ID: PartID, experimentID: int = Query(ge=1, le=2**53 - 1)) -> SampleDataVersion:
    config, dataset = _access(request)
    try:
        generation = PartSampleStatisticsQuery(config, limits=_limits()).version(ID, experimentID)
    except SampleStatisticsScopeUnavailable as error:
        raise _failure(404, "sample_statistics_scope_unavailable") from error
    except RelationshipIndexUnavailable as error:
        raise _failure(503, "sample_statistics_index_unavailable") from error
    except ExportBudgetExceeded as error:
        raise _budgetFailure(error) from error
    return _dataVersion(dataset, generation)


@router.get(
    "/experiment/specs/sample-statistics",
    response_model=SampleStatisticsContractResponse,
    tags=["experiment"],
)
def sampleStatisticsContract() -> SampleStatisticsContractResponse:
    return _buildContractResponse()
