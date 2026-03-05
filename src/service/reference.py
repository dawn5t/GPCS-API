#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Created on Sat Oct 18 19:17:39 2025
@author: Tz Wang <wangtianze23@mails.ucas.ac.cn>
"""

from pydantic import BaseModel
from application.query.Result import Reference as QueryReference


class Reference(BaseModel):
    type: str
    ID: str
    namespace: str
    link: str

def getQueryReference(reference: QueryReference) -> Reference:
    return Reference(type = reference.referenceType, ID = reference.ID, 
                     namespace = reference.namespace, link = reference.link)
