#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Created on Thu Dec  4 18:30:58 2025
@author: Tz Wang <wangtianze23@mails.ucas.ac.cn>
"""

from pydantic import BaseModel
from application.registration.Registration import BaseRegistration


class MetadataSpecification(BaseModel):
    ID: int
    name: str
    type: str
    mandatory: bool = False
    default: bool | int | float | str | list | None = None

class MetadataEntry(BaseModel):
    ID: int
    value: bool | int | float | str | list | None

def getMetadataSpecs(service: BaseRegistration, formatName: str):
    specifications = []
    for entry in service.metadata(formatName):
        spec = MetadataSpecification(ID = entry.ID, name = entry.genericName, 
                                     type = entry.valueType.__name__, 
                                     mandatory = entry.mandatory, 
                                     default = entry.defaultValue)
        specifications.append(spec)        
    return specifications
