#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Created on Sun May 31 11:44:17 2026
@author: Tz Wang <wangtianze23@mails.ucas.ac.cn>
"""


class ExternalDatabaseConfig:
    """
    The container class holding the configuration for external databases.
    """
    def __init__(self, name: str = '', importingBaseURL: str = '', 
                 referenceBaseURL: str = ''):
        """
        Initialize a ExternalDatabaseConfig object.

        Parameters
        ----------
        name : str
            The name of the database. The default is an empty string.
        importingBaseURL : str, optional
            The base URL for importing items from the database.
            The default is an empty string.
        referenceBaseURL : str, optional
            The base URL for generating reference for items in the database.
            The default is an empty string.

        Returns
        -------
        None.
        """
        self.name = name
        self.importingBaseURL = importingBaseURL
        self.referenceBaseURL = referenceBaseURL
