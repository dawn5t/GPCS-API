#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Created on Fri Sep 19 20:43:37 2025
@author: Tz Wang <wangtianze23@mails.ucas.ac.cn>
"""

from fastapi import APIRouter, Request, HTTPException, UploadFile, Depends
from .catalog import CatalogRequest, catalogParameters
from application.maintenance.RelationshipBatch import relationshipBatch
from pydantic import BaseModel, Json, Field
from storage.originals import OriginalFileError
from workflows.part_registration import registerPartFiles
from application.query.Filter import QueryFilter
from application.query.Pagination import PaginationOption
from application.query.Part import PartQuery
from infrastructure.file.Annotations import UnsupportedSequenceData
from application.query.StrengthDisplay import StrengthDisplayPreferences
from application.registration.Part import PartRegistration,PartFileRegistration
from application.command.Part import PartCommand
from .file import \
    FileSpecification, TemplateFile, \
    getFileSpecs, getFileTemplates, parseUploadedFiles, removeTempFiles
from .filter import FilterParser
from .localization import Translation
from .part_property import (PartProperty, StrengthSummary, StrengthDisplayDefault,
                            strengthData as _strengthData)
from .metadata import \
    MetadataEntry, MetadataSpecification, getRegistrationMetadataSpecs, \
    getUpdatingMetadataSpecs, parseMetadata
from .pagination import PaginationResult
from .reference import Reference, getQueryReference, getUpdatingReference


router = APIRouter(prefix = '/part', tags = ['part'])

class Part(BaseModel):
    ID: int
    functionality: str
    name: str
    sequence: str
    strengthSummary: StrengthSummary | None = None

class PartRegion(BaseModel):
    start: int
    stop: int
    annotation: str

class PartDetail(Part):
    strengthDisplayDefault: StrengthDisplayDefault = Field(default_factory=StrengthDisplayDefault)
    note: str = ''
    startSite: int | None = None
    insertStart: int = 0
    insertStop: int | None = None
    regions: list[PartRegion] = []
    properties: dict[str, list[PartProperty]] = {}
    references: list[Reference] = []
    features: list[dict] = []
    featureCoordinateSystem: str = 'zero-based-half-open'
    sourceFiles: list[dict] = []

class PartProperties(BaseModel):
    names: list[str] = []

class ViewResult(BaseModel):
    pagination: PaginationResult = PaginationResult()
    items: list[Part] = []

class DeleteOption(BaseModel):
    itemIDs: list[int] = []

class RegistrationOption(BaseModel):
    fileType: str
    metadata: list[MetadataEntry]

class RegistrationResult(BaseModel):
    message: str = ''
    partID: int = 0

class UpdateOption(BaseModel):
    ID: int
    metadata: list[MetadataEntry]
    references: list[Reference] = []

@router.get('/view')
async def view(request: Request, pageIndex: int = 1, pageSize: int = 100,
               filter: str = '', propertyFilter: str = '',
               catalog: CatalogRequest = Depends(catalogParameters)) -> ViewResult:
    config = request.state.context.config()

    service = PartQuery(config)
    basicFilters = catalog.filters
    propertyFilters = [QueryFilter(X.name, X.operator, X.value)
                       for X in FilterParser.parseString(propertyFilter)]
    try:
        if len(propertyFilters) > 0:
            result = service.viewByProperty(propertyFilters, basicFilters,
                                            PaginationOption(pageIndex - 1,
                                                             pageSize), catalog=catalog.options)
        else:
            result = service.view(basicFilters,
                                  PaginationOption(pageIndex - 1, pageSize), catalog=catalog.options)
    except UnsupportedSequenceData as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    if not result.successful:
        return ViewResult()

    preferences = (StrengthDisplayPreferences(config.staticResource.staticPath)
                   if result.IDs else None)
    parts = [Part(ID = ID, functionality = functionality,
                  name = name, sequence = sequence,
                  strengthSummary = _strengthData(config, strength, preferences)[2])
             for ID, functionality, name, sequence, strength in
                 zip(result.IDs, result.functionalities, result.names,
                     result.sequences, result.propertyDetails)]
    pagination = PaginationResult(pageCount = result.pagination.pageCount,
                                  pageIndex = result.pagination.pageIndex + 1,
                                  itemCount = result.pagination.itemCount,
                                  start = result.pagination.start,
                                  stop = result.pagination.stop)
    return ViewResult(pagination = pagination, items = parts)

@router.get('/detail/{ID}')
async def viewDetail(request: Request, ID: int) -> PartDetail:
    config = request.state.context.config()

    service = PartQuery(config)
    if not service.exists(ID):
        raise HTTPException(status_code = 404)

    try:
        result = service.viewDetail(ID)
    except UnsupportedSequenceData as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    return partDetail(config, result)


def partDetail(config, result, preferences=None) -> PartDetail:
    properties, strengthDisplayDefault, strengthSummary = _strengthData(config, result, preferences)
    regions = [PartRegion(start = X.start, stop = X.stop, 
                          annotation = X.annotation) 
               for X in result.sequence.regions]
    references = [getQueryReference(X) for X in result.references]
    return PartDetail(ID = result.ID, functionality = result.functionality, 
                      name = result.name, note = result.note, 
                      sequence = result.sequence.sequence, 
                      startSite = result.sequence.start, 
                      insertStart = result.sequence.insertStart, 
                      insertStop = result.sequence.insertStop, 
                      regions = regions, properties = properties, 
                      references = references,
                      strengthDisplayDefault=strengthDisplayDefault,
                      strengthSummary=strengthSummary,
                      features=result.sequence.features,
                      featureCoordinateSystem=result.sequence.featureCoordinateSystem,
                      sourceFiles=result.sequence.sourceFiles)

@router.get('/viewProperties/{ID}')
async def viewProperties(request: Request, ID: int) -> PartProperties:
    config = request.state.context.config()
    
    service = PartQuery(config)
    if not service.exists(ID):
        raise HTTPException(status_code = 404)
    
    propertyNames = service.viewProperties(ID)
    return PartProperties(names = propertyNames)

@router.post("/delete")
async def delete(request: Request, data: DeleteOption):
    context = request.state.context
    if not context.allowCommand():
        raise HTTPException(status_code = 401)
    service = PartCommand(context.config())
    with relationshipBatch(service.config, eager=True):
        return [service.remove(ID) for ID in data.itemIDs]

@router.get('/specs/file')
async def fileSpecs(request: Request) -> FileSpecification:
    config = request.state.context.config()
    service = PartFileRegistration(config)
    return getFileSpecs(service, allowInput = True)

@router.get('/specs/metadata/{fileType}')
async def metadataSpecs(request: Request, fileType: str) \
                       -> list[MetadataSpecification]:
    config = request.state.context.config()
    if fileType == 'INPUT':
        service = PartRegistration(config)
    else:
        service = PartFileRegistration(config)
    return getRegistrationMetadataSpecs(service, fileType)

@router.get('/templates/{fileType}')
async def templates(request: Request, fileType: str) -> list[TemplateFile]:
    if fileType == 'INPUT':
        return []
    
    context = request.state.context
    service = PartFileRegistration(context.config())
    return getFileTemplates(service, fileType)

@router.post('/register')
async def register(request: Request, data: Json[RegistrationOption], 
                   files: list[UploadFile] = []) -> RegistrationResult:
    context = request.state.context
    if not context.allowCommand():
        raise HTTPException(status_code = 401)
    
    fileType = data.fileType
    if fileType == 'INPUT':
        service = PartRegistration(context.config())
    else:
        service = PartFileRegistration(context.config())
    
    metadata = parseMetadata(service, data.fileType, data.metadata)
    
    if fileType == 'INPUT':
        with relationshipBatch(service.config, eager=True):
            result = service.register(metadata)
    else:
        tempFilenameList = await parseUploadedFiles(service, fileType, files)
        if len(tempFilenameList) != len(files):
            _ = Translation(context.currentLocale()).getTranslator()
            return RegistrationResult(message = 
                                      _('An error occurs when processing '
                                        'the uploaded files'))
        try:
            result = registerPartFiles(
                service, fileType, tempFilenameList, metadata, files[0].filename,
                originalRoot=context.originalFilesRoot())
        except OriginalFileError as error:
            raise HTTPException(status_code=503, detail='Original file could not be preserved.') from error
        finally:
            removeTempFiles(tempFilenameList)
    
    if not result.successful:
        return RegistrationResult(message = result.message, partID = 0)
    else:
        return RegistrationResult(partID = result.ID)

@router.get('/specs/update/{ID}')
async def updatingMetadataSpecs(request: Request, ID: int) \
                               -> list[MetadataSpecification]:
    config = request.state.context.config()
    service = PartCommand(config)
    return getUpdatingMetadataSpecs(service, ID)

@router.post("/update")
async def update(request: Request, data: UpdateOption):
    context = request.state.context
    if not context.allowCommand():
        raise HTTPException(status_code = 401)
    
    service = PartCommand(context.config())
    metadata = {entry.ID: entry.value for entry in data.metadata}
    references = [getUpdatingReference(X) for X in data.references]
    with relationshipBatch(service.config, eager=True):
        result = service.update(data.ID, metadata, references = references)

        if not result.successful:
            return RegistrationResult(message = result.message, partID = 0)
        else:
            return RegistrationResult(partID = data.ID)
