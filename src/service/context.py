#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Created on Sat Sep 20 16:39:33 2025
@author: Tz Wang <wangtianze23@mails.ucas.ac.cn>
"""

import os
import tempfile
from fastapi import APIRouter, Request, HTTPException, UploadFile
from pydantic import BaseModel, Json
from application.query.Context import ContextQuery, UnitView
from application.query.Filter import QueryFilter
from application.query.Pagination import PaginationOption
from application.registration.Context import ContextFileRegistration
from .filter import FilterParser
from .localization import Translation
from .metadata import MetadataEntry, MetadataSpecification
from .pagination import PaginationResult
from .reference import Reference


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

class FileFormat(BaseModel):
    name: str
    defaultSuffixes: list[str]

class ContextFileSpecification(BaseModel):
    fileFormats: list[FileFormat]

class TemplateFile(BaseModel):
    fileName: str
    description: str

class RegistrationOption(BaseModel):
    fileType: str
    metadata: list[MetadataEntry]

class RegistrationResult(BaseModel):
    message: str
    contextID: int

@router.get('/view')
async def view(request: Request, pageIndex: int = 1, pageSize: int = 100, 
               filter: str = '') -> ViewResult:
    config = request.state.context.config()
    
    service = ContextQuery(config)
    filters = [QueryFilter(X.name, X.operator, X.value) 
               for X in FilterParser.parseString(filter)]
    result = service.view(filters, PaginationOption(pageIndex - 1, pageSize))
    
    contexts = [Context(ID = ID, name = name, type = contextType, host = host) 
                for ID, name, contextType, host in 
                    zip(result.IDs, result.names, result.types, result.hosts)]
    pagination = PaginationResult(pageCount = result.pagination.pageCount, 
                                  pageIndex = result.pagination.pageIndex + 1, 
                                  itemCount = result.pagination.itemCount, 
                                  start = result.pagination.start, 
                                  stop = result.pagination.stop)
    return ViewResult(pagination = pagination, items = contexts) 

def assembleUnit(unit: UnitView) -> Unit:
    return Unit(name = unit.name, type = unit.unitType, 
                subunits = [assembleUnit(X) for X in unit.subunits], 
                references = [Reference(type = X.referenceType, 
                                        ID = X.ID, namespace = X.namespace, 
                                        link = X.link) 
                              for X in unit.references])

@router.get('/detail/{ID}')
async def viewDetail(request: Request, ID: int) -> ContextDetail:
    config = request.state.context.config()
    
    service = ContextQuery(config)
    result = service.viewDetail(ID)
    return ContextDetail(ID = result.ID, name = result.name, 
                         type = result.contextType, host = result.host, 
                         unit = None if result.unit is None 
                                else assembleUnit(result.unit), 
                         references = [Reference(type = X.referenceType, 
                                                 ID = X.ID, 
                                                 namespace = X.namespace, 
                                                 link = X.link) 
                                       for X in result.references])

@router.post("/delete")
async def delete(request: Request, data: DeleteOption):
    context = request.state.context
    if not context.allowCommand():
        raise HTTPException(status_code = 401)
    service = ContextFileRegistration(context.config())
    return [service.remove(ID) for ID in data.itemIDs]

@router.get('/specs/file')
async def fileSpecs(request: Request) -> ContextFileSpecification:
    config = request.state.context.config()
    service = ContextFileRegistration(config)
    fileFormats = service.availableFormat()
    suffixes = [service.defaultSuffixes(X) for X in fileFormats]
    return ContextFileSpecification(fileFormats = 
                                    [FileFormat(name = X, defaultSuffixes = Y)
                                     for X, Y in zip(fileFormats, suffixes)])

@router.get('/specs/metadata/{fileType}')
async def metadataSpecs(request: Request, fileType: str) \
                       -> list[MetadataSpecification]:
    config = request.state.context.config()
    service = ContextFileRegistration(config)
    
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
    service = ContextFileRegistration(context.config())
    defaultSuffixes = service.defaultSuffixes(fileType)
    if len(defaultSuffixes) > 0:
        fileSuffix = defaultSuffixes[0]
    else:
        fileSuffix = ''
    
    _ = Translation(context.currentLocale()).getTranslator()
    if fileType in ('Genbank', 'Snapgene'):
        return [TemplateFile(fileName = 'Replication' + fileSuffix, 
                             description = 
                             _('Sequence of a replication unit')), 
                TemplateFile(fileName = 'Transcription' + fileSuffix, 
                             description =
                             _('Sequence of a transcription unit')), 
                TemplateFile(fileName = 'Translation' + fileSuffix, 
                             description =
                             _('Sequence of a translation unit'))]
    return []

@router.post('/register')
async def register(request: Request, data: Json[RegistrationOption], 
                   files: list[UploadFile] = []) -> RegistrationResult:
    context = request.state.context
    if not context.allowCommand():
        raise HTTPException(status_code = 401)
    service = ContextFileRegistration(context.config())
    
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
    
    if not result.successful or len(result.IDs) == 0:
        return RegistrationResult(message = 
                                  'An error occurred during registration: {}'.\
                                  format(result.message), 
                                  contextID = 0)
    else:
        return RegistrationResult(message = 'Context successfully registered', 
                                  contextID = result.IDs[0])
