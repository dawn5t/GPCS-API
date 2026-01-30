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
    multipleFiles: bool
    defaultSuffixes: list[str]

class FileSpecification(BaseModel):
    fileFormats: list[FileFormat | None]

class TemplateFile(BaseModel):
    fileName: str
    description: str

def getFileFormat(service: FileRegistration, formatName: str) -> FileFormat:
    suffixes = service.defaultSuffixes(formatName)
    multipleFiles = service.repeatedFileSuffix in suffixes
    return FileFormat(name = formatName, multipleFiles = multipleFiles, 
                      defaultSuffixes = [X for X in suffixes 
                                         if X != service.repeatedFileSuffix])

def getFileSpecs(service: FileRegistration) -> FileSpecification:
    formatNames = service.availableFormat()
    suffixList = [service.defaultSuffixes(X) for X in formatNames]
    multipleFiles = [service.repeatedFileSuffix in X for X in suffixList]
    return FileSpecification(fileFormats = 
                             [FileFormat(name = X, multipleFiles = Y, 
                                         defaultSuffixes = 
                                         [z for z in Z 
                                          if z != service.repeatedFileSuffix]) 
                              for X, Y, Z in 
                                  zip(formatNames, multipleFiles, suffixList)])
