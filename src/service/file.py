#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Created on Mon Jan 26 17:37:38 2026
@author: Tz Wang <wangtianze23@mails.ucas.ac.cn>
"""

import os
import tempfile
from fastapi import HTTPException, UploadFile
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

async def parseUploadedFiles(service: FileRegistration, fileType: str, 
                             files: list[UploadFile]) -> list[str]:
    if fileType not in service.availableFormat():
        raise HTTPException(status_code = 400, detail = 'Invalid file type!')
    
    fileFormat = getFileFormat(service, fileType)
    fileSuffixList = fileFormat.defaultSuffixes
    if fileFormat.multipleFiles:
        fileSuffixList += [fileFormat.defaultSuffixes[-1]] * \
                          (len(files) - len(fileSuffixList))
    if len(files) != len(fileSuffixList):
        raise HTTPException(status_code = 400, detail = 'Invalid file number!')
    for file in files:
        if file.size == 0:
            raise HTTPException(status_code = 400, 
                                detail = 'File {} has an invalid content!'.
                                         format(file.filename))
    
    tempFilenameList = []
    for file, suffix in zip(files, fileSuffixList):
        # Dump uploaded files into temporary files
        tempFilename = tempfile.mktemp(suffix = suffix)
        try:
            with open(tempFilename, 'wb') as tempFile:
                tempFile.write(await file.read())
                tempFilenameList.append(tempFilename)
                tempFile.close()
        except:
            # Dumping failed; clear all temporary files
            for tempFilename in tempFilenameList:
                os.remove(tempFilename)
            return []
    return tempFilenameList

def removeTempFiles(files: list[str]):
    for filename in files:
        os.remove(filename)
