"""Object-scoped, read-only relationship pages from the current dataset."""
from typing import Literal

from fastapi import APIRouter, HTTPException, Path, Query, Request
from pydantic import BaseModel
from application.query.Association import AssociationQuery, AssociationCursorExpired
from infrastructure.relationship.Association import AssociationSummaryUnavailable
from application.query.Relationship import (
    RelationshipQuery, RelationshipNotFound, RelationshipIndexUnavailable, RelationshipInvalidQuery,
)


router = APIRouter(tags=['relationships'])


class AssociationCounts(BaseModel):
    directExperiments: int
    contextExperiments: int
    allExperiments: int


class AssociationEvidence(BaseModel):
    recordId: str | None
    recordIndex: int
    contextId: int | None


class AssociationExperiment(BaseModel):
    experimentId: int
    name: str
    relation: Literal['direct', 'context']
    methodId: int | None
    methodName: str | None
    methodState: Literal['registered', 'unregistered', 'missing', 'unknown']
    methodSourceState: Literal['absent', 'null', 'empty', 'zero', 'id', 'unknown']
    evidence: AssociationEvidence
    missing: list[Literal['method', 'context', 'part']]


class AssociationResult(BaseModel):
    partId: int
    generation: str
    items: list[AssociationExperiment]
    total: int
    counts: AssociationCounts
    hasMore: bool
    nextCursor: str | None
    partial: bool


@router.get('/part/{ID}/experiments', response_model=AssociationResult)
def part_experiments(request: Request, ID: int = Path(ge=1),
                     relation: Literal['all', 'direct', 'context'] = 'all',
                     pageSize: int = Query(default=20, ge=1, le=50),
                     cursor: str | None = Query(default=None, max_length=8192)) -> AssociationResult:
    try:
        page = AssociationQuery(request.state.context.config()).experiments(ID, relation, pageSize, cursor)
    except AssociationCursorExpired as error:
        raise HTTPException(409, detail={'code':'source_changed','message':str(error)}) from error
    except RelationshipNotFound as error:
        raise HTTPException(404, detail={'code':'object_not_found','message':str(error)}) from error
    except AssociationSummaryUnavailable as error:
        raise HTTPException(503, detail={'code':'association_summary_unavailable','message':str(error)}) from error
    except RelationshipIndexUnavailable as error:
        raise HTTPException(503, detail={'code':'relationship_index_unavailable','message':str(error)}) from error
    except ValueError as error:
        raise HTTPException(422, detail={'code':'invalid_association_query','message':str(error)}) from error
    return AssociationResult(partId=page.partId, generation=page.generation,
        items=[AssociationExperiment(experimentId=row.experimentId, name=row.name, relation=row.relation,
            methodId=row.methodId, methodName=row.methodName, methodState=row.methodState,
            methodSourceState=row.methodSourceState,
            evidence=AssociationEvidence(recordId=row.evidence.recordId,recordIndex=row.evidence.recordIndex,contextId=row.evidence.contextId),
            missing=row.missing) for row in page.items],
        total=page.total, counts=AssociationCounts(directExperiments=page.counts.directExperiments,
            contextExperiments=page.counts.contextExperiments, allExperiments=page.counts.allExperiments),
        hasMore=page.hasMore, nextCursor=page.nextCursor, partial=page.partial)


def _view(request: Request, entityType: str, ID: int, kind: str,
          page: int, pageSize: int) -> dict:
    # Use exactly the same request context as existing detail routes.
    service = RelationshipQuery(request.state.context.config())
    try:
        return service.view(entityType, ID, kind, page=page, pageSize=pageSize)
    except RelationshipNotFound:
        raise HTTPException(404, detail={'code': 'RELATIONSHIP_ENTITY_NOT_FOUND'})
    except RelationshipIndexUnavailable:
        raise HTTPException(503, detail={'code': 'RELATIONSHIP_INDEX_UNAVAILABLE'})
    except RelationshipInvalidQuery:
        raise HTTPException(422, detail={'code': 'INVALID_RELATIONSHIP_QUERY'})


@router.get('/part/{ID}/relationships')
def part_relationships(
    request: Request,
    ID: int = Path(ge=1),
    kind: Literal['direct-records', 'structural-contexts', 'context-records'] = 'direct-records',
    page: int = Query(default=1, ge=1),
    pageSize: int = Query(default=3, ge=1, le=50),
) -> dict:
    return _view(request, 'part', ID, kind, page, pageSize)


@router.get('/context/{ID}/relationships')
def context_relationships(
    request: Request,
    ID: int = Path(ge=1),
    kind: Literal['records', 'structural-parts'] = 'records',
    page: int = Query(default=1, ge=1),
    pageSize: int = Query(default=3, ge=1, le=50),
) -> dict:
    return _view(request, 'context', ID, kind, page, pageSize)
