#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Created on Wed Feb  4 11:22:59 2026
@author: Tz Wang <wangtianze23@mails.ucas.ac.cn>
"""

from fastapi import APIRouter, HTTPException, Request
from application.maintenance.RelationshipBatch import relationshipBatch
from pydantic import BaseModel
from application.calibration.Part import EnvironmentalCalibration
from application.query.Calibration import CalibrationQuery
from application.query.Filter import QueryFilter
from application.query.Pagination import PaginationOption
from .filter import FilterParser
from .pagination import PaginationResult


router = APIRouter(prefix = '/calibration', tags = ['calibration'])

class Calibration(BaseModel):
    ID: int
    name: str
    date: str
    author: str
    partIDs: list[int] = []

class CalibrationDetail(BaseModel):
    ID: int
    name: str
    date: str
    author: str
    partIDs: list[int] = []
    contextIDs: list[int] = []
    experimentIDs: list[int] = []

class ViewResult(BaseModel):
    pagination: PaginationResult
    items: list[Calibration] = []

class DeleteOption(BaseModel):
    itemIDs: list[int] = []

class CalibrationOption(BaseModel):
    partID: int
    experimentIDs: list[int]
    propertyName: str = ''
    referencePartID: int | None = None
    name: str = ''
    author: str = ''
    measureNames: list[str] | None = None

class CalibrationResult(BaseModel):
    message: str = ''
    calibrationID: int

@router.get('/view')
async def view(request: Request, pageIndex: int = 1, pageSize: int = 100, 
               filter: str = '') -> ViewResult:
    config = request.state.context.config()
    
    service = CalibrationQuery(config)
    filters = [QueryFilter(X.name, X.operator, X.value) 
               for X in FilterParser.parseString(filter)]
    result = service.view(filters, PaginationOption(pageIndex - 1, pageSize))
    
    calibrations = [Calibration(ID = ID, name = name, date = date, 
                                author = author, partIDs = partIDs) 
                    for ID, name, date, author, partIDs in 
                        zip(result.IDs, result.names, result.dates, 
                            result.authors, result.partIDs)]
    pagination = PaginationResult(pageCount = result.pagination.pageCount, 
                                  pageIndex = result.pagination.pageIndex + 1, 
                                  itemCount = result.pagination.itemCount, 
                                  start = result.pagination.start, 
                                  stop = result.pagination.stop)
    return ViewResult(pagination = pagination, items = calibrations)  

@router.get('/detail/{ID}')
async def viewDetail(request: Request, ID: int) -> CalibrationDetail:
    config = request.state.context.config()
    
    service = CalibrationQuery(config)
    if not service.exists(ID):
        raise HTTPException(status_code = 404)
    
    result = service.viewDetail(ID)
    return CalibrationDetail(ID = result.ID, name = result.name, 
                             date = result.date, author = result.author, 
                             partIDs = result.partIDs, 
                             contextIDs = result.contextIDs, 
                             experimentIDs = result.experimentIDs)

@router.post('/calibrate')
async def calibrate(request: Request, data: CalibrationOption):
    context = request.state.context
    if not context.allowCommand():
        raise HTTPException(status_code = 401)
    
    service = EnvironmentalCalibration(context.config())
    
    with relationshipBatch(service.config, eager=True):
        result = service.calibrate(data.partID, data.experimentIDs,
                                   referencePartID = data.referencePartID,
                                   name = data.name,
                                   author = data.author,
                                   propertyName = data.propertyName,
                                   measureNames = data.measureNames)

        if not result.successful:
            return CalibrationResult(message = result.message, calibrationID = 0)
        else:
            return CalibrationResult(calibrationID = result.ID)
