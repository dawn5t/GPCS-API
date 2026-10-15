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
    acceptedSuffixes: list[list[str]] = []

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
                      defaultSuffixes = [X.suffix for X in template.files],
                      acceptedSuffixes = [
                          ['.gb', '.gbk'] if fileType == 'Genbank' and X.suffix.lower() in ('.gb', '.gbk')
                          else [X.suffix.lower()] for X in template.files])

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
    
    slots = [list(slot) for slot in fileFormat.acceptedSuffixes]
    if not slots:
        raise HTTPException(status_code=400, detail='Invalid file number!')
    if fileFormat.multipleFiles and len(files) >= len(slots):
        slots.extend([list(slots[-1]) for _ in range(len(files) - len(slots))])
    if len(files) != len(slots):
        raise HTTPException(status_code=400, detail='Invalid file number!')
    for file, accepted in zip(files, slots):
        suffix = os.path.splitext(file.filename or '')[1].lower()
        if suffix not in accepted:
            raise HTTPException(status_code=400, detail='Invalid file suffix!')
        if file.size == 0:
            raise HTTPException(status_code=400, detail='Uploaded file is empty!')

    filenames = []
    try:
        for file in files:
            suffix = os.path.splitext(file.filename)[1].lower()
            size = 0
            with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as target:
                filenames.append(target.name)
                while chunk := await file.read(1024 * 1024):
                    target.write(chunk)
                    size += len(chunk)
            if size == 0:
                raise HTTPException(status_code=400, detail='Uploaded file is empty!')
        return filenames
    except BaseException:
        removeTempFiles(filenames)
        raise


def removeTempFiles(files: list[str]):
    for filename in files:
        try:
            os.remove(filename)
        except FileNotFoundError:
            pass
