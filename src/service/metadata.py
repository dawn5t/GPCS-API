#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Created on Thu Dec  4 18:30:58 2025
@author: Tz Wang <wangtianze23@mails.ucas.ac.cn>
"""

from fastapi import HTTPException
from pydantic import BaseModel
from application.registration.Registration import BaseRegistration
from application.command.Command import BaseCommand


class MetadataSpecification(BaseModel):
    ID: int
    name: str
    type: str
    mandatory: bool = False
    default: bool | int | float | str | list | None = None

class MetadataEntry(BaseModel):
    ID: int
    value: bool | int | float | str | list | None

def getRegistrationMetadataSpecs(service: BaseRegistration, formatName: str):
    specifications = []
    for entry in service.metadata(formatName):
        spec = MetadataSpecification(ID = entry.ID, name = entry.genericName, 
                                     type = entry.valueType.__name__, 
                                     mandatory = entry.mandatory, 
                                     default = entry.defaultValue)
        specifications.append(spec)        
    return specifications

def getUpdatingMetadataSpecs(service: BaseCommand, ID: int):
    specifications = []
    for entry in service.metadata(ID):
        spec = MetadataSpecification(ID = entry.ID, name = entry.genericName, 
                                     type = entry.valueType.__name__, 
                                     mandatory = entry.mandatory, 
                                     default = entry.defaultValue)
        specifications.append(spec)        
    return specifications

def parseMetadata(service: BaseRegistration, formatName: str, 
                  data: list[MetadataEntry]):
    metadata = {}
    for metadataEntry in service.metadata(formatName):
        value = next(iter(X.value for X in data 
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
    return metadata
