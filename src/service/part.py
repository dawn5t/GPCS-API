#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Created on Fri Sep 19 20:43:37 2025
@author: Tz Wang <wangtianze23@mails.ucas.ac.cn>
"""

from fastapi import APIRouter, Request, HTTPException, UploadFile
from application.maintenance.RelationshipBatch import relationshipBatch
from pydantic import BaseModel, Json, Field
import logging
from math import isfinite
from storage.originals import OriginalFileStore, OriginalFileError
from application.query.Filter import QueryFilter
from application.query.Pagination import PaginationOption
from application.query.Part import PartQuery
from application.query.StrengthDisplay import measurementIdentity, resolveStrengthDisplayDefault
from typing import Literal
from application.registration.Part import PartRegistration,PartFileRegistration
from application.command.Part import PartCommand
from .file import \
    FileSpecification, TemplateFile, \
    getFileSpecs, getFileTemplates, parseUploadedFiles, removeTempFiles
from .filter import FilterParser
from .relationship_write import runRelationshipWrite
from .localization import Translation
from .measure import Measure
from .metadata import \
    MetadataEntry, MetadataSpecification, getRegistrationMetadataSpecs, \
    getUpdatingMetadataSpecs, parseMetadata
from .pagination import PaginationResult
from .reference import Reference, getQueryReference, getUpdatingReference


router = APIRouter(prefix = '/part', tags = ['part'])

class PartProperty(BaseModel):
    measure: Measure
    environment: list[Measure] = []
    referenceID: int | None = None
    calibrationID: int | None = None
    measurementID: str | None = None
    measurementIdentityScope: Literal['content'] | None = None
    displayEligible: bool | None = None

class StrengthSummary(BaseModel):
    version: Literal[1] = 1
    reason: Literal['display-default', 'first-valid-default', 'no-valid-measurements',
                    'default-unavailable', 'default-ambiguous']
    measurement: PartProperty | None = None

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

class StrengthDisplayDefault(BaseModel):
    version: Literal[1] = 1
    status: Literal['selected', 'unconfigured', 'missing', 'ambiguous', 'invalid'] = 'unconfigured'
    ruleID: str | None = None
    measurementID: str | None = None

class PartDetail(Part):
    strengthDisplayDefault: StrengthDisplayDefault = Field(default_factory=StrengthDisplayDefault)
    note: str = ''
    startSite: int | None = None
    insertStart: int = 0
    insertStop: int | None = None
    regions: list[PartRegion] = []
    properties: dict[str, list[PartProperty]] = {}
    references: list[Reference] = []
    featuresVersion: int = 1
    features: list[dict] = []
    featureCoordinateSystem: str = 'zero-based-half-open'
    sequenceSha256: str = ''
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

def _strengthData(config, result):
    """Serialize once and select a coherent measurement for list and detail."""
    uniquePropertyNames = set(X.name for X in result.properties)
    properties = {name:
                  [PartProperty(name = X.name,
                                measure = Measure.fromModel(X.property),
                                environment = [Measure(name = Y.name,
                                                       value = Y.value,
                                                       unit = Y.unit)
                                               for Y in X.environment],
                                referenceID = X.referenceID,
                                calibrationID = X.calibrationID)
                   for X in result.properties if X.name == name]
                  for name in uniquePropertyNames}
    strengthRecords = []
    eligible = []
    for source, property in zip(
            (item for item in result.properties if item.name == 'strength'),
            properties.get('strength', [])):
        property.displayEligible = False
        rawValue = source.property.value
        if (type(rawValue) not in (int, float)
                or (type(rawValue) is float and not isfinite(rawValue))):
            # Keep legacy response serialization, but never identify/select
            # a bool or nonnumeric value after that serialization coerces it.
            continue
        if any(type(condition.value) is bool for condition in source.environment):
            # Environment booleans must not become numeric matching conditions.
            continue
        record = property.model_dump(exclude={'measurementID', 'measurementIdentityScope', 'displayEligible'})
        for key in ('methodID', 'provenance'):
            if hasattr(source, key):
                record[key] = getattr(source, key)
        try:
            property.measurementID = measurementIdentity(result.ID, record)
            property.measurementIdentityScope = 'content'
        except (TypeError, ValueError, RecursionError):
            # Unsupported optional provenance must not break an existing detail.
            pass
        property.displayEligible = True
        eligible.append(property)
        strengthRecords.append(record)
    strengthDisplayDefault = resolveStrengthDisplayDefault(
        config.staticResource.staticPath, result.ID, result.name,
        result.sequence.sequence, strengthRecords)
    status = strengthDisplayDefault['status']
    measurement = None
    if status == 'selected':
        matches = [item for item in eligible
                   if item.measurementID == strengthDisplayDefault['measurementID']]
        if len(matches) == 1:
            measurement, reason = matches[0], 'display-default'
        else:
            reason = 'default-ambiguous' if len(matches) > 1 else 'default-unavailable'
    elif status == 'unconfigured':
        measurement = next(iter(eligible), None)
        reason = 'first-valid-default' if measurement is not None else 'no-valid-measurements'
    else:
        reason = 'default-ambiguous' if status == 'ambiguous' else 'default-unavailable'
    return properties, strengthDisplayDefault, StrengthSummary(reason=reason, measurement=measurement)


@router.get('/view')
async def view(request: Request, pageIndex: int = 1, pageSize: int = 100,
               filter: str = '', propertyFilter: str = '') -> ViewResult:
    config = request.state.context.config()

    service = PartQuery(config)
    basicFilters = [QueryFilter(X.name, X.operator, X.value)
                    for X in FilterParser.parseString(filter)]
    propertyFilters = [QueryFilter(X.name, X.operator, X.value)
                       for X in FilterParser.parseString(propertyFilter)]
    if len(propertyFilters) > 0:
        result = service.viewByProperty(propertyFilters, basicFilters,
                                        PaginationOption(pageIndex - 1,
                                                         pageSize))
    else:
        result = service.view(basicFilters,
                              PaginationOption(pageIndex - 1, pageSize))
    if not result.successful:
        return ViewResult()

    parts = [Part(ID = ID, functionality = functionality,
                  name = name, sequence = sequence,
                  strengthSummary = _strengthData(config, strength)[2])
             for ID, functionality, name, sequence, strength in
                 zip(result.IDs, result.functionalities, result.names,
                     result.sequences, result.strengthDetails)]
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

    result = service.viewDetail(ID)
    properties, strengthDisplayDefault, strengthSummary = _strengthData(config, result)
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
                      featuresVersion=result.sequence.featuresVersion,
                      features=result.sequence.features,
                      featureCoordinateSystem=result.sequence.featureCoordinateSystem,
                      sequenceSha256=result.sequence.sequenceSha256,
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
        result = runRelationshipWrite(service.config, service.register, metadata)
    else:
        tempFilenameList = await parseUploadedFiles(service, fileType, files)
        if len(tempFilenameList) != len(files):
            _ = Translation(context.currentLocale()).getTranslator()
            return RegistrationResult(message = 
                                      _('An error occurs when processing '
                                        'the uploaded files'))
        try:
            if fileType in ('Genbank', 'Snapgene'):
                store = OriginalFileStore(service.config)
                record = store.archive(tempFilenameList[0], files[0].filename,
                                       'genbank' if fileType == 'Genbank' else 'snapgene')
                try:
                    with relationshipBatch(service.config, eager=True):
                        existing = set(service.repository.database.idList())
                        result = service.registerFileCombination(
                            fileType, tempFilenameList, metadata,
                            sourceUploadID=record['uploadID'])
                        if not result.successful:
                            store.fail(record['uploadID'], 'REGISTRATION_FAILED')
                        else:
                            try:
                                store.link(record['uploadID'], result.ID)
                            except Exception:
                                # Registration creates a new Part; never remove a preexisting one.
                                if result.ID not in existing:
                                    service.repository.discard(result.ID)
                                raise
                except Exception:
                    try:
                        store.fail(record['uploadID'], 'REGISTRATION_OR_LINK_FAILED')
                    except Exception:
                        logging.getLogger(__name__).exception('Could not record failed original upload')
                    raise
            else:
                result = runRelationshipWrite(
                    service.config, service.registerFileCombination,
                    fileType, tempFilenameList, metadata)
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
