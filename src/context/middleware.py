#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Created on Fri Sep 19 20:49:12 2025
@author: Tz Wang <wangtianze23@mails.ucas.ac.cn>
"""

from starlette.requests import Request
from starlette.responses import Response
from starlette.middleware.base import BaseHTTPMiddleware
from typing import Callable
from .manager import BaseContextManager


class BaseContextMiddleware(BaseHTTPMiddleware):
    """
    The base class for context middleware classes.
    """
    def __init__(self, app: Callable):
        super().__init__(app)

    async def dispatch(self, request: Request, call_next: Callable)->Response:
        # Extract contextID from query parameters or form data
        contextID = request.query_params.get('context', '')
        if contextID == '' and request.method.lower() == 'post':
            try:
                body = await request.json()
                contextID = str(body.get('context', '')).strip()
            except Exception:
                pass

        # Use BaseContextManager to manage the context
        with BaseContextManager(contextID) as context:
            # Attach context to request state for later use
            request.state.context = context

            # Call the next middleware in the chain
            return await call_next(request)
