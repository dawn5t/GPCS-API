#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Created on Wed Feb  4 11:22:59 2026
@author: Tz Wang <wangtianze23@mails.ucas.ac.cn>
"""

from fastapi import APIRouter, Request
from pydantic import BaseModel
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
    result = service.viewDetail(ID)
    return CalibrationDetail(ID = result.ID, name = result.name, 
                             date = result.date, author = result.author, 
                             partIDs = result.partIDs, 
                             contextIDs = result.contextIDs, 
                             experimentIDs = result.experimentIDs)
