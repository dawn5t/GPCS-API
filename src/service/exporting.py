#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Created on Fri Jun 12 17:22:52 2026
@author: Tz Wang <wangtianze23@mails.ucas.ac.cn>
"""

from fastapi import APIRouter, Request, HTTPException
from pydantic import BaseModel
from application.query.Context import ContextQuery, UnitView
from application.query.Experiment import ExperimentQuery
from application.query.Method import MethodQuery
from application.query.Part import PartQuery
from external.SBOL import SbolBuilder
from .localization import Translation


router = APIRouter(prefix = '/export', tags = ['export'])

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

FileFormats = [
    'xml', 'turtle', 'ntriples'
]

FileContentTypeMap = {
    'xml': 'application/rdf+xml',
    'turtle': 'text/turtle',
    'ntriples': 'application/n-triples',
}

FileSuffixMap = {
    'xml': '.xml', 
    'turtle': '.ttl', 
    'ntriples': '.nt'
}

def parseContextUnit(unit: UnitView) -> dict[str, object]:
    return {'name': unit.name, 'type': unit.unitType, 
            'subunits': [] if unit.subunits is None 
                        else [parseContextUnit(X) for X in unit.subunits]}

@router.post('/context')
async def exportContexts(request: Request, 
                         data: ExportRequest) -> ExportingResult:
    context = request.state.context
    _ = Translation(context.currentLocale()).getTranslator()
    
    if len(data.IDs) == 0:
        raise HTTPException(status_code = 400, 
                            detail = _('Context ID not provided'))
    
    formatName = data.format.lower()
    if formatName not in FileFormats:
        raise HTTPException(status_code = 400, 
                            detail = 
                            _('Unsupported format: {}').format(formatName))
    
    namespace = context.exportingNamespace()
    builder = SbolBuilder(namespace)
    service = ContextQuery(context.config())
    for ID in data.IDs:
        if not service.exists(ID):
            return ExportingResult(message = 
                                   _('Context of ID {} not found').format(ID))
        contextView = service.viewDetail(ID)
        
        unit = contextView.unit
        if unit is not None:
            unit = parseContextUnit(contextView.unit)
        
        builder.addContext(ID, contextView.name, contextView.contextType,
                           contextView.host, unit = unit)
    
    return ExportingResult(contentType = FileContentTypeMap[formatName],
                           content = builder.export(formatName))

@router.post('/experiment')
async def exportExperiments(request: Request, 
                            data: ExportRequest) -> ExportingResult:
    context = request.state.context
    _ = Translation(context.currentLocale()).getTranslator()
    
    if len(data.IDs) == 0:
        raise HTTPException(status_code = 400, 
                            detail = _('Experiment ID not provided'))
    
    formatName = data.format.lower()
    if formatName not in FileFormats:
        raise HTTPException(status_code = 400, 
                            detail = 
                            _('Unsupported format: {}').format(formatName))
    
    namespace = context.exportingNamespace()
    builder = SbolBuilder(namespace)
    service = ExperimentQuery(context.config())
    
    for ID in data.IDs:
        if not service.exists(ID):
            return ExportingResult(message = 
                                   _('Experiment of ID {} not found').
                                     format(ID))
        experiment = service.viewDetail(ID)
        
        if experiment.globalEnvironment is not None:
            globalEnvironment = [{'name': X.name, 'value': X.value, 
                                  'unit': X.unit} 
                                 for X in experiment.globalEnvironment]
        else:
            globalEnvironment = []
        
        if experiment.records is not None:
            records = []
            for record in experiment.records:
                environment = globalEnvironment.copy()
                if record.environment is not None:
                    for condition in record.environment:
                        condition = {'name': condition.name, 
                                     'value': condition.value, 
                                     'unit': condition.unit}
                        matchedIndex = \
                            next(iter(i for i, X in enumerate(environment) 
                                      if X['name'] == condition['name']), None)
                        if matchedIndex is None:
                            environment.append(condition)
                        else:
                            environment[matchedIndex] = condition
                
                records.append({'ID': record.ID, 
                                'name': record.measure.name, 
                                'value': record.measure.value, 
                                'unit': record.measure.unit, 
                                'sampleID': record.sampleID, 
                                'contextID': record.contextID, 
                                'partIDs': record.partIDs, 
                                'environment': environment})
        else:
            records = None
        
        builder.addExperiment(ID, experiment.name, experiment.date, 
                              experiment.author, globalEnvironment, 
                              records, experiment.methodID)
    
    return ExportingResult(contentType = FileContentTypeMap[formatName],
                           content = builder.export(formatName))

@router.post('/method')
async def exportMethods(request: Request, 
                        data: ExportRequest) -> ExportingResult:
    context = request.state.context
    _ = Translation(context.currentLocale()).getTranslator()
    
    if len(data.IDs) == 0:
        raise HTTPException(status_code = 400, 
                            detail = _('Method ID not provided'))
    
    formatName = data.format.lower()
    if formatName not in FileFormats:
        raise HTTPException(status_code = 400, 
                            detail = 
                            _('Unsupported format: {}').format(formatName))
    
    namespace = context.exportingNamespace()
    builder = SbolBuilder(namespace)
    service = MethodQuery(context.config())
    for ID in data.IDs:
        if not service.exists(ID):
            return ExportingResult(message = 
                                   _('Method of ID {} not found').format(ID))
        method = service.viewDetail(ID)
        
        operatingSteps = method.operations
        if operatingSteps is not None:
            operatingSteps = [{'name': X.name, 'description': X.description} 
                              for X in method.operations]
        
        builder.addMethod(method.ID, method.name, method.date, method.author, 
                          operatingSteps)
    
    return ExportingResult(contentType = FileContentTypeMap[formatName],
                           content = builder.export(formatName))
        
@router.post('/part')
async def exportParts(request: Request, 
                      data: ExportRequest) -> ExportingResult:
    context = request.state.context
    _ = Translation(context.currentLocale()).getTranslator()
    
    if len(data.IDs) == 0:
        raise HTTPException(status_code = 400, 
                            detail = _('Part ID not provided'))
    
    formatName = data.format.lower()
    if formatName not in FileFormats:
        raise HTTPException(status_code = 400, 
                            detail = 
                            _('Unsupported format: {}').format(formatName))
    
    namespace = context.exportingNamespace()
    builder = SbolBuilder(namespace)
    service = PartQuery(context.config())
    for ID in data.IDs:
        if not service.exists(ID):
            return ExportingResult(message = 
                                   _('Part of ID {} not found').format(ID))
        part = service.viewDetail(ID)
        
        regions_list = None
        if part.sequence is not None:
            sequence = str(part.sequence.sequence)
            if part.sequence.regions is not None:
                regions_list = [{'start': X.start, 'stop': X.stop, 
                                 'annotation': X.annotation} 
                                for X in part.sequence.regions]
        else:
            sequence = ''
        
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
    return ExportOptions(formats = FileFormats, 
                         contentTypes = FileContentTypeMap)
