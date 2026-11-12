#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Created on Sat Sep 20 16:46:58 2025
@author: Tz Wang <wangtianze23@mails.ucas.ac.cn>
"""

from fastapi import APIRouter, Request, HTTPException, UploadFile, Depends
from .catalog import CatalogRequest, catalogParameters
from application.maintenance.RelationshipBatch import relationshipBatch
from pydantic import BaseModel, Json
from application.query.Experiment import ExperimentQuery
from application.query.Filter import QueryFilter
from application.query.Pagination import PaginationOption
from application.registration.Experiment import ExperimentFileRegistration
from application.command.Experiment import ExperimentCommand
from .file import \
    FileSpecification, TemplateFile, \
    getFileSpecs, getFileTemplates, parseUploadedFiles, removeTempFiles
from .filter import FilterParser
from .localization import Translation
from .measure import Measure
from .metadata import \
    MetadataEntry, MetadataSpecification, getRegistrationMetadataSpecs, \
    getUpdatingMetadataSpecs, parseMetadata
from .pagination import PaginationResult
from .reference import Reference, getQueryReference, getUpdatingReference


router = APIRouter(prefix = '/experiment', tags = ['experiment'])

class Experiment(BaseModel):
    ID: int
    name: str
    date: str
    author: str
    recordCount: int

class ExperimentRecord(BaseModel):
    ID: str
    name: str
    measure: Measure
    value: int | float | str
    unit: str
    sampleID: str
    contextID: int | None
    partIDs: list[int] = []
    environment: list[Measure] = []

class ExperimentDetail(BaseModel):
    ID: int
    name: str
    date: str
    author: str
    globalEnvironment: list[Measure] = []
    methodID: int | None
    records: list[ExperimentRecord] = []
    references: list[Reference] = []

class ExperimentMeasures(BaseModel):
    names: list[str] = []

class ViewResult(BaseModel):
    pagination: PaginationResult = PaginationResult()
    items: list[Experiment] = []

class DeleteOption(BaseModel):
    itemIDs: list[int] = []

class RegistrationOption(BaseModel):
    fileType: str
    metadata: list[MetadataEntry]

class RegistrationResult(BaseModel):
    message: str = ''
    experimentID: int

class UpdateOption(BaseModel):
    ID: int
    metadata: list[MetadataEntry]
    references: list[Reference] = []

@router.get('/view')
async def view(request: Request, pageIndex: int = 1, pageSize: int = 100, 
               filter: str = '', environmentFilter: str = '',
               catalog: CatalogRequest = Depends(catalogParameters)) -> ViewResult:
    config = request.state.context.config()
    
    service = ExperimentQuery(config)
    basicFilters = catalog.filters
    environmentFilters = [QueryFilter(X.name, X.operator, X.value) 
                          for X in FilterParser.parseString(environmentFilter)]
    if len(environmentFilters) > 0:
        result = service.viewByEnvironment(environmentFilters, basicFilters, 
                                           PaginationOption(pageIndex - 1, 
                                                            pageSize), catalog=catalog.options)
    else:
        result = service.view(basicFilters, 
                              PaginationOption(pageIndex - 1, pageSize), catalog=catalog.options)
    if not result.successful:
        return ViewResult()
    
    experiments = [Experiment(ID = ID, name = name, date = date, 
                              author = author, recordCount = recordCount) 
                   for ID, name, date, author, recordCount in 
                       zip(result.IDs, result.names, result.dates, 
                           result.authors, result.recordCounts)]
    pagination = PaginationResult(pageCount = result.pagination.pageCount, 
                                  pageIndex = result.pagination.pageIndex + 1, 
                                  itemCount = result.pagination.itemCount, 
                                  start = result.pagination.start, 
                                  stop = result.pagination.stop)
    return ViewResult(pagination = pagination, items = experiments)  

@router.get('/detail/{ID}')
async def viewDetail(request: Request, ID: int) -> ExperimentDetail:
    config = request.state.context.config()
    
    service = ExperimentQuery(config)
    if not service.exists(ID):
        raise HTTPException(status_code = 404)
    
    result = service.viewDetail(ID)
    globalEnvironment = [Measure.fromModel(X) 
                         for X in result.globalEnvironment]
    records = [ExperimentRecord(ID = X.ID, name = X.measure.name, 
                                measure = Measure.fromModel(X.measure), 
                                value = X.measure.value, unit = X.measure.unit,
                                sampleID = X.sampleID, 
                                contextID = X.contextID, partIDs = X.partIDs, 
                                environment = [Measure.fromModel(Y) 
                                               for Y in X.environment]) 
               for X in result.records]
    references = [getQueryReference(X) for X in result.references]
    return ExperimentDetail(ID = result.ID, name = result.name, 
                            date = result.date, author = result.author, 
                            globalEnvironment = globalEnvironment, 
                            methodID = result.methodID, records = records, 
                            references = references)

@router.get('/viewMeasures/{ID}')
async def viewMeasures(request: Request, ID: int) -> ExperimentMeasures:
    config = request.state.context.config()
    
    service = ExperimentQuery(config)
    measureNames = service.viewMeasures(ID)
    return ExperimentMeasures(names = measureNames)

@router.post("/delete")
async def delete(request: Request, data: DeleteOption):
    context = request.state.context
    if not context.allowCommand():
        raise HTTPException(status_code = 401)
    service = ExperimentCommand(context.config())
    with relationshipBatch(service.config, eager=True):
        return [service.remove(ID) for ID in data.itemIDs]

@router.get('/specs/file')
async def fileSpecs(request: Request) -> FileSpecification:
    config = request.state.context.config()
    service = ExperimentFileRegistration(config)
    return getFileSpecs(service)

@router.get('/specs/metadata/{fileType}')
async def metadataSpecs(request: Request, fileType: str) \
                       -> list[MetadataSpecification]:
    config = request.state.context.config()
    service = ExperimentFileRegistration(config)
    return getRegistrationMetadataSpecs(service, fileType)

@router.get('/templates/{fileType}')
async def templates(request: Request, fileType: str) -> list[TemplateFile]:
    context = request.state.context
    service = ExperimentFileRegistration(context.config())
    return getFileTemplates(service, fileType)

@router.post('/register')
async def register(request: Request, data: Json[RegistrationOption], 
                   files: list[UploadFile] = []) -> RegistrationResult:
    context = request.state.context
    if not context.allowCommand():
        raise HTTPException(status_code = 401)
    service = ExperimentFileRegistration(context.config())
    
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
        return RegistrationResult(message = result.message, experimentID = 0)
    else:
        return RegistrationResult(experimentID = result.ID)

@router.get('/specs/update/{ID}')
async def updatingMetadataSpecs(request: Request, ID: int) \
                               -> list[MetadataSpecification]:
    config = request.state.context.config()
    service = ExperimentCommand(config)
    return getUpdatingMetadataSpecs(service, ID)

@router.post("/update")
async def update(request: Request, data: UpdateOption):
    context = request.state.context
    if not context.allowCommand():
        raise HTTPException(status_code = 401)
    
    service = ExperimentCommand(context.config())
    metadata = {entry.ID: entry.value for entry in data.metadata}
    references = [getUpdatingReference(X) for X in data.references]
    with relationshipBatch(service.config, eager=True):
        result = service.update(data.ID, metadata, references = references)

        if not result.successful:
            return RegistrationResult(message = result.message, experimentID = 0)
        else:
            return RegistrationResult(experimentID = data.ID)
