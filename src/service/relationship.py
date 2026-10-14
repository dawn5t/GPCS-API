"""Object-scoped, read-only relationship pages from the current dataset."""
from typing import Literal

from fastapi import APIRouter, HTTPException, Path, Query, Request
from application.query.Relationship import (
    RelationshipQuery, RelationshipNotFound, RelationshipIndexUnavailable, RelationshipInvalidQuery,
)


router = APIRouter(tags=['relationships'])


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
