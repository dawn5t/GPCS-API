#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Created on Fri Jun 12 17:55:59 2026
@author: Tz Wang <wangtianze23@mails.ucas.ac.cn>
"""

import io
from rdflib import Graph, Namespace, Literal, URIRef
from rdflib.namespace import DC, RDF, XSD
from rdflib.plugins.parsers.RDFVOC import RDFVOC
from rdflib.plugins.serializers.rdfxml import PrettyXMLSerializer
from rdflib.plugins.serializers.xmlwriter import XMLWriter
from rdflib.term import Identifier


SBOL = Namespace('http://sbols.org/v3#')
PROV = Namespace('https://www.w3.org/ns/prov#')
OM = Namespace('http://www.ontology-of-units-of-measure.org/resource/om-2/')


class Identified:
    """
    The base class for all SBOL objects identified by IRIs.
    """
    className = ''
    
    def __init__(self, graph: Graph, displayId: str, namespace: str, 
                 local: str = ''):
        self.displayId = displayId
        self.namespace = namespace.rstrip('/')
        self.local = local
        self.node = URIRef(self.IRI())
        self.graph = graph
        self.graph.add((self.node, SBOL['displayId'], 
                        Literal(displayId, datatype = XSD.string)))
        self.graph.add((self.node, RDF['type'], SBOL[self.className]))
    
    def ID(self) -> str:
        return '{}/{}'.format(self.local, self.displayId)
    
    def IRI(self) -> str:
        return '{}/{}'.format(self.namespace, 
                              self.displayId if len(self.local) == 0 
                              else '{}/{}'.format(self.local, self.displayId))
    
    def addType(self, typeIRI: str):
        self.graph.add((self.node, SBOL['type'], URIRef(typeIRI)))
    
    def setName(self, name: str):
        self.graph.set((self.node, SBOL['name'], 
                       Literal(name, datatype = XSD.string)))
    
    def setDescription(self, description: str):
        self.graph.set((self.node, SBOL['description'], 
                       Literal(description, datatype = XSD.string)))
    
    def setDerivedFrom(self, IRI: str):
        self.graph.set((self.node, PROV['wasDerivedFrom'], URIRef(IRI)))
    
    def setGeneratedBy(self, IRI: str):
        self.graph.set((self.node, PROV['wasGeneratedBy'], URIRef(IRI)))
    
    def setHasMeasure(self, IRI: str):
        self.graph.set((self.node, OM['hasMeasure'], URIRef(IRI)))

class TopLevel(Identified):
    """
    The class for top-level SBOL objects in an SBOL document.
    """
    def __init__(self, graph: Graph, displayId: str, namespace: str, 
                 local: str = ''):
        super().__init__(graph, displayId, namespace, local = local)
        self.graph.add((self.node, SBOL['hasNamespace'], URIRef(namespace)))

class Sequence(TopLevel):
    """
    The class representing a biological sequence.
    """
    className = 'Sequence'
    encodingFormatMap = {
        'nucleotide': 'https://identifiers.org/edam:format_1207',
        'protein': 'https://identifiers.org/edam:format_1208',
        'smiles': 'https://identifiers.org/edam:format_1196'
    }
    
    def setEncoding(self, encoding: str):
        encoding = encoding.lower()
        if encoding in self.encodingFormatMap:
            encoding = self.encodingFormatMap[encoding]
        else:
            encoding = self.encodingFormatMap['nucleotide']
        self.graph.add((self.node, SBOL['encoding'], URIRef(encoding)))
    
    def setElements(self, elements: str):
        if len(elements) > 0:
            self.graph.add((self.node, SBOL['elements'], 
                           Literal(elements, datatype = XSD.string)))

class LocationRange(Identified):
    """
    The class representing a feature associated with a component.
    """
    className = 'Range'
    
    orientationMap = {
        'forward': 'https://identifiers.org/SO:0001030', 
        'reverse': 'https://identifiers.org/SO:0001031'
    }
    
    def __init__(self, graph: Graph, displayId: str, namespace: str, 
                 start: int, end: int, sequence: Sequence, 
                 orientation: str = 'forward', local: str = ''):
        super().__init__(graph, displayId, namespace, local = local)
        self.start = start
        self.end = end
        self.graph.set((self.node, SBOL['hasSequence'], sequence.node))
        if orientation in self.orientationMap:
            orientationIRI = self.orientationMap[orientation]
        else:
            orientationIRI = self.orientationMap['forward']
        self.graph.set((self.node, SBOL['orientation'], 
                        URIRef(orientationIRI)))

class Feature(Identified):
    """
    The virtual class representing a feature associated with a component.
    """
    def addRole(self, roleIRI: str):
        self.graph.add((self.node, SBOL['role'], URIRef(roleIRI)))

class SequenceFeature(Feature):
    """
    The class representing a feature on a sequence associated with a component.
    """
    className = 'SequenceFeature'
    
    def addAnnotation(self, annotation: str):
        self.graph.add((self.node, DC['description'], Literal(annotation)))
    
    def addLocation(self, locationRange: LocationRange):
        self.graph.add((self.node, SBOL['hasLocation'], locationRange.node))

class Component(TopLevel):
    """
    The class representing a biological component/part.
    """
    className = 'Component'
    
    def addFeature(self, feature: Feature):
        self.graph.add((self.node, SBOL['hasFeature'], feature.node))
    
    def addRole(self, roleIRI: str):
        self.graph.add((self.node, SBOL['role'], URIRef(roleIRI)))
    
    def addSequence(self, sequence: Sequence):
        self.graph.add((self.node, SBOL['hasSequence'], sequence.node))

class SbolDocument:
    """
    The class for manipulating nodes (entities) in a SBOL document.
    """
    def __init__(self, namespace: str = 'http://sbols.org/v3#'):
        """
        Initialize a SbolDocument object.

        Parameters
        ----------
        namespace : str, optional
            The namespace to which all identified object shall attach.
            The default is 'http://sbols.org/v3#'.

        Returns
        -------
        None.
        """
        self.graph = Graph(base = namespace)
        self.graph.bind('sbol', SBOL)
        self.graph.bind('prov', PROV)
        self.graph.bind('rdf', RDF)
        self.namespace = namespace
    
    def addComponent(self, displayId: str, name: str, entityType: str, 
                     local: str = '', role: str = '', description: str = '') \
                    -> Component:
        """
        Create a Component object.
        
        Parameters
        ----------
        displayId : str
            The displayed identifier for the component.
        name : str
            The name of the component.
        entityType : str
            The IRI of the SBO type of the component.
        local: str, optional
            The local (subdirectory) part of IRI of the component.
            The default is an empty string.
        role : str, optional
            The IRI of the SO role of the component.
            The default is an empty string, i.e. no known SO role.
        description : str, optional
            The description of the component.
            The default is an empty string.
        
        Returns
        -------
        Component
            A new Component object.
        """
        component = Component(self.graph, displayId, self.namespace, 
                              local = local)
        component.setName(name)
        component.addType(entityType)
        if len(role) > 0:
            component.addRole(role)
        if len(description) > 0:
            component.setDescription(description)
        return component
    
    def addSequence(self, displayId: str, elements: str, local: str = '', 
                    encoding: str = 'nucleotide') -> Sequence:
        """
        Create a Sequence object.
        
        Parameters
        ----------
        displayId : str
            The displayed identifier for the sequence.
        elements : str
            The sequence string.
        local: str, optional
            The local (subdirectory) part of IRI of the sequence.
            The default is an empty string.
        encoding : str, optional
            An IRI indicating the encoding schema.
            The default is 'nucleotide'.
        
        Returns
        -------
        Sequence
            A new Sequence object.
        """
        sequence = Sequence(self.graph, displayId, self.namespace, local=local)
        sequence.setEncoding(encoding)
        sequence.setElements(elements.upper().replace(' ','').replace('\n',''))
        return sequence
    
    def addSequenceFeature(self, component: Component, sequence: Sequence, 
                           start: int, end: int, annotation: str):
        feature = SequenceFeature(self.graph, 'loc_{}_{}'.format(start, end), 
                                  self.namespace, 
                                  local = 
                                  '{}/sequencefeature'.format(component.ID()))
        feature.addAnnotation(annotation)
        
        location = LocationRange(self.graph, '1', self.namespace, start, end, 
                                 sequence, local = feature.ID())
        feature.addLocation(location)
        
        component.addFeature(feature)
    
    def toXML(self) -> str:
        """
        Serialize the graph to RDF/XML format.
        
        Returns
        -------
        str
            The serialized RDF/XML string.
        """
        serializer = SbolXmlSerializer(self.graph)
        stream = io.BytesIO()
        serializer.serialize(stream)
        return stream.getvalue().decode('utf-8')
    
    def toTurtle(self) -> str:
        """
        Serialize the graph to Turtle format.
        
        Returns
        -------
        str
            The serialized Turtle string.
        """
        return self.graph.serialize(format = 'turtle')
    
    def toNTriples(self) -> str:
        """
        Serialize the graph to N-Triples format.
        
        Returns
        -------
        str
            The serialized N-Triples string.
        """
        return self.graph.serialize(format = 'nt')

class SbolXmlSerializer(PrettyXMLSerializer):
    """
    The class for serializing a SBOL graph into RDF/XML.
    """
    XMLBASE = "http://www.w3.org/XML/1998/namespacebase"
    
    def relativize(self, URI):
        """
        Overrides PrettyXMLSerializer.relativize().
        """
        return super().relativize(URI).lstrip('/')
    
    def serialize(self, stream: io.BytesIO, base: str = None,
                  encoding: str = 'utf-8', **kwargs):
        """
        Overrides PrettyXMLSerializer.serialize().
        """
        self._PrettyXMLSerializer__serialized = {}
        
        if base is not None:
            self.base = base
        elif self.store.base is not None:
            self.base = self.store.base
        
        self.max_depth = max(kwargs.get("max_depth", 10), 1)
        
        self.nm = self.store.namespace_manager
        namespaces = {"rdf": RDF}
        for predicate in set(self.store.predicates()):
            prefix, namespace, _ = self.nm.compute_qname_strict(predicate)
            namespaces[prefix] = namespace
        for object in self.store.objects(None, RDF.type):
            prefix, namespace, _ = self.nm.compute_qname_strict(predicate)
            namespaces[prefix] = namespace
        
        self.writer = XMLWriter(stream, self.nm, encoding = encoding)
        self.writer.push(RDFVOC['RDF'])
        self.writer.attribute(self.XMLBASE, kwargs.get("xml_base", self.base))
        self.writer.namespaces(namespaces.items())
        
        for subject in self.store.subjects():
            if (None, None, subject) in self.store:
                if (subject, None, subject) in self.store:
                    self.subject(subject, 1)
            else:
                self.subject(subject, 1)
        
        self.writer.pop(RDFVOC['RDF'])
        
        del self._PrettyXMLSerializer__serialized

    def subject(self, subject: Identifier, depth: int = 1):
        """
        Overrides PrettyXMLSerializer.subject().
        """
        if subject in self._PrettyXMLSerializer__serialized:
            return
        self._PrettyXMLSerializer__serialized[subject] = 1
        
        nodeType = next(iter(Y for X,Y in self.store.predicate_objects(subject)
                             if X == RDF['type']), None)
        if nodeType is None:
            className = 'rdf:Description'
        else:
            className = nodeType
        self.writer.push(className)
        
        self.writer.attribute(RDFVOC['about'], self.relativize(subject))
        
        if (subject, None, None) in self.store:
            for predicate, object in self.store.predicate_objects(subject):
                if predicate == RDF['type'] and object == nodeType:
                    continue
                self.predicate(predicate, object, depth + 1)
        
        self.writer.pop(className)

class SbolBuilder:
    """
    The class for exporting entities from GPCS as SBOL-compatible format.
    """
    partFunctionalityMap = {
        'cds': 'http://identifiers.org/SO:0000316',
        'promoter': 'http://identifiers.org/SO:0000167',
        'rbs': 'http://identifiers.org/SO:0000139',
        'terminator': 'http://identifiers.org/SO:0000141'
    }
    entityTypeMap = {
        'functional_entity': 'https://identifiers.org/SBO:0000241',
        'dna': 'https://identifiers.org/SBO:0000251',
        'protein': 'https://identifiers.org/SBO:0000252',
        'rna': 'https://identifiers.org/SBO:0000250'
    }
    
    def __init__(self, namespace: str = 'http://sbols.org/v3#'):
        """
        Initialize a SbolBuilder object.

        Parameters
        ----------
        namespace : str, optional
            The namespace to which all identified object shall attach.
            The default is 'http://sbols.org/v3#'.

        Returns
        -------
        None.
        """
        self.document = SbolDocument(namespace)
    
    def addPart(self, ID: int, name: str, functionality: str, sequence: str, 
                note: str = '', regions: list[dict] = None):
        """
        Add a genetic part to the internal graph.
        
        Parameters
        ----------
        ID : int
            The ID of the part.
        name : str
            The name of the part.
        functionality : str
            The functionality of the part.
        sequence : str
            The biological sequence associated with the part.
        note : str, optional
            The note for the part.
            The default is an empty string.
        regions : list[dict] or NoneType, optional
            A list of region annotations, or None if no annotation.
            The default is None.
        
        Returns
        -------
        None.
        """
        functionality = functionality.lower()
        entityType = self.entityTypeMap.get(functionality, 
                                            self.entityTypeMap['dna'])
        role = self.partFunctionalityMap.get(functionality, '')
        component = self.document.addComponent('part{}'.format(ID), name, 
                                               entityType, local = 'part', 
                                               role = role, description = note)
        
        sequence = self.document.addSequence('sequence', sequence, 
                                             local = component.ID())
        component.addSequence(sequence)
        
        for region in regions:
            self.document.addSequenceFeature(component, sequence, 
                                             region['start'], region['stop'], 
                                             region['annotation'])
    
    def export(self, fileFormat: str = 'xml') -> str:
        """
        Export the current document into a file of specific format.

        Parameters
        ----------
        fileFormat : str, optional
            A string of either 'xml', 'turtle' or 'ntriples' indicating 
            the format of the target file.
            The default is 'xml'.

        Returns
        -------
        str
            A string representing the serilized content of the document.
        """
        fileFormat = fileFormat.lower()
        if fileFormat == 'turtle':
            return self.document.toTurtle()
        if fileFormat == 'ntriples':
            return self.document.toNTriples()
        return self.document.toXML()
