#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Created on Tue Oct 21 17:45:21 2025
@author: Tz Wang <wangtianze23@mails.ucas.ac.cn>
"""

from pydantic import BaseModel
from application.query.Result import Measure as MeasureModel


class Distribution(BaseModel):
    values: list[int | float | str]
    densities: list[int]

class Measure(BaseModel):
    name: str
    value: int | float | str | None
    distribution: Distribution | None = None
    unit: str = ''
    
    @classmethod
    def fromModel(ClassType, model: MeasureModel) -> "Measure":
        if model.distribution is None:
            distribution = None
        else:
            distribution = Distribution(values = model.distribution.values, 
                                        densities=model.distribution.densities)
        return ClassType(name = model.name, value = model.value, 
                         unit = model.unit, distribution = distribution)
