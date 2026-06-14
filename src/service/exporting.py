#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Created on Fri Jun 12 17:22:52 2026
@author: Tz Wang <wangtianze23@mails.ucas.ac.cn>
"""

from fastapi import APIRouter, Request, HTTPException
from pydantic import BaseModel
from application.query.Part import PartQuery
from external.SBOL import SbolBuilder
from .localization import Translation


router = APIRouter(prefix = '/export', tags = ['export'])

class ExportFormat:
    XML = 'xml'
    TURTLE = 'turtle'
    NTRIPLES = 'ntriples'

class ExportOptions(BaseModel):
    formats: list[str]
    contentTypes: dict[str, str]

class ExportRequest(BaseModel):
    IDs: list[int]
    format: str = ''

class ExportingResult(BaseModel):
    message: str = ''
    contentType: str = ''
    content: str = ''

FileContentTypeMap = {
    ExportFormat.XML: 'application/rdf+xml',
    ExportFormat.TURTLE: 'text/turtle',
    ExportFormat.NTRIPLES: 'application/n-triples',
}

FileSuffixMap = {
    ExportFormat.XML: '.xml', 
    ExportFormat.TURTLE: '.ttl', 
    ExportFormat.NTRIPLES: '.nt'
}

@router.post('/part')
async def exportParts(request: Request, 
                      data: ExportRequest) -> ExportingResult:
    context = request.state.context
    _ = Translation(context.currentLocale()).getTranslator()
    
    if len(data.IDs) == 0:
        raise HTTPException(status_code = 400, detail = 'Part ID not provided')
    
    formatName = data.format.lower()
    if formatName not in \
       (ExportFormat.XML, ExportFormat.TURTLE, ExportFormat.NTRIPLES):
        raise HTTPException(status_code = 400, 
                            detail = 
                            'Unsupported format: {}'.format(formatName))
    
    namespace = context.exportingNamespace()
    builder = SbolBuilder(namespace)
    service = PartQuery(context.config())
    for ID in data.IDs:
        if not service.exists(ID):
            return ExportingResult(message = 
                                   'Part of ID {} not found'.format(ID))
        part = service.viewDetail(ID)
        
        if part.sequence is not None:
            sequence = str(part.sequence.sequence)
        else:
            sequence = ''
        
        regions_list = None
        if part.sequence:
            sequence = str(part.sequence.sequence)
            if part.sequence.regions is not None:
                regions_list = [{'start': X.start, 'stop': X.stop, 
                                 'annotation': X.annotation} 
                                for X in part.sequence.regions]
        
        builder.addPart(part.ID, part.name, part.functionality,
                        sequence = sequence, note = part.note,
                        regions = regions_list)
    
    return ExportingResult(contentType = FileContentTypeMap[formatName],
                           content = builder.export(formatName))

@router.get('/options')
async def options() -> ExportOptions:
    """
    Get available SBOL export format options and configuration.
    
    Returns
    -------
    ExportOptions
        An ExportOptions object holding the available options for exporting.
    """
    return ExportOptions(formats = [ExportFormat.XML, ExportFormat.TURTLE, 
                                    ExportFormat.NTRIPLES],
                         contentTypes = {
                             ExportFormat.XML: 'application/rdf+xml',
                             ExportFormat.TURTLE: 'text/turtle',
                             ExportFormat.NTRIPLES: 'application/n-triples'
                         })
