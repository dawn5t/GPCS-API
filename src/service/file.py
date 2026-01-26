#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Created on Mon Jan 26 17:37:38 2026
@author: Tz Wang <wangtianze23@mails.ucas.ac.cn>
"""

from pydantic import BaseModel
from application.registration.File import FileRegistration


class FileFormat(BaseModel):
    name: str
    defaultSuffixes: list[str]

class FileSpecification(BaseModel):
    fileFormats: list[FileFormat | None]

class TemplateFile(BaseModel):
    fileName: str
    description: str

def getFileSpecs(service: FileRegistration):
    fileFormats = service.availableFormat()
    suffixes = [service.defaultSuffixes(X) for X in fileFormats]
    return FileSpecification(fileFormats = 
                             [FileFormat(name = X, defaultSuffixes = Y)
                              for X, Y in zip(fileFormats, suffixes)])
