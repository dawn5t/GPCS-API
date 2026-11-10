#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Created on Mon May 25 12:21:18 2026
@author: Tz Wang <wangtianze23@mails.ucas.ac.cn>
"""

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel
from application.maintenance.RelationshipBatch import relationshipBatch
from application.registration.Context import ContextFileRegistration
from application.registration.Part import PartRegistration
from external.Database import IgemDatabase, LabDatabase
from external.DatabaseException import BaseDatabaseException
from .localization import Translation


router = APIRouter(prefix = '/import', tags = ['import'])

class ImportingResult(BaseModel):
    message: str = ''
    targetIDs: list[int | None] = []

@router.post('/part')
async def importParts(request: Request, source: str,
                      IDs: list[str]) -> ImportingResult:
    context = request.state.context
    if not context.allowCommand():
        raise HTTPException(status_code = 401)
    
    _ = Translation(context.currentLocale()).getTranslator()
    
    source = source.strip().lower()
    databaseConfig = context.externalDatabase(source)
    if source == 'igem':
        database = IgemDatabase(config = databaseConfig)
    elif source == 'labdatabase':
        database = LabDatabase(config = databaseConfig)
        database.setNamespace('part')
    else:
        return ImportingResult(message=_('External database "{}" is invalid'))
    
    try:
        parts = [database.getItem(X) for X in IDs]
    except BaseDatabaseException as e:
        return ImportingResult(message = 
                               _('An error occurred during importing parts '
                                 'from external database: {}').format(e))
    
    service = PartRegistration(context.config())
    
    results = []
    with relationshipBatch(service.config, eager=True):
        for part in parts:
            metadata = {X.name: X.value for X in part.properties}
            if len(part.references) > 0:
                reference = part.references[0]
                if reference.referenceType == 'Database':
                    metadata['referenceID'] = \
                        '{}:{}:{}'.format(database.name, reference.namespace,
                                          reference.ID)
                else:
                    metadata['referenceID'] = '{}/{}'.format(reference.namespace,
                                                             reference.ID)
        
            specification = service.metadataSpecification('INPUT')
            matchedMetadata = {}
            for name, value in metadata.items():
                entryID = next(iter(X.ID for X in specification
                                    if X.argumentName == name), None)
                if entryID is not None:
                    matchedMetadata[entryID] = value
        
            results.append(service.register(matchedMetadata))
    
    return ImportingResult(targetIDs = [X.ID if X.successful else None 
                                        for X in results])

@router.post('/context')
async def importContexts(request: Request, source: str, host: str,
                         IDs: list[str]) -> ImportingResult:
    context = request.state.context
    if not context.allowCommand():
        raise HTTPException(status_code = 401)
    
    _ = Translation(context.currentLocale()).getTranslator()
    
    source = source.strip().lower()
    databaseConfig = context.externalDatabase(source)
    if source == 'labdatabase':
        database = LabDatabase(config = databaseConfig)
        database.setNamespace('plasmid')
    else:
        return ImportingResult(message=_('External database "{}" is invalid'))
    
    try:
        contexts = [database.getItem(X) for X in IDs]
    except BaseDatabaseException as e:
        return ImportingResult(message = 
                               _('An error occurred during importing contexts '
                                 'from external database: {}').format(e))
    
    service = ContextFileRegistration(context.config())
    
    results = []
    with relationshipBatch(service.config, eager=True):
        for context in contexts:
            metadata = {X.name: X.value for X in context.properties}
            metadata['host'] = host
            if len(context.references) > 0:
                reference = context.references[0]
                if reference.referenceType == 'Database':
                    metadata['referenceID'] = \
                        '{}:{}:{}'.format(database.name, reference.namespace,
                                          reference.ID)
                else:
                    metadata['referenceID'] = '{}/{}'.format(reference.namespace,
                                                             reference.ID)
        
            fileFormat = metadata['fileformat']
            specification = service.metadataSpecification(fileFormat)
            matchedMetadata = {}
            for name, value in metadata.items():
                entryID = next(iter(X.ID for X in specification
                                    if X.argumentName == name), None)
                if entryID is not None:
                    matchedMetadata[entryID] = value
        
            results.append(service.registerFile(fileFormat, metadata['filename'],
                                                matchedMetadata))
    
    return ImportingResult(targetIDs = [X.ID if X.successful else None 
                                        for X in results])
