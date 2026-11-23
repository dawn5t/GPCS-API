#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Created on Fri Sep 19 20:41:09 2025
@author: Tz Wang <wangtianze23@mails.ucas.ac.cn>
"""

from fastapi import FastAPI
from context.middleware import BaseContextMiddleware
from service import (calibration, context, experiment, exporting, importing,
                     method, part, part_sample_statistics, part_selection_export, relationship, originals)


app = FastAPI(root_path = '/api')

app.add_middleware(BaseContextMiddleware)

app.include_router(calibration.router)
app.include_router(context.router)
app.include_router(experiment.router)
app.include_router(exporting.router)
app.include_router(importing.router)
app.include_router(method.router)
app.include_router(part.router)
app.include_router(part_sample_statistics.router)
app.include_router(part_selection_export.router)
app.include_router(relationship.router)
app.include_router(originals.router)
