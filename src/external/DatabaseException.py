#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Created on Sat May 30 13:45:37 2026
@author: Tz Wang <wangtianze23@mails.ucas.ac.cn>
"""


class BaseDatabaseException(Exception):
    def __init__(self, database: str):
        self.database = database
    
    def __str__(self) -> str:
        raise NotImplementedError(BaseDatabaseException.__str__)
    
class DatabaseInaccessibleException(BaseDatabaseException):
    def __init__(self, database: str, URL: str):
        super().__init__(database)
        self.URL = URL
    
    def __str__(self) -> str:
        return 'The database "{}" cannot be accessed via "{}"'.\
               format(self.database, self.URL)

class DatabaseResponseInvalidException(BaseDatabaseException):
    def __init__(self, database: str, response: str):
        super().__init__(database)
        self.response = response
    
    def __str__(self) -> str:
        return 'The response from database "{}" is invalid: {}'.\
               format(self.database, self.response)

class ItemMissingPropertyException(BaseDatabaseException):
    def __init__(self, database: str, ID: str, propertyName: str):
        super().__init__(database)
        self.ID = ID
        self.propertyName = propertyName
    
    def __str__(self) -> str:
        return 'The item of ID "{}" in database "{}" does not have '\
               'a property named "{}"'.format(self.ID, self.database, 
                                              self.propertyName)

class ItemNotFoundException(BaseDatabaseException):
    def __init__(self, database: str, ID: str):
        super().__init__(database)
        self.ID = ID
    
    def __str__(self) -> str:
        return 'The item of ID "{}" cannot be found in database "{}"'.\
               format(self.ID, self.database)

class ItemProcessingException(BaseDatabaseException):
    def __init__(self, database: str, ID: str):
        super().__init__(database)
        self.ID = ID
    
    def __str__(self) -> str:
        return 'An error occured when processing the item "{}" retrieved '\
               'from database "{}"'.format(self.database, self.ID)

class ItemPropertyInvalidException(BaseDatabaseException):
    def __init__(self, database: str, ID: str, propertyName: str, 
                 propertyValue: str):
        super().__init__(database)
        self.ID = ID
        self.propertyName = propertyName
        self.propertyValue = propertyValue
    
    def __str__(self) -> str:
        return 'The item of ID "{}" in database "{}" has an invalid property '\
               'named "{}" with value "{}"'.format(self.ID, self.database, 
                                                   self.propertyName, 
                                                   self.propertyValue)

class NamespaceInvalidException(BaseDatabaseException):
    def __init__(self, database: str, namespace: str):
        super().__init__(database)
        self.namespace = namespace
    
    def __str__(self) -> str:
        return 'The namespace "{}" is invalid for database "{}"'.\
               format(self.namespace, self.database)
