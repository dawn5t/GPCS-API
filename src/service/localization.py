#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Created on Mon Jan 19 16:53:39 2026
@author: Tz Wang <wangtianze23@mails.ucas.ac.cn>
"""

import gettext


class Translation:
    def __init__(self, locale: str = '', localeDir: str = '../locale'):
        try:
            service = gettext.translation('GPCS_API', localeDir, [locale])
            self.translator = service.gettext
        except FileNotFoundError:
            self.translator = lambda X: X
    
    def getTranslator(self) -> object:
        return self.translator
