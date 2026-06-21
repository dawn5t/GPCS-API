#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Created on Thu Jun 18 11:17:11 2026
@author: Tz Wang <wangtianze23@mails.ucas.ac.cn>
"""

from rdflib import Graph, Namespace, Literal, URIRef
from rdflib.namespace import RDF, XSD


OM = Namespace('http://www.ontology-of-units-of-measure.org/resource/om-2/')

class Identified:
    className = ''
    classNamespace = OM
    
    def __init__(self, graph: Graph, IRI: str):
        self.node = URIRef(IRI)
        self.graph = graph
        self.graph.add((self.node, RDF['type'], 
                        self.classNamespace[self.className]))

class Unit(Identified):
    className = 'Unit'
    
    def __init__(self, graph: Graph, IRI: str, symbol: str, label: str):
        super().__init__(graph, IRI)
        self.graph.set((self.node, OM['symbol'], 
                        Literal(symbol, datatype = XSD['string'])))
        self.graph.set((self.node, OM['label'], 
                        Literal(label, datatype = XSD['string'])))
    
    @classmethod
    def fromString(ClassType, unitString: str, graph: Graph) -> "Unit":
        if len(unitString) == 0:
            return Unit(graph, OM['QuantityOfDimensionOneUnit'], '', '1')
        unitString = unitString.lower()
        return ClassType(graph, OM[unitString], unitString, unitString)

class Measure(Identified):
    className = 'Measure'
    
    def __init__(self, graph: Graph, IRI: str, numericValue: float, 
                 unit: Unit):
        super().__init__(graph, IRI)
        self.graph.add((self.node, OM['hasNumericValue'], 
                        Literal(numericValue, datatype = XSD['float'])))
        self.graph.add((self.node, OM['hasUnit'], unit.node))
