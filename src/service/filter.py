#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Created on Sat Nov  8 17:12:59 2025
@author: Tz Wang <wangtianze23@mails.ucas.ac.cn>
"""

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
    def parseString(filterString: str) -> list[QueryFilter]:
        clauses = filterString.split(',')
        operators = [next(iter(Y for Y in FilterParser.builtinOperators 
                               if Y in X), None) 
                     for X in clauses]
        names = [X[:X.index(Y)].strip() 
                 for X, Y in zip(clauses, operators) if Y is not None]
        values = [X[X.index(Y) + len(Y):].strip() 
                  for X, Y in zip(clauses, operators) if Y is not None]
        return [QueryFilter(name = X, operator = Y, 
                            value = FilterParser.detectNumeral(Z)) 
                for X, Y, Z in zip(names, operators, values) if len(Z) > 0]
