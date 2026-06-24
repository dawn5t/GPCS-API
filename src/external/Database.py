#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Created on Mon May 25 12:30:48 2026
@author: Tz Wang <wangtianze23@mails.ucas.ac.cn>
"""

import os
import requests
import tempfile
from context.external import ExternalDatabaseConfig
from .DatabaseException import \
    DatabaseInaccessibleException, DatabaseResponseInvalidException, \
    ItemMissingPropertyException, ItemNotFoundException, \
    ItemProcessingException, ItemPropertyInvalidException, \
    NamespaceInvalidException


class ItemProperty:
    """
    The container class holding the property associated with a database item.
    """
    def __init__(self, name: str, value: object):
        """
        Initialize an ItemProperty object.

        Parameters
        ----------
        name : str
            The name of the property.
        value : object
            The value of the property.

        Returns
        -------
        None.
        """
        self.name = name
        self.value = value

class ItemReference:
    """
    The container class holding the reference associated with a database item.
    """
    def __init__(self, referenceType: str, namespace: str, ID: str):
        """
        Initialize an ItemReference object.

        Parameters
        ----------
        referenceType : str
            The type of the reference.
        namespace : str
            The namespace to which the reference belongs.
        ID : str
            The identity of the reference within the namepsace.

        Returns
        -------
        None.
        """
        self.referenceType = referenceType
        self.namespace = namespace
        self.ID = ID

class Item:
    """
    The container class holding the information about a database item.
    """
    def __init__(self, ID: str, properties: list[ItemProperty] = None, 
                 references: list[ItemReference] = None):
        """
        Initialize an Item object.

        Parameters
        ----------
        ID : str
            The identity of the item in the database.
        properties : list[ItemProperty] or NoneType, optional
            The properties associated with the item, or None if no property.
            The default is None.
        references : list[ItemReference], optional
            The external references for the item, or None if no reference.
            The default is None.

        Returns
        -------
        None.
        """
        self.ID = ID
        self.properties = properties or list()
        self.references = references or list()

class BaseExternalDatabase:
    """
    The base class for external database classes.
    """
    def __init__(self, name: str, 
                 config: ExternalDatabaseConfig = ExternalDatabaseConfig()):
        """
        Initialize a BaseExternalDatabase object.

        Parameters
        ----------
        name : str
            The formal name of the external database.
        config : ExternalDatabaseConfig, optional
            The configuration for the database.
            The default is an ExternalDatabaseConfig object initialized with 
            default parameters.

        Returns
        -------
        None.
        """
        self.name = name
        self.baseURL = config.importingBaseURL
        self.referenceBaseURL = config.referenceBaseURL
        self.namespace = ''
    
    def availableNamespaces(self) -> list[str]:
        """
        List all available namespaces.

        Returns
        -------
        list[str]
            The name of all namespaces in the database.
        """
        return []
    
    def getItem(self, ID: str) -> Item:
        """
        Retrieve an item of specific identity.

        Parameters
        ----------
        ID : str
            The identity of the item to retrieve.
        namespace : str, optional
            The namespace to which the item belongs.
            The default is an empty string, i.e. using the default namespace.

        Returns
        -------
        Item
            The item of given identity.
        """
        raise NotImplementedError(BaseExternalDatabase.getItem)
    
    def referenceBaseUrl(self) -> str:
        """
        Get the base URL for externally accessible references.

        Returns
        -------
        str
            The base URL of all references to the items in the database, 
            which shall be accessible by external applications.
        """
        return self.baseURL
    
    def setNamespace(self, namespace: str = ''):
        """
        Set the namespace for retrieving items.

        Parameters
        ----------
        namespace : str, optional
            The namespace to which item belongs.
            The default is an empty string, i.e. using the default namespace.

        Returns
        -------
        None.
        """
        self.namespace = namespace

class IgemDatabase(BaseExternalDatabase):
    """
    The class for iGEM Registry database.
    """
    partFunctionalityMap = {
        'cds': 'CDS', 
        'promoter': 'promoter', 
        'ribosome entry site': 'RBS', 
        'terminator': 'terminator'
    }
    
    def __init__(self, name: str = 'iGEM', 
                 config: ExternalDatabaseConfig = ExternalDatabaseConfig()):
        """
        Overrides IgemPartDatabase.__init__().
        """
        super().__init__(name, config)
        
        if len(self.baseURL) == 0:
            self.baseURL = 'https://api.registry.igem.org/v1'
        if len(self.referenceBaseURL) == 0:
            self.referenceBaseURL = 'https://registry.igem.org'
        self.namespace = 'parts'
    
    def availableNamespaces(self) -> list[str]:
        """
        Overrides BaseExternalDatabase.namepsace().
        """
        return ['parts']
    
    def getItem(self, ID: str) -> Item:
        """
        Overrides BaseExternalDatabase.getItem().
        """
        namespace = self.namespace
        if namespace != 'parts':
            raise NamespaceInvalidException(self.name, namespace)
        
        ID = self.normalizeID(ID)
        URL = '{}/{}/slugs/{}'.format(self.baseURL, namespace, ID)
        try:
            response = requests.get(URL)
        except requests.RequestException:
            raise DatabaseInaccessibleException(self.name, URL)
        if response.status_code in (400, 404):
            raise ItemNotFoundException(self.name, ID)
        
        try:
            response = response.json()
        except requests.exceptions.InvalidJSONError:
            raise DatabaseResponseInvalidException(self.name, str(response))
        
        try:
            role = response['role']['label'].lower()
            if role not in self.partFunctionalityMap:
                raise ItemPropertyInvalidException(self.name, ID, 'role', role)
            properties = [
                ItemProperty('name', response['name']), 
                ItemProperty('functionality', self.partFunctionalityMap[role]),
                ItemProperty('sequence', response['sequence']), 
                ItemProperty('note', response['description'])
            ]
        except KeyError as e:
            raise ItemMissingPropertyException(self.name, ID, e.args[0])
        
        references = [ItemReference('URL', 
                                    '{}/{}'.format(self.referenceBaseURL, 
                                                   namespace), 
                                    ID)]
        
        return Item(ID, properties, references)
    
    @staticmethod
    def normalizeID(ID: str) -> str:
        """
        Normalize an identity for an item in the database.

        Parameters
        ----------
        ID : str
            The identity string to normalize.

        Returns
        -------
        str
            The normalized ID string.
        """
        return ID.replace('_', '-').lower()
    
    def referenceBaseUrl(self) -> str:
        """
        Overrides BaseExternalDatabase.referenceBaseUrl().
        """
        return self.referenceBaseURL

class LabDatabase(BaseExternalDatabase):
    """
    The class for LabDatabase database.
    """
    requestRouterMap = {
        'backbone': 'BackboneByID', 
        'part': 'PartByID', 
        'plasmid': 'PlasmidByID'
    }
    partFunctionalityMap = {
        1: 'promoter', 
        2: 'CDS', 
        3: 'terminator', 
        4: 'RBS', 
        5: 'promoter'
    }
    
    def __init__(self, name: str = 'LabDatabase', 
                 config: ExternalDatabaseConfig = ExternalDatabaseConfig()):
        """
        Overrides IgemPartDatabase.__init__().
        """
        super().__init__(name, config)
    
    def availableNamespaces(self) -> list[str]:
        """
        Overrides BaseExternalDatabase.namepsace().
        """
        return ['backbone', 'part', 'plasmid']
    
    def getItem(self, ID: str) -> Item:
        """
        Overrides BaseExternalDatabase.getItem().
        """
        namespace = self.namespace
        if namespace not in self.availableNamespaces():
            raise NamespaceInvalidException(self.name, namespace)
        
        URL = '{}/{}?ID={}'.format(self.baseURL, 
                                   self.requestRouterMap[namespace], ID)
        try:
            response = requests.get(URL)
        except requests.RequestException:
            raise DatabaseInaccessibleException(self.name, URL)
        if response.status_code == 404:
            raise ItemNotFoundException(self.name, ID)
        
        try:
            response = response.json()
        except requests.exceptions.InvalidJSONError:
            raise DatabaseResponseInvalidException(self.name, str(response))
        if type(response) != list:
            raise DatabaseResponseInvalidException(self.name, str(response))
        
        if len(response) == 0:
            raise ItemNotFoundException(self.name, ID)
        response = response[0]
        
        try:
            if namespace == 'part':
                partType = response['type']
                if partType not in self.partFunctionalityMap:
                    raise ItemPropertyInvalidException(self.name, ID, 'type', 
                                                       partType)
                properties = [
                    ItemProperty('name', response['name']), 
                    ItemProperty('alias', response['alias'] or ''), 
                    ItemProperty('functionality', 
                                 self.partFunctionalityMap[partType]), 
                    ItemProperty('sequence', response['level0sequence']), 
                    ItemProperty('note', response['note'] or '')
                ]
            elif namespace == 'plasmid':
                properties = [
                    ItemProperty('name', response['name']), 
                    ItemProperty('alias', response['alias'] or ''), 
                    ItemProperty('sequence', response['sequenceconfirm']), 
                    ItemProperty('note', response['note'] or '')
                ]
                
                # Download the sequence file from a specific endpoint
                fileURL = '{}/downloadPlasmidMap/{}'.format(
                                                    self.referenceBaseURL, ID)
                try:
                    response = requests.get(fileURL)
                except requests.RequestException:
                    raise DatabaseInaccessibleException(self.name, fileURL)
                if response.status_code == 404:
                    raise ItemPropertyInvalidException(self.name, ID, 
                                                       'PlasmidMap', '')
                tempFilename = tempfile.mktemp(suffix = '.gb')
                try:
                    with open(tempFilename, 'wb') as tempFile:
                        tempFile.write(response.content)
                except Exception:
                    os.remove(tempFilename)
                    raise ItemProcessingException(self.name, ID)
                properties.append(ItemProperty('fileformat', 'Genbank'))
                properties.append(ItemProperty('filename', tempFilename))
            else:
                properties = [
                    ItemProperty('name', response['name']), 
                    ItemProperty('alias', response['alias']), 
                    ItemProperty('sequence', response['sequence']), 
                    ItemProperty('note', response['notes'])
                ]
        except KeyError as e:
            raise ItemMissingPropertyException(self.name,ID,e.args[0])
        
        references = [ItemReference('Database', namespace, ID)]
        
        return Item(ID, properties, references)
    
    def referenceBaseUrl(self) -> str:
        """
        Overrides BaseExternalDatabase.referenceBaseUrl().
        """
        return self.referenceBaseURL
