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
        """
        Initialize a BaseContextMiddleware object.

        Parameters
        ----------
        app : Callable
            A Callable object representing the ASGI application.

        Returns
        -------
        None.
        """
        super().__init__(app)
    
    def getContext(self, request: Request) -> str:
        """
        Get the context associated with a request.

        Parameters
        ----------
        request : Request
            A starlette.requests.Request object holding the request data.

        Returns
        -------
        str
            A string representing the context ID associated with the request.
        """
        # Extract contextID from request headers
        header = request.headers.get('Authorization', '')
        if header.startswith('Context'):
            return header[7:].strip()
        return ''
    
    def getLocale(self, request: Request) -> str:
        """
        Get the locale associated with a request.

        Parameters
        ----------
        request : Request
            A starlette.requests.Request object holding the request data.

        Returns
        -------
        str
            A string representing the locale associated with the request.
        """
        # Extract the locale from request headers
        languageString = request.headers.get('Accept-Language', '')
        languages = [X.split(';')[0].replace('-', '_') 
                     for X in languageString.split(',')]
        return next(iter(languages), '')
    
    async def dispatch(self, request: Request, call_next: Callable)->Response:
        """
        Dispatch a request along the middleware chain.

        Parameters
        ----------
        request : Request
            A starlette.requests.Request object to dispatch.
        call_next : Callable
            A Callable object representing the next middleware to call along 
            the middleware chain.

        Returns
        -------
        Response
            A starlette.responses.Response object holding the response data.
        """
        contextID = self.getContext(request)
        locale = self.getLocale(request)
        
        # Use BaseContextManager to manage the context
        with BaseContextManager(contextID, locale) as context:
            # Attach context to request state for later use
            request.state.context = context

            # Call the next middleware in the chain
            return await call_next(request)
