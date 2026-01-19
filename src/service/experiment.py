#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Created on Sat Sep 20 16:46:58 2025
@author: Tz Wang <wangtianze23@mails.ucas.ac.cn>
"""

import os
import tempfile
from fastapi import APIRouter, Request, HTTPException, UploadFile
from pydantic import BaseModel, Json
from application.query.Experiment import ExperimentQuery
from application.query.Filter import QueryFilter
from application.query.Pagination import PaginationOption
from application.registration.Experiment import ExperimentFileRegistration
from .filter import FilterParser
from .localization import Translation
from .measure import Measure
from .metadata import MetadataEntry, MetadataSpecification
from .pagination import PaginationResult
from .reference import Reference


router = APIRouter(prefix = '/experiment', tags = ['experiment'])

class Experiment(BaseModel):
    ID: int
    name: str
    date: str
    author: str
    recordCount: int

class ExperimentalOperation(BaseModel):
    name: str
    description: str

class ExperimentalMethod(BaseModel):
    name: str
    date: str
    author: str
    operations: list[ExperimentalOperation] = []

class ExperimentRecord(BaseModel):
    ID: str
    name: str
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
    method: ExperimentalMethod
    records: list[ExperimentRecord] = []
    references: list[Reference] = []

class ViewResult(BaseModel):
    pagination: PaginationResult
    items: list[Experiment] = []

class DeleteOption(BaseModel):
    itemIDs: list[int] = []

class FileFormat(BaseModel):
    name: str
    defaultSuffixes: list[str]

class ExperimentFileSpecification(BaseModel):
    fileFormats: list[FileFormat]

class TemplateFile(BaseModel):
    fileName: str
    description: str

class RegistrationOption(BaseModel):
    fileType: str
    metadata: list[MetadataEntry]

class RegistrationResult(BaseModel):
    message: str
    experimentID: int

@router.get('/view')
async def view(request: Request, pageIndex: int = 1, pageSize: int = 100, 
               filter: str = '') -> ViewResult:
    config = request.state.context.config()
    
    service = ExperimentQuery(config)
    filters = [QueryFilter(X.name, X.operator, X.value) 
               for X in FilterParser.parseString(filter)]
    result = service.view(filters, PaginationOption(pageIndex - 1, pageSize))
    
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
    result = service.viewDetail(ID)
    globalEnvironment = [Measure(name = X.name, value = X.value, unit = X.unit) 
                         for X in result.globalEnvironment]
    method = ExperimentalMethod(name = result.method.name, 
                                date = result.method.date, 
                                author = result.method.author, 
                                operations = 
                                [ExperimentalOperation(name = X.name, 
                                                       description = 
                                                       X.description) 
                                 for X in result.method.operations])
    records = [ExperimentRecord(ID = X.ID, name = X.name, 
                                value = X.value, unit = X.unit, 
                                sampleID = X.sampleID, 
                                contextID = X.contextID, partIDs = X.partIDs, 
                                environment = [Measure(name = Y.name, 
                                                       value = Y.value, 
                                                       unit = Y.unit) 
                                               for Y in X.environment]) 
               for X in result.records]
    references = [Reference(type = X.referenceType, ID = X.ID, 
                            namespace = X.namespace, link = X.link) 
                  for X in result.references]
    return ExperimentDetail(ID = result.ID, name = result.name, 
                            date = result.date, author = result.author, 
                            globalEnvironment = globalEnvironment, 
                            method = method, records = records, 
                            references = references)

@router.post("/delete")
async def delete(request: Request, data: DeleteOption):
    context = request.state.context
    if not context.allowCommand():
        raise HTTPException(status_code = 401)
    service = ExperimentFileRegistration(context.config())
    return [service.remove(ID) for ID in data.itemIDs]

@router.get('/specs/file')
async def fileSpecs(request: Request) -> ExperimentFileSpecification:
    config = request.state.context.config()
    service = ExperimentFileRegistration(config)
    fileFormats = service.availableFormat()
    suffixes = [service.defaultSuffixes(X) for X in fileFormats]
    return ExperimentFileSpecification(
                fileFormats = [FileFormat(name = X, defaultSuffixes = Y)
                               for X, Y in zip(fileFormats, suffixes)])

@router.get('/specs/metadata/{fileType}')
async def metadataSpecs(request: Request, fileType: str) \
                       -> list[MetadataSpecification]:
    config = request.state.context.config()
    service = ExperimentFileRegistration(config)
    
    specifications = []
    for entry in service.metadata(fileType):
        spec = MetadataSpecification(ID = entry.ID, name = entry.genericName, 
                                     type = entry.valueType.__name__, 
                                     mandatory = entry.mandatory, 
                                     default = entry.defaultValue)
        specifications.append(spec)        
    return specifications

@router.get('/templates/{fileType}')
async def templates(request: Request, fileType: str) -> list[TemplateFile]:
    context = request.state.context
    service = ExperimentFileRegistration(context.config())
    defaultSuffixes = service.defaultSuffixes(fileType)
    if len(defaultSuffixes) > 0:
        fileSuffix = defaultSuffixes[0]
    else:
        fileSuffix = ''
    
    _ = Translation(context.currentLocale()).getTranslator()
    if fileType in ('CSV', 'XTSV'):
        return [TemplateFile(fileName = 'OD+FLUO' + fileSuffix, 
                             description = 
                             _('Measurement of optical density and '
                               'fluorescent intensity'))]
    return []

@router.post('/register')
async def register(request: Request, data: Json[RegistrationOption], 
                   files: list[UploadFile] = []) -> RegistrationResult:
    context = request.state.context
    if not context.allowCommand():
        raise HTTPException(status_code = 401)
    service = ExperimentFileRegistration(context.config())
    
    fileType = data.fileType
    if fileType not in service.availableFormat():
        raise HTTPException(status_code = 400, detail = 'Invalid file type!')
    
    fileSuffixList = service.defaultSuffixes(fileType)
    if len(files) != len(fileSuffixList):
        raise HTTPException(status_code = 400, detail = 'Invalid file number!')
    for file in files:
        if file.size == 0:
            raise HTTPException(status_code = 400, 
                                detail = 'File {} has an invalid content!'.
                                         format(file.filename))
    
    metadata = {}
    for metadataEntry in service.metadata(fileType):
        value = next(iter(X.value for X in data.metadata 
                          if X.ID == metadataEntry.ID), None)
        if value is None:
            if metadataEntry.mandatory:
                raise HTTPException(status_code = 400, 
                                    detail = 'Missing meta-data "{}"!'.\
                                             format(metadataEntry.genericName))
            value = metadataEntry.defaultValue
        else:
            if metadataEntry.valueType == list and type(value) == str:
                value = [X.strip() for X in value.split('\n')]
            else:
                try:
                    value = metadataEntry.valueType(value)
                except (TypeError, ValueError):
                    value = metadataEntry.defaultValue
        
        metadata[metadataEntry.ID] = value
    
    tempFilenameList = []
    for file, suffix in zip(files, fileSuffixList):
        # Dump uploaded files into temporary files
        tempFilename = tempfile.mktemp(suffix = suffix)
        try:
            with open(tempFilename, 'wb') as tempFile:
                tempFile.write(await file.read())
                tempFilenameList.append(tempFilename)
                tempFile.close()
        except:
            # Dumping failed; clear all temporary files
            for tempFilename in tempFilenameList:
                os.remove(tempFilename)
            return RegistrationResult(message = 'An error occurs during '
                                                'file processing!')
    
    result = service.registerFiles(fileType, tempFilenameList, metadata)
    
    if not result.successful:
        return RegistrationResult(message = 
                                  'An error occurred during registration: {}'.\
                                  format(result.message), 
                                  experimentID = 0)
    else:
        return RegistrationResult(message = 'Experiment successfully registered', 
                                  experimentID = result.ID)
