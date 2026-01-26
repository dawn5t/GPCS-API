#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Created on Mon Jan 26 11:32:37 2026
@author: Tz Wang <wangtianze23@mails.ucas.ac.cn>
"""

from fastapi import APIRouter, Request, HTTPException
from pydantic import BaseModel
from application.query.Method import MethodQuery
from application.query.Filter import QueryFilter
from application.query.Pagination import PaginationOption
from application.registration.Method import MethodRegistration
from .file import FileSpecification
from .filter import FilterParser
from .metadata import MetadataEntry, MetadataSpecification, getMetadataSpecs
from .pagination import PaginationResult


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

class ViewResult(BaseModel):
    pagination: PaginationResult
    items: list[Method] = []

class DeleteOption(BaseModel):
    itemIDs: list[int] = []

class MethodRegistrationOption(BaseModel):
    metadata: list[MetadataEntry]
    operations: list[OperatingStep] = []

class RegistrationResult(BaseModel):
    message: str
    methodID: int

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
    result = service.viewDetail(ID)
    operations = [OperatingStep(name = X.name, description = X.description) 
                  for X in result.operations]
    return MethodDetail(ID = result.ID, name = result.name, 
                        date = result.date, author = result.author, 
                        operations = operations)

@router.post("/delete")
async def delete(request: Request, data: DeleteOption):
    context = request.state.context
    if not context.allowCommand():
        raise HTTPException(status_code = 401)
    service = MethodRegistration(context.config())
    return [service.remove(ID) for ID in data.itemIDs]

@router.get('/specs/file')
async def fileSpecs(request: Request) -> FileSpecification:
    return FileSpecification(fileFormats = [None])

@router.get('/specs/metadata/')
async def metadataSpecs(request: Request) -> list[MetadataSpecification]:
    config = request.state.context.config()
    service = MethodRegistration(config)
    return getMetadataSpecs(service, '')

@router.post('/register')
async def register(request: Request, 
                   data: MethodRegistrationOption) -> RegistrationResult:
    context = request.state.context
    if not context.allowCommand():
        raise HTTPException(status_code = 401)
    service = MethodRegistration(context.config())
    
    metadata = {}
    for metadataEntry in service.metadata():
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
    
    result = \
        service.registerOperations(metadata, 
                                   stepNames = 
                                   [X.name for X in data.operations], 
                                   stepDescriptions = 
                                   [X.description for X in data.operations])
    
    if not result.successful:
        return RegistrationResult(message = 
                                  'An error occurred during registration: {}'.\
                                  format(result.message), 
                                  methodID = 0)
    else:
        return RegistrationResult(message = 'Method successfully registered', 
                                  methodID = result.ID)
