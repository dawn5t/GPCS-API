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
    multipleFiles: bool = False
    defaultSuffixes: list[str] = []

class FileSpecification(BaseModel):
    fileFormats: list[FileFormat | None] = []

class TemplateFile(BaseModel):
    fileName: str
    description: str

def getFileFormat(service: FileRegistration, 
                  fileType: str) -> FileFormat | None:
    templates = service.fileTemplates(fileType)
    if len(templates) == 0:
        return None
    template = templates[0]
    return FileFormat(name = fileType, 
                      multipleFiles = template.multipleFiles, 
                      defaultSuffixes = [X.suffix for X in template.files])

def getFileSpecs(service: FileRegistration, 
                 allowInput: bool = False) -> FileSpecification:
    fileTypes = service.availableFormat()
    fileFormats = [getFileFormat(service, X) for X in fileTypes]
    if allowInput:
        fileFormats.append(FileFormat(name = 'INPUT', multipleFiles = False, 
                                      defaultSuffixes = []))
    return FileSpecification(fileFormats = 
                             [X for X in fileFormats if X is not None])

def getFileTemplates(service: FileRegistration, 
                     fileType: str) -> list[TemplateFile]:
    templates = service.fileTemplates(fileType)
    return [TemplateFile(fileName = X.files[0].name + X.files[0].suffix, 
                         description = X.files[0].description) 
            for X in templates if len(X.files) > 0]

async def parseUploadedFiles(service: FileRegistration, fileType: str, 
                             files: list[UploadFile]) -> list[str]:
    fileFormat = getFileFormat(service, fileType)
    if fileFormat is None:
        raise HTTPException(status_code = 400, detail = 'Invalid file type!')
    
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
