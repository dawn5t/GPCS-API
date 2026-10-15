#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Created on Mon Jan 26 11:32:37 2026
@author: Tz Wang <wangtianze23@mails.ucas.ac.cn>
"""

from fastapi import APIRouter, Request, HTTPException, UploadFile
from application.maintenance.RelationshipBatch import relationshipBatch
from pydantic import BaseModel, Json
from application.query.Method import MethodQuery
from application.query.Filter import QueryFilter
from application.query.Pagination import PaginationOption
from application.registration.Method import \
    MethodRegistration, MethodFileRegistration
from application.command.Method import \
    MethodCommand, OperatingStep as OperatingStepModel
from .file import \
    FileSpecification, TemplateFile, \
    getFileSpecs, getFileTemplates, parseUploadedFiles, removeTempFiles
from .filter import FilterParser
from .relationship_write import runRelationshipWrite
from .localization import Translation
from .metadata import \
    MetadataEntry, MetadataSpecification, getRegistrationMetadataSpecs, \
    getUpdatingMetadataSpecs, parseMetadata
from .pagination import PaginationResult
from .reference import Reference, getQueryReference, getUpdatingReference


router = APIRouter(prefix = '/method', tags = ['method'])

class OperatingStep(BaseModel):
    name: str
    description: str

class Method(BaseModel):
    ID: int
    name: str
    date: str
    author: str

class MethodDetail(BaseModel):
    ID: int
    name: str
    date: str
    author: str
    operations: list[OperatingStep] = []
    references: list[Reference] = []

class ViewResult(BaseModel):
    pagination: PaginationResult
    items: list[Method] = []

class DeleteOption(BaseModel):
    itemIDs: list[int] = []

class MethodRegistrationOption(BaseModel):
    fileType: str
    metadata: list[MetadataEntry]
    operations: list[OperatingStep] = []

class RegistrationResult(BaseModel):
    message: str = ''
    methodID: int

class UpdateOption(BaseModel):
    ID: int
    metadata: list[MetadataEntry]
    operations: list[OperatingStep] = []
    references: list[Reference] = []

@router.get('/view')
async def view(request: Request, pageIndex: int = 1, pageSize: int = 100, 
               filter: str = '') -> ViewResult:
    config = request.state.context.config()
    
    service = MethodQuery(config)
    filters = [QueryFilter(X.name, X.operator, X.value) 
               for X in FilterParser.parseString(filter)]
    result = service.view(filters, PaginationOption(pageIndex - 1, pageSize))
    
    methods = [Method(ID = ID, name = name, date = date, author = author) 
               for ID, name, date, author in 
                   zip(result.IDs, result.names, result.dates, result.authors)]
    pagination = PaginationResult(pageCount = result.pagination.pageCount, 
                                  pageIndex = result.pagination.pageIndex + 1, 
                                  itemCount = result.pagination.itemCount, 
                                  start = result.pagination.start, 
                                  stop = result.pagination.stop)
    return ViewResult(pagination = pagination, items = methods)  

@router.get('/detail/{ID}')
async def viewDetail(request: Request, ID: int) -> MethodDetail:
    config = request.state.context.config()
    
    service = MethodQuery(config)
    if not service.exists(ID):
        raise HTTPException(status_code = 404)
    
    result = service.viewDetail(ID)
    operations = [OperatingStep(name = X.name, description = X.description) 
                  for X in result.operations]
    references = [getQueryReference(X) for X in result.references]
    return MethodDetail(ID = result.ID, name = result.name, 
                        date = result.date, author = result.author, 
                        operations = operations, references = references)

@router.post("/delete")
async def delete(request: Request, data: DeleteOption):
    context = request.state.context
    if not context.allowCommand():
        raise HTTPException(status_code = 401)
    service = MethodCommand(context.config())
    with relationshipBatch(service.config, eager=True):
        return [service.remove(ID) for ID in data.itemIDs]

@router.get('/specs/file')
async def fileSpecs(request: Request) -> FileSpecification:
    config = request.state.context.config()
    service = MethodFileRegistration(config)
    return getFileSpecs(service, allowInput = True)

@router.get('/specs/metadata/{fileType}')
async def metadataSpecs(request: Request, fileType: str) \
                       -> list[MetadataSpecification]:
    config = request.state.context.config()
    if fileType == 'INPUT':
        service = MethodRegistration(config)
    else:
        service = MethodFileRegistration(config)
    return getRegistrationMetadataSpecs(service, fileType)

@router.get('/templates/{fileType}')
async def templates(request: Request, fileType: str) -> list[TemplateFile]:
    if fileType == 'INPUT':
        return []
    
    context = request.state.context
    service = MethodFileRegistration(context.config())
    return getFileTemplates(service, fileType)

@router.post('/register')
async def register(request: Request, data: Json[MethodRegistrationOption], 
                   files: list[UploadFile] = []) -> RegistrationResult:
    context = request.state.context
    if not context.allowCommand():
        raise HTTPException(status_code = 401)
    
    fileType = data.fileType
    if fileType == 'INPUT':
        service = MethodRegistration(context.config())
    else:
        service = MethodFileRegistration(context.config())
    
    metadata = parseMetadata(service, data.fileType, data.metadata)
    
    if fileType == 'INPUT':
        result = \
            runRelationshipWrite(service.config,
                                   service.registerOperations, metadata,
                                       stepNames = 
                                       [X.name for X in data.operations], 
                                       stepDescriptions = 
                                       [X.description 
                                        for X in data.operations])
    else:
        tempFilenameList = await parseUploadedFiles(service, fileType, files)
        if len(tempFilenameList) != len(files):
            _ = Translation(context.currentLocale()).getTranslator()
            return RegistrationResult(message = 
                                      _('An error occurs when processing '
                                        'the uploaded files'))
        result = runRelationshipWrite(
            service.config, service.registerFileCombination,
            fileType, tempFilenameList, metadata)
        removeTempFiles(tempFilenameList)
    
    if not result.successful:
        return RegistrationResult(message = result.message, methodID = 0)
    else:
        return RegistrationResult(methodID = result.ID)

@router.get('/specs/update/{ID}')
async def updatingMetadataSpecs(request: Request, ID: int) \
                               -> list[MetadataSpecification]:
    config = request.state.context.config()
    service = MethodCommand(config)
    return getUpdatingMetadataSpecs(service, ID)

@router.post("/update")
async def update(request: Request, data: UpdateOption):
    context = request.state.context
    if not context.allowCommand():
        raise HTTPException(status_code = 401)
    
    service = MethodCommand(context.config())
    metadata = {entry.ID: entry.value for entry in data.metadata}
    operations = [OperatingStepModel(name = X.name,description = X.description)
                  for X in data.operations]
    references = [getUpdatingReference(X) for X in data.references]
    with relationshipBatch(service.config, eager=True):
        result = service.update(data.ID, metadata, references = references,
                                operations = operations)

        if not result.successful:
            return RegistrationResult(message = result.message, methodID = 0)
        else:
            return RegistrationResult(methodID = data.ID)
