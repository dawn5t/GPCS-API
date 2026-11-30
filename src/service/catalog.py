from dataclasses import dataclass
from typing import Annotated

from fastapi import HTTPException, Query, Request
from application.query.Filter import QueryFilter
from model.Catalog import CatalogOptions
from .filter import FilterParser


FIELDS = {
    'method': {'ID', 'name', 'date', 'author'},
    'experiment': {'ID', 'name', 'date', 'author', 'recordCount', 'contextID', 'partID'},
    'context': {'ID', 'name', 'contextType', 'host', 'partID'},
    'part': {'ID', 'name', 'note', 'functionality', 'sequence'},
}
INTEGER_FIELDS = {'ID', 'recordCount', 'contextID', 'partID'}


@dataclass
class CatalogRequest:
    filters: list[QueryFilter]
    options: CatalogOptions


def catalogParameters(request: Request, filter: str = '', searchField: str = '',
                      searchText: str = '', dateFrom: str = '', dateTo: str = '',
                      sortBy: str = '', sortOrder: str = '',
                      hosts: Annotated[list[str] | None, Query()] = None,
                      types: Annotated[list[str] | None, Query()] = None,
                      partType: str = '',
                      pageIndex: int = 1, pageSize: int = 100) -> CatalogRequest:
    entity = request.url.path.rstrip('/').split('/')[-2]
    try:
        if pageIndex < 1 or pageSize < 1:
            raise ValueError('Page number and size must be positive.')
        if filter.strip() and searchText:
            raise ValueError('Use either filter or structured search, not both.')
        if searchField and searchField not in FIELDS[entity]:
            raise ValueError('Unsupported search field.')
        if sortOrder and not sortBy:
            raise ValueError('Sort order requires a sort field.')
        if entity not in ('method', 'experiment') and (dateFrom or dateTo or sortBy == 'date'):
            raise ValueError('This catalog does not have a date field.')
        if entity != 'context' and (hosts or types):
            raise ValueError('Host and type facets require the context catalog.')
        if partType and (entity != 'part' or partType not in ('Promoter', 'RBS', 'CDS', 'Terminator')):
            raise ValueError('Unsupported part functionality.')
        filters = FilterParser.parseString(filter, detectNumbers=False)
        if searchText:
            if not searchField:
                raise ValueError('Search text requires a field.')
            operator = '=' if searchField in ('ID', 'recordCount') else '@' if searchField in INTEGER_FIELDS else '#'
            filters = [QueryFilter(searchField, operator, searchText)]
        typed = []
        for criterion in filters:
            if criterion.name not in FIELDS[entity]:
                raise ValueError('Unsupported filter field.')
            if criterion.name in INTEGER_FIELDS and isinstance(criterion.value, float) and not criterion.value.is_integer():
                raise ValueError('Identity and count fields require integers.')
            value = int(criterion.value) if criterion.name in INTEGER_FIELDS else str(criterion.value)
            typed.append(QueryFilter(criterion.name, criterion.operator, value))
        if partType:
            typed.append(QueryFilter('functionality', '#', partType))
        options = CatalogOptions(dateFrom=dateFrom, dateTo=dateTo, sortBy=sortBy,
                                 sortOrder=sortOrder or 'asc', hosts=tuple(hosts or ()),
                                 types=tuple(types or ()))
        return CatalogRequest(typed, options)
    except (TypeError, ValueError) as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
