#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Created on Sat Sep 20 16:39:33 2025
@author: Tz Wang <wangtianze23@mails.ucas.ac.cn>
"""

from fastapi import APIRouter, Request, HTTPException, UploadFile, Depends
from .catalog import CatalogRequest, catalogParameters
from application.maintenance.RelationshipBatch import relationshipBatch
from pydantic import BaseModel, Json
from application.query.Context import ContextQuery, UnitView
from application.query.Filter import QueryFilter
from application.query.Pagination import PaginationOption
from application.registration.Context import ContextFileRegistration
from application.command.Context import ContextCommand
from .file import \
    FileSpecification, TemplateFile, \
    getFileSpecs, getFileTemplates, parseUploadedFiles, removeTempFiles
from .filter import FilterParser
from .localization import Translation
from .metadata import \
    MetadataEntry, MetadataSpecification, getRegistrationMetadataSpecs, \
    getUpdatingMetadataSpecs, parseMetadata
from .pagination import PaginationResult
from .reference import Reference, getQueryReference, getUpdatingReference


router = APIRouter(prefix = '/context', tags = ['context'])

class Context(BaseModel):
    ID: int
    name: str
    type: str
    host: str

class Unit(BaseModel):
    name: str
    type: str
    subunits: list['Unit'] = []
    references: list[Reference] = []
    
class ContextDetail(Context):
    unit: Unit | None = None
    references: list[Reference] = []

class ViewResult(BaseModel):
    pagination: PaginationResult
    items: list[Context] = []

class DeleteOption(BaseModel):
    itemIDs: list[int] = []

class RegistrationOption(BaseModel):
    fileType: str
    metadata: list[MetadataEntry]

class RegistrationResult(BaseModel):
    message: str = ''
    contextID: int

class UpdateOption(BaseModel):
    ID: int
    metadata: list[MetadataEntry]
    references: list[Reference] = []

@router.get('/view')
async def view(request: Request, pageIndex: int = 1, pageSize: int = 100, 
               filter: str = '', catalog: CatalogRequest = Depends(catalogParameters)) -> ViewResult:
    config = request.state.context.config()
    
    service = ContextQuery(config)
    result = service.view(catalog.filters, PaginationOption(pageIndex - 1, pageSize),
                          catalog=catalog.options)
    
    contexts = [Context(ID = ID, name = name, type = contextType, host = host) 
                for ID, name, contextType, host in 
                    zip(result.IDs, result.names, result.types, result.hosts)]
    pagination = PaginationResult(pageCount = result.pagination.pageCount, 
                                  pageIndex = result.pagination.pageIndex + 1, 
                                  itemCount = result.pagination.itemCount, 
                                  start = result.pagination.start, 
                                  stop = result.pagination.stop)
    return ViewResult(pagination = pagination, items = contexts) 

class FacetResult(BaseModel):
    hosts: list[str]
    types: list[str]


@router.get('/facets')
async def facets(request: Request) -> FacetResult:
    result = ContextQuery(request.state.context.config()).facets()
    return FacetResult(hosts=result.hosts, types=result.types)


def assembleUnit(unit: UnitView) -> Unit:
    return Unit(name = unit.name, type = unit.unitType, 
                subunits = [assembleUnit(X) for X in unit.subunits], 
                references = [getQueryReference(X) for X in unit.references])

@router.get('/detail/{ID}')
async def viewDetail(request: Request, ID: int) -> ContextDetail:
    config = request.state.context.config()
    
    service = ContextQuery(config)
    if not service.exists(ID):
        raise HTTPException(status_code = 404)
    
    return contextDetail(service.viewDetail(ID))


def contextDetail(result) -> ContextDetail:
    return ContextDetail(ID = result.ID, name = result.name, 
                         type = result.contextType, host = result.host, 
                         unit = None if result.unit is None 
                                else assembleUnit(result.unit), 
                         references = [getQueryReference(X) 
                                       for X in result.references])

@router.post("/delete")
async def delete(request: Request, data: DeleteOption):
    context = request.state.context
    if not context.allowCommand():
        raise HTTPException(status_code = 401)
    service = ContextCommand(context.config())
    with relationshipBatch(service.config, eager=True):
        return [service.remove(ID) for ID in data.itemIDs]

@router.get('/specs/file')
async def fileSpecs(request: Request) -> FileSpecification:
    config = request.state.context.config()
    service = ContextFileRegistration(config)
    return getFileSpecs(service)

@router.get('/specs/metadata/{fileType}')
async def metadataSpecs(request: Request, fileType: str) \
                       -> list[MetadataSpecification]:
    config = request.state.context.config()
    service = ContextFileRegistration(config)
    return getRegistrationMetadataSpecs(service, fileType)

@router.get('/templates/{fileType}')
async def templates(request: Request, fileType: str) -> list[TemplateFile]:
    context = request.state.context
    service = ContextFileRegistration(context.config())
    return getFileTemplates(service, fileType)

@router.post('/register')
async def register(request: Request, data: Json[RegistrationOption], 
                   files: list[UploadFile] = []) -> RegistrationResult:
    context = request.state.context
    if not context.allowCommand():
        raise HTTPException(status_code = 401)
    service = ContextFileRegistration(context.config())
    
    metadata = parseMetadata(service, data.fileType, data.metadata)
    
    fileType = data.fileType
    tempFilenameList = await parseUploadedFiles(service, fileType, files)
    if len(tempFilenameList) != len(files):
        _ = Translation(context.currentLocale()).getTranslator()
        return RegistrationResult(message = 
                                  _('An error occurs when processing '
                                    'the uploaded files'))
    
    with relationshipBatch(service.config, eager=True):
        result = service.registerFileCombination(
            fileType, tempFilenameList, metadata)
    
    removeTempFiles(tempFilenameList)
    
    if not result.successful:
        return RegistrationResult(message = result.message, contextID = 0)
    else:
        return RegistrationResult(contextID = result.ID)

@router.get('/specs/update/{ID}')
async def updatingMetadataSpecs(request: Request, ID: int) \
                               -> list[MetadataSpecification]:
    config = request.state.context.config()
    service = ContextCommand(config)
    return getUpdatingMetadataSpecs(service, ID)

@router.post("/update")
async def update(request: Request, data: UpdateOption):
    context = request.state.context
    if not context.allowCommand():
        raise HTTPException(status_code = 401)
    
    service = ContextCommand(context.config())
    metadata = {entry.ID: entry.value for entry in data.metadata}
    references = [getUpdatingReference(X) for X in data.references]
    with relationshipBatch(service.config, eager=True):
        result = service.update(data.ID, metadata, references = references)

        if not result.successful:
            return RegistrationResult(message = result.message, contextID = 0)
        else:
            return RegistrationResult(contextID = data.ID)
