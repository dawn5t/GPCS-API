#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Created on Sat Nov  8 17:12:59 2025
@author: Tz Wang <wangtianze23@mails.ucas.ac.cn>
"""

import re
from fastapi import HTTPException
from pydantic import BaseModel


class QueryFilter(BaseModel):
    name: str
    operator: str
    value: object | None = None

class FilterParser:
    builtinOperators = ('<=', '>=', '=', '<', '>', '@', '#')
    
    @staticmethod
    def detectNumeral(value: str) -> object:
        if '.' in value:
            try:
                return float(value)
            except ValueError:
                return value
        try:
            return int(value)
        except ValueError:
            return value
    
    @staticmethod
    def parseString(filterString: str, *, detectNumbers: bool = True) -> list[QueryFilter]:
        if not filterString.strip():
            return []
        result = []
        for clause in filterString.split(','):
            match = re.fullmatch(r'\s*([^=#@<>]+?)(<=|>=|=|<|>|@|#)(.+)', clause)
            if match is None or not match[1].strip() or not match[3].strip():
                raise HTTPException(status_code=422, detail='Invalid filter expression.')
            result.append(QueryFilter(name=match[1].strip(), operator=match[2],
                                      value=FilterParser.detectNumeral(match[3].strip())
                                      if detectNumbers else match[3].strip()))
        return result
