#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
The classes for managing contexts.

Created on Fri Sep 19 20:49:06 2025
@author: Tz Wang <wangtianze23@mails.ucas.ac.cn>
"""

import os
from pathlib import Path
import shutil
import tempfile
import settings
from locale import getdefaultlocale
from infrastructure.config.Service import BaseServiceConfig
from .external import ExternalDatabaseConfig


class BaseContextManager:
    """
    The base class for context manager classes.
    """
    def __init__(self, contextID: str = '', locale: str = ''):
        """
        Initialize a BaseContextManager object.

        Parameters
        ----------
        contextID : str, optional
            The identity of a context. 
            The default is '', i.e. no context.
        locale : str, optional
            The locale used for translation. 
            The default is '', i.e. use the default locale specified by system.

        Returns
        -------
        None.
        """
        self.contextID = contextID
        self.autoTempDirectory = None
        self.temporaryDirectory = ''
        self.locale = locale
        self.databaseReferenceBaseUrl = ''
        self.defaultPrefix = 'default'
        if contextID == '':
            self.prefix = self.defaultPrefix
        else:
            self.prefix = contextID
    
    def __enter__(self) -> object:
        """
        Enter a runtime context with the context manager.

        Returns
        -------
        BaseContextManager
            The BaseContextManager object.
        """
        return self
    
    def __exit__(self, exceptionType: type, exceptionValue: object, 
                 traceback: object) -> bool:
        """
        Exit a runtime context.

        Parameters
        ----------
        exceptionType : type
            A type object indicating the type of an exception raised 
            in the context.
        exceptionValue : object
            An object representing the value of the exception raised.
        traceback : object
            A types.TracebackType object representing the traceback 
            information associated with the exception.

        Returns
        -------
        bool
            Whether the exception raised in the context has been handled.
        """
        if self.autoTempDirectory is not None:
            shutil.rmtree(self.autoTempDirectory)
        return False
    
    def config(self) -> BaseServiceConfig:
        """
        Get the configuration for services provided by the backend.

        Returns
        -------
        BaseServiceConfig
            A BaseServiceConfig holding the configuration for the backend 
            services.
        """
        return self._config(self.staticResourcePath(), self.temporaryResourcePath())

    def existingReadConfig(self) -> BaseServiceConfig:
        """Resolve an existing dataset after the deployment's read authorization."""
        root = Path(self._resourceRoot()).resolve()
        if Path(self.prefix).name != self.prefix or self.prefix in ("", ".", ".."):
            raise PermissionError("Invalid dataset scope.")
        namespace = root / self.prefix
        dataset = namespace.resolve()
        if dataset != namespace or dataset.parent != root:
            raise PermissionError("Invalid dataset scope.")
        if not dataset.is_dir():
            raise FileNotFoundError("Dataset is unavailable.")
        return self._config(str(dataset), "")

    def _config(self, staticPath, temporaryPath) -> BaseServiceConfig:
        return BaseServiceConfig(staticResourcePath =
                                 staticPath,
                                 temporaryResourcePath =
                                 temporaryPath,
                                 subprocessCommandPrefix = 
                                 self.subprocessCommandPrefix(), 
                                 locale = self.currentLocale(),
                                 localePath = settings.LOCALE_DIR, 
                                 databaseReferenceBaseUrlMap = 
                                 settings.REFERENCE_DATABASE_BASEURL, 
                                 externalTextEncodings = 
                                 settings.FILE_EXTERNAL_ENCODINGS, 
                                 debugOutput = self.debugging())
    
    def originalFilesRoot(self) -> str | os.PathLike | None:
        """Return the API's private archive root, or use the dataset default."""
        return getattr(settings, 'ORIGINAL_FILES_ROOT', None)

    def methodDocumentOptions(self) -> dict:
        """API-only Markdown byte limits; no settings come from the caller."""
        return dict(getattr(settings, 'METHOD_DOCUMENTS', {}))

    def debugging(self) -> bool:
        """
        Get the running mode of the application.

        Returns
        -------
        bool
            Whether the application is running in the debug mode.
        """
        return settings.DEBUG
    
    def exportingNamespace(self) -> str:
        """
        Get the namespace for referencing GPCS entities by external resources.

        Returns
        -------
        str
            The namespace for referencing all entities in the specific format.
        """
        return settings.REFERENCE_EXPORTING_NAMESPACE
    
    def externalDatabase(self, name: str) -> ExternalDatabaseConfig:
        """
        Get the configuration for accessing an external database.

        Parameters
        ----------
        name : str
            The name of an external database.

        Returns
        -------
        ExternalDatabaseConfig
            The configuration that can be used for accessing the database.
        """
        name = name.strip().lower()
        baseURL = settings.EXTERNAL_DATABASE_BASEURL.get(name, '')
        refenreceBaseURL = settings.EXTERNAL_DATABASE_REFERENCEURL.get(name,'')
        return ExternalDatabaseConfig(name, baseURL, refenreceBaseURL)
    
    def staticResourcePath(self) -> str:
        """
        Get the path to the static resource.

        Returns
        -------
        str
            A string representing the path to the static resource.
        """
        path = os.path.join(self._resourceRoot(), self.prefix)
        if not os.path.exists(path):
            os.makedirs(path)
            self.createStaticResource(path)
        if os.path.exists(path):
            return path
        raise Exception('Failed locating resources.')

    @staticmethod
    def _resourceRoot():
        return getattr(settings, 'LOCAL_RESOURCE_ROOT',
                       Path(__file__).resolve().parents[2])

    def temporaryResourcePath(self) -> str:
        """
        Get the path to the temporary resource.

        Returns
        -------
        str
            A string representing the path to the temporary resource.
        """
        if self.temporaryDirectory == '':
            if self.autoTempDirectory is None:
                self.autoTempDirectory = tempfile.mkdtemp('GPCS')
            return self.autoTempDirectory
        return self.temporaryDirectory
    
    def currentLocale(self) -> str:
        """
        Get the current locale.

        Returns
        -------
        str
            A string representing the current locale.
        """
        locale = self.locale
        if len(locale) == 0:
            locale = getdefaultlocale()[0]
        if locale is None:
            locale = 'en'
        return locale
    
    def subprocessCommandPrefix(self) -> str:
        """
        Get the path prefix (parent directory) of subprocess exectuables.

        Returns
        -------
        str
            A string representing the prefix of the path to all executables 
            invoked as subprocesses.
        """
        if 'SUBPROCESS_COMMAND_PREFIX' in dir(settings):
            return settings.SUBPROCESS_COMMAND_PREFIX
        return ''
    
    def allowCommand(self) -> bool:
        """
        Determine if the current context allows changes to databases 
        (i.e. performing the "update" command).

        Returns
        -------
        bool
            Whether the cuurent context allows changes to databases.
        """
        if len(self.contextID) > 0:
            return True
        if 'CONTEXT_DEFAULT_ALLOW_COMMAND' in dir(settings):
            return settings.CONTEXT_DEFAULT_ALLOW_COMMAND
        return True
    
    def authenticationURL(self) -> str:
        """
        Get a URL for authentication.

        Returns
        -------
        str
            A string representing the URL for authentication.
        """
        if 'CONTEXT_AUTHENTICATION_URL' in dir(settings):
            return settings.CONTEXT_AUTHENTICATION_URL
        return ''
    
    def createStaticResource(self, path: str):
        """
        Create a resource directory with a given path.

        Parameters
        ----------
        path : str
            A string representing the path to an existing directory.

        Returns
        -------
        None.
        """
        if not (os.path.exists(path) and os.path.isdir(path)):
            return
        
        defaultPath = os.path.join(settings.LOCAL_RESOURCE_ROOT, 
                                   self.defaultPrefix)
        if os.path.isdir(defaultPath):
            shutil.copytree(defaultPath, path, dirs_exist_ok = True)
