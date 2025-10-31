#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Created on Thu Oct 30 20:48:19 2025
@author: Tz Wang <wangtianze23@mails.ucas.ac.cn>
"""

from pydantic import BaseModel

class PaginationResult(BaseModel):
    pageCount: int = 0
    pageIndex: int = 0
    itemCount: int = 0
    start: int = 0
    stop: int = 0
