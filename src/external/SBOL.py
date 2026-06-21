#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Created on Fri Jun 12 17:55:59 2026
@author: Tz Wang <wangtianze23@mails.ucas.ac.cn>
"""

import io
from rdflib import Graph, Namespace, Literal, URIRef
from rdflib.namespace import DCTERMS, PROV, RDF, XSD
from rdflib.plugins.parsers.RDFVOC import RDFVOC
from rdflib.plugins.serializers.rdfxml import PrettyXMLSerializer
from rdflib.plugins.serializers.xmlwriter import XMLWriter
from rdflib.term import Identifier
from .Measure import OM, Measure as OmMeasure, Unit as OmUnit


SBOL = Namespace('http://sbols.org/v3#')

class Measure(OmMeasure):
    """
    The class that extends the OM Measure class in the SBOL namespace.
    """
    def addType(self, typeIRI: str):
        self.graph.add((self.node, SBOL['type'], URIRef(typeIRI)))

class Unit(OmUnit):
    """
    The class that extends the OM Unit class in the SBOL namespace.
    """
    def __init__(self, graph: Graph, IRI: str, symbol: str, label: str):
        super().__init__(graph, IRI, symbol, label)
        self.graph.set((self.node, SBOL['name'], 
                       Literal(label, datatype = XSD['string'])))

class Identified:
    """
    The base class for all SBOL objects identified by IRIs.
    """
    className = ''
    classNamespace = SBOL
    
    def __init__(self, graph: Graph, displayId: str, namespace: str, 
                 local: str = ''):
        self.displayId = displayId
        self.namespace = namespace.rstrip('/')
        self.local = local
        self.node = URIRef(self.IRI())
        self.graph = graph
        self.graph.set((self.node, SBOL['displayId'], 
                        Literal(displayId, datatype = XSD['string'])))
        self.graph.set((self.node, RDF['type'], 
                        self.classNamespace[self.className]))
    
    def ID(self) -> str:
        return '{}/{}'.format(self.local, self.displayId)
    
    def IRI(self) -> str:
        return '{}/{}'.format(self.namespace, 
                              self.displayId if len(self.local) == 0 
                              else '{}/{}'.format(self.local, self.displayId))
    
    def addMeasure(self, measure: Measure):
        self.graph.set((self.node, SBOL['hasMeasure'], measure.node))
    
    def setName(self, name: str):
        self.graph.set((self.node, SBOL['name'], 
                       Literal(name, datatype = XSD['string'])))
    
    def setDescription(self, description: str):
        self.graph.set((self.node, SBOL['description'], 
                       Literal(description, datatype = XSD['string'])))
    
    def setDerivedFrom(self, IRI: str):
        self.graph.set((self.node, PROV['wasDerivedFrom'], URIRef(IRI)))
    
    def setGeneratedBy(self, IRI: str):
        self.graph.set((self.node, PROV['wasGeneratedBy'], URIRef(IRI)))

class TopLevel(Identified):
    """
    The class for top-level SBOL objects in an SBOL document.
    """
    def __init__(self, graph: Graph, displayId: str, namespace: str, 
                 local: str = ''):
        super().__init__(graph, displayId, namespace, local = local)
        self.graph.set((self.node, SBOL['hasNamespace'], URIRef(namespace)))
        self.attachments = []
    
    def attach(self, attachment: "Attachment"):
        self.graph.add((self.node, SBOL['hasAttachment'], attachment.node))
        self.attachments.append(attachment)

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
        self.graph.set((self.node, SBOL['encoding'], URIRef(encoding)))
    
    def setElements(self, elements: str):
        if len(elements) > 0:
            self.graph.set((self.node, SBOL['elements'], 
                           Literal(elements, datatype = XSD['string'])))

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
        self.graph.add((self.node, DCTERMS['description'], 
                        Literal(annotation, datatype = XSD['string'])))
    
    def addLocation(self, locationRange: LocationRange):
        self.graph.add((self.node, SBOL['hasLocation'], locationRange.node))

class Participation(Identified):
    """
    The class representing a participant of a SBOL interation.
    """
    className = 'Participation'
    
    def addRole(self, roleIRI: str):
        self.graph.add((self.node, SBOL['role'], URIRef(roleIRI)))
    
    def setParticipant(self, feature: Feature):
        self.graph.set((self.node, SBOL['hasParticipant'], feature.node))

class Interaction(Identified):
    """
    The class representing an interaction among subcomponents within 
    a SBOL component.
    """
    className = 'Interaction'
    
    def addType(self, typeIRI: str):
        self.graph.add((self.node, SBOL['type'], URIRef(typeIRI)))
    
    def attachParticipation(self, participant: Participation):
        self.graph.add((self.node, SBOL['hasParticipation'], participant.node))

class SubComponent(Feature):
    """
    The class representing a subcomponent within a component hierarchy.
    """
    className = 'SubComponent'
    
    def __init__(self, graph: Graph, displayId: str, namespace: str, 
                 instanceComponent: "Component", local: str = ''):
        super().__init__(graph, displayId, namespace, local = local)
        self.graph.set((self.node, SBOL['instanceOf'], instanceComponent.node))
    
    def setRoleIntegration(self, roleIntegrationIRI: str):
        """
        Set the roleIntegration property.
        
        Parameters
        ----------
        roleIntegration : str
            The IRI for role integration (overrideRoles or mergeRoles).
        """
        self.graph.set((self.node, SBOL['roleIntegration'], 
                        URIRef(roleIntegrationIRI)))

class Component(TopLevel):
    """
    The class representing a biological component/part.
    """
    className = 'Component'
    
    def __init__(self, graph: Graph, displayId: str, namespace: str, 
                 local: str = ''):
        super().__init__(graph, displayId, namespace, local = local)
        self.interactions = []
        self.sequences = []
        self.sequenceFeatures = []
        self.subcomponents = []
    
    def addInteraction(self, typeIRI: str, participants: list[Feature]) \
                      -> Interaction:
        """
        Add an Interaction object to the component.
        
        Parameters
        ----------
        typeIRI : str
            The IRI of the type of the interaction.
        participants : list[Feature]
            A list of SBOL features that participate in the interaction.
        
        Returns
        -------
        Interaction
            An Interaction object created and attached to the component.
        """
        interaction = Interaction(self.graph, str(len(self.interactions) + 1), 
                                  self.namespace, 
                                  local = '{}/interaction'.format(self.ID()))
        interaction.addType(typeIRI)
        
        for i, participant in enumerate(participants):
            participation = Participation(self.graph, str(i + 1), 
                                          self.namespace, 
                                          local = interaction.ID())
            participation.setParticipant(participant)
            interaction.attachParticipation(participation)
        
        self.graph.add((self.node, SBOL['hasInteraction'], interaction.node))
        self.interactions.append(interaction)
        
        return interaction
    
    def addRole(self, roleIRI: str):
        self.graph.add((self.node, SBOL['role'], URIRef(roleIRI)))
    
    def addSequenceFeature(self, sequence: Sequence, start: int, end: int, 
                           annotation: str):
        """
        Add a SequenceFeature object to the component.
        
        Parameters
        ----------
        sequence : Sequence
            The SBOL sequence which the feature annotates.
        start : int
            The index of the start position along the sequence.
        start : int
            The index of the stop position along the sequence.
        annotation : str
            The text annotation associated with the feature.
        
        Returns
        -------
        SequenceFeature
            A SequenceFeature object created and attached to the component.
        """
        feature = SequenceFeature(self.graph, 
                                  str(len(self.sequenceFeatures) + 1), 
                                  self.namespace, 
                                  local = 
                                  '{}/sequencefeature'.format(self.ID()))
        feature.addAnnotation(annotation)
        
        location = LocationRange(self.graph, '1', self.namespace, start, end, 
                                 sequence, local = feature.ID())
        feature.addLocation(location)
        
        self.attachFeature(feature)
        self.sequenceFeatures.append(feature)
        
        return feature
    
    def addSubComponent(self, name: str, instance: "Component")->SubComponent:
        """
        Create a SubComponent object.
        
        Parameters
        ----------
        name : str
            The name of the subcomponent.
        instance : Component
            The Component of which the subcomponent is attached to.
        local: str, optional
            The local (subdirectory) part of IRI of the subcomponent.
            The default is an empty string.
        
        Returns
        -------
        SubComponent
            A new SubComponent object.
        """
        feature = SubComponent(self.graph, str(len(self.subcomponents) + 1), 
                               self.namespace, instance, 
                               local = '{}/subcomponent'.format(self.ID()))
        feature.setName(name)
        
        self.attachFeature(feature)
        self.subcomponents.append(feature)
        
        return feature
    
    def addType(self, typeIRI: str):
        self.graph.add((self.node, SBOL['type'], URIRef(typeIRI)))
    
    def attachFeature(self, feature: Feature):
        """
        Attach a Feature object to the component.
        
        Parameters
        ----------
        feature: Feature
            A SBOL feature to attach to the component.
        
        Returns
        -------
        None.
        """
        self.graph.add((self.node, SBOL['hasFeature'], feature.node))
    
    def attachSequence(self, sequence: Sequence):
        """
        Attach a Sequence object to the component.
        
        Parameters
        ----------
        sequence : Sequence
            The SBOL sequence to associate with the component.
        
        Returns
        -------
        None.
        """
        self.graph.add((self.node, SBOL['hasSequence'], sequence.node))

class Attachment(TopLevel):
    """
    The class representing a reference to external resources.
    """
    className = 'Attachment'
    
    def __init__(self, graph: Graph, displayId: str, namespace: str, 
                 sourceIRI: str, local: str = ''):
        super().__init__(graph, displayId, namespace, local = local)
        self.graph.set((self.node, SBOL['source'], URIRef(sourceIRI)))
    
    def setFormat(self, formatIRI: str):
        self.graph.set((self.node, SBOL['format'], URIRef(formatIRI)))
        
    def setSize(self, size: int):
        self.graph.set((self.node, SBOL['size'], 
                        Literal(size, datatype = XSD['long'])))
        
    def setHash(self, algorithm: str, result: str):
        self.graph.set((self.node, SBOL['hashAlgorithm'], 
                        Literal(algorithm, datatype = XSD['string'])))
        self.graph.set((self.node, SBOL['hash'], 
                        Literal(result, datatype = XSD['string'])))

class Collection(TopLevel):
    """
    The class representing a collection that groups TopLevel objects.
    """
    className = 'Collection'
    
    def addMember(self, member: TopLevel):
        """
        Add a member to the collection.
        
        Parameters
        ----------
        member : TopLevel
            A TopLevel object to include in the collection.
        """
        self.graph.add((self.node, SBOL['member'], member.node))

class ExperimentalData(TopLevel):
    """
    The class representing a measurement record in an experimental dataset.
    """
    className = 'ExperimentalData'
    
    def __init__(self, graph: Graph, displayId: str, namespace: str, 
                 measure: Measure, local: str = ''):
        super().__init__(graph, displayId, namespace, local = local)
        self.addMeasure(measure)
    
    def setActivity(self, activity: "Activity"):
        self.graph.set((self.node, PROV['wasGeneratedBy'], activity.node))

class Experiment(Collection):
    """
    The class representing an experiment as a Collection subclass.
    """
    className = 'Experiment'
    
    def __init__(self, graph: Graph, displayId: str, namespace: str, 
                 local: str = ''):
        super().__init__(graph, displayId, namespace, local = local)
        self.data = []
    
    def addMember(self, member: ExperimentalData):
        """
        Overrides Collection.addMember().
        """
        super().addMember(member)
        self.data.append(member)

class Agent(TopLevel):
    """
    The class representing a provenance agent (e.g., author/researcher).
    """
    className = 'Agent'
    classNamespace = PROV

class Plan(TopLevel):
    """
    The class representing an activity plan.
    """
    className = 'Plan'
    classNamespace = PROV
    
    def addStep(self, index: int, name: str, description: str = ''):
        step = URIRef('{}/step/{}'.format(self.ID(), index))
        self.graph.set((step, RDF['type'], 
                        DCTERMS['MethodOfInstruction']))
        self.graph.set((step, DCTERMS['title'], 
                        Literal(name, datatype = XSD['string'])))
        if len(description) > 0:
            self.graph.set((step, SBOL['description'], 
                            Literal(description, datatype = XSD['string'])))
        self.graph.add((self.node, DCTERMS['instructionalMethod'], step))
    
    def setAuthor(self, author: str):
        self.graph.add((self.node, DCTERMS['creator'], 
                        Literal(author, datatype = XSD['string'])))
    
    def setDate(self, date: str):
        self.graph.add((self.node, DCTERMS['date'], 
                        Literal(date, datatype = XSD['date'])))
    
    def setName(self, name: str):
        self.graph.add((self.node, DCTERMS['title'], 
                        Literal(name, datatype = XSD['string'])))

class Association(Identified):
    """
    The class representing an association of provenance.
    """
    className = 'Association'
    classNamespace = PROV
    
    def __init__(self, graph: Graph, displayId: str, namespace: str, 
                 agent: Agent, local: str = ''):
        super().__init__(graph, displayId, namespace, local = local)
        self.graph.set((self.node, PROV['agent'], agent.node))
    
    def addRole(self, roleIRI: str):
        self.graph.add((self.node, PROV['hadRole'], URIRef(roleIRI)))
    
    def setPlan(self, planIRI: str):
        self.graph.set((self.node, PROV['hadPlan'], planIRI))

class Usage(Identified):
    """
    The class representing an association of provenance.
    """
    className = 'Association'
    classNamespace = PROV
    
    def __init__(self, graph: Graph, displayId: str, namespace: str, 
                 entityIRI: str, local: str = ''):
        super().__init__(graph, displayId, namespace, local = local)
        self.graph.set((self.node, PROV['entity'], entityIRI))
    
    def addRole(self, roleIRI: str):
        self.graph.add((self.node, PROV['hadRole'], URIRef(roleIRI)))

class Activity(TopLevel):
    """
    The class representing a provenance activity.
    """
    className = 'Activity'
    classNamespace = PROV
    
    def addAssociation(self, agent: Agent, roleIRI: str = '', 
                       planIRI: str = ''):
        """
        Add an association to the activity.

        Parameters
        ----------
        association : Association
            DESCRIPTION.
        agent : Agent
            The agent that performed the activity.
        roleIRI : str, optional
            The IRI of the role of the association.
            The default is an empty string, i.e. no known role.
        planIRI : str, optional
            The IRI of the plan for the association.
            The default is an empty string, i.e. no associated plan.

        Returns
        -------
        None.
        """
        association = Association(self.graph, 'association', self.namespace, 
                                  agent, local = self.ID())
        if len(roleIRI) > 0:
            association.addRole(roleIRI)
        if len(planIRI) > 0:
            association.setPlan(planIRI)
        
        self.graph.add((self.node, PROV['qualifiedAssociation'], 
                        association.node))
    
    def addQualifiedUsage(self, displayId: str, entityIRI: str, roleIRI: str):
        usage = Usage(self.graph, displayId, self.namespace, entityIRI, 
                      local = '{}/usage'.format(self.ID()))
        usage.addRole(roleIRI)
        self.graph.add((self.node, PROV['qualifiedUsage'], usage.node))
    
    def setStartingTime(self, time: str):
        """
        Add the starting time of the activity.
        
        Parameters
        ----------
        time : str
            The datetime string (ISO format).
        """
        self.graph.add((self.node, PROV['startedAtTime'], 
                        Literal(time, datatype = XSD['dateTime'])))
    
    def setEndingTime(self, time: str):
        """
        Add the ending time of the activity.
        
        Parameters
        ----------
        time : str
            The datetime string (ISO format).
        """
        self.graph.add((self.node, PROV['endedAtTime'], 
                        Literal(time, datatype = XSD['dateTime'])))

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
        self.graph.bind('dcterms', DCTERMS)
        self.graph.bind('om', OM)
        self.graph.bind('prov', PROV)
        self.graph.bind('rdf', RDF)
        self.graph.bind('sbol', SBOL)
        self.namespace = namespace
    
    def addCollection(self, displayId: str, name: str, members: list[TopLevel],
                      local: str = '') -> Collection:
        """
        Create a Collection object.
        
        Parameters
        ----------
        displayId : str
            The displayed identifier for the collection.
        name : str
            The name of the collection.
        memberIRIs : list[str] or NoneType, optional
            A list of IRIs to be added as members of the collection.
            The default is None.
        local: str, optional
            The local (subdirectory) part of IRI.
            The default is an empty string.
        
        Returns
        -------
        Collection
            A new Collection object attached to the document.
        """
        collection = Collection(self.graph, displayId, self.namespace, 
                                local = local)
        collection.setName(name)
        for member in members:
            collection.addMember(member)
        return collection
    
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
            A new Component object attached to the document.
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
    
    def addExperiment(self, displayId: str, name: str, 
                      local: str = '') -> Experiment:
        """
        Create an Experiment object.
        
        Parameters
        ----------
        displayId : str
            The displayed identifier for the collection.
        name : str
            The name of the collection.
        memberIRIs : list[str] or NoneType, optional
            A list of IRIs to be added as members of the collection.
            The default is None.
        local: str, optional
            The local (subdirectory) part of IRI.
            The default is an empty string.
        
        Returns
        -------
        Collection
            A new Collection object attached to the document.
        """
        experiment = Experiment(self.graph, displayId, self.namespace, 
                                local = local)
        experiment.setName(name)
        return experiment
    
    def addExperimentalData(self, displayId: str, name: str, value: float, 
                            local: str = '', unit: str = '') \
                           -> ExperimentalData:
        """
        Create an ExperimentalData object.
        
        Parameters
        ----------
        name : str
            The name of the measured quantity.
        value : float
            The numerical value of the measurement.
        local: str, optional
            The local (subdirectory) part of IRI of the data.
            The default is an empty string.
        unit : str, optional
            The unit of the measurement.
            The default is an empty string.
        
        Returns
        -------
        ExperimentalData
            A new ExperimentalData object attached to the document.
        """
        measure = Measure(self.graph, 
                          '{}/{}'.format(self.namespace, 
                                         displayId if len(local) == 0 
                                         else '{}/{}'.format(local,displayId)),
                          value, Unit.fromString(unit, self.graph))
        data = ExperimentalData(self.graph, displayId, self.namespace, measure,
                                local = local)
        return data
    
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
            A new Sequence object attached to the document.
        """
        sequence = Sequence(self.graph, displayId, self.namespace, local=local)
        sequence.setEncoding(encoding)
        sequence.setElements(elements.upper().replace(' ','').replace('\n',''))
        return sequence
    
    def addAgent(self, displayId: str, name: str, local: str = '') -> Agent:
        """
        Create an Agent object.
        
        Parameters
        ----------
        displayId : str
            The displayed identifier for the agent representing a person or 
            an organization.
        name : str
            The name of the agent.
        local: str, optional
            The local (subdirectory) part of IRI of the agent.
            The default is an empty string.
        
        Returns
        -------
        Agent
            A new Agent object attached to the document.
        """
        agent = Agent(self.graph, displayId, self.namespace, local = local)
        agent.setName(name)
        return agent
    
    def addPlan(self, displayId: str, name: str, date: str, author: str, 
                steps: list[dict[str]], local: str = '') -> Plan:
        """
        Create a Plan object.

        Parameters
        ----------
        displayId : str
            The displayed identifier for the plan.
        name : str
            The name of the plan.
        date : str
            The creation date of the plan.
        author : str
            The author of the plan
        steps : list[dict[str]]
            A list of dictionaries of strings pointing to string representing 
            the descriptions for each operating step involved in the plan.
        local : str, optional
            The local (subdirectory) part of IRI of the plan.
            The default is an empty string.

        Returns
        -------
        Plan
            A new Plan object attached to the document.
        """
        plan = Plan(self.graph, displayId, self.namespace, local = local)
        plan.setName(name)
        plan.setDate(date)
        plan.setAuthor(author)
        
        stepCount = 0
        for step in steps:
            if 'name' in step:
                stepCount += 1
                plan.addStep(stepCount, step['name'], 
                             step.get('description', ''))
        
        return plan
    
    def addActivity(self, displayId: str, name: str, local: str = '', 
                    startTime: str = '') -> Activity:
        """
        Create an Activity object for provenance tracking.
        
        Parameters
        ----------
        displayId : str
            The displayed identifier for the activity.
        name : str
            The name of the activity.
        local : str, optional
            The local (subdirectory) part of IRI of the activity.
            The default is an empty string.
        startTime : str, optional
            The start time of the activity (ISO 8601 format).
            The default is an empty string.
        
        Returns
        -------
        Activity
            A new Activity object attached to the document.
        """
        activity = Activity(self.graph, displayId, self.namespace, local=local)
        activity.setName(name)
        if len(startTime) > 0:
            activity.setStartingTime(startTime)
        
        return activity
    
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
            prefix, namespace, _ = self.nm.compute_qname_strict(object)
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
    contextTypeMap = {
        'replication': 'dna',
        'transcription': 'dna',
        'translation': 'rna'
    }
    contextUnitTypeMap = contextTypeMap
    entityTypeMap = {
        'functional compartment': 'https://identifiers.org/SBO:0000289',
        'physical compartment': 'https://identifiers.org/SBO:0000290',
        'functional entity': 'https://identifiers.org/SBO:0000241',
        'dna': 'https://identifiers.org/SBO:0000251',
        'protein': 'https://identifiers.org/SBO:0000252',
        'rna': 'https://identifiers.org/SBO:0000250'
    }
    interactionTypeMap = {
        'biological process': 'https://identifiers.org/GO:0008150',
        'replication': 'https://identifiers.org/SBO:0000204',
        'transcription': 'https://identifiers.org/SBO:0000183',
        'translation': 'https://identifiers.org/SBO:0000184'
    }
    partFunctionalityMap = {
        'cds': 'http://identifiers.org/SO:0000316',
        'promoter': 'http://identifiers.org/SO:0000167',
        'rbs': 'http://identifiers.org/SO:0000139',
        'terminator': 'http://identifiers.org/SO:0000141'
    }
    unitRoleMap = {
        'replication': 'http://identifiers.org/SO:0000056',
        'transcription': 'http://identifiers.org/SO:0000704',
        'translation': 'http://identifiers.org/SO:0000147'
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
    
    def _addUnit(self, displayId: str, parentComponent: Component, 
                 unit: dict[str, object]) -> SubComponent:
        """
        Recursively add units as SubComponents.
        
        Parameters
        ----------
        parentComponent : Component
            The parent Component to which the SubComponent will be added.
        unit : dict[str, object]
            A dictionary representing a genetic unit whose children are 
            organized in a hierarchical structure.
        
        Returns
        -------
        SubComponent or NoneType
            The created SubComponent, or None if no subunit created.
        """
        name = unit.get('name', '').replace(' ', '_')
        unitType = unit.get('unitType', 'replication')
        entityType = self.entityTypeMap[self.contextUnitTypeMap[unitType]]
        role = self.unitRoleMap[unitType]
        unitComponent = self.document.addComponent(displayId, name, entityType, 
                                                   local = 
                                                   '{}/unit'.format(
                                                       parentComponent.ID()), 
                                                   role = role)
        
        subcomponent = parentComponent.addSubComponent(name, unitComponent)
        subcomponent.setRoleIntegration(SBOL['mergeRoles'])
        
        if 'subunits' in unit and type(unit['subunits']) == list:
            for i, subunit in enumerate(unit['subunits']):
                self._addUnit(str(i + 1), unitComponent, subunit)
        
        return subcomponent
    
    def addContext(self, ID: int, name: str, contextType: str, host: str, 
                   unit: dict[str, object] = None):
        """
        Add a genetic context to the internal graph.
        
        Parameters
        ----------
        ID : int
            The ID of the context.
        name : str
            The name of the context.
        contextType : str
            The type of the context.
        host : str
            The host that provides the context.
        unit : dict[str, object] or NoneType, optional
            A dictionary representing a genetic unit whose children are 
            organized in a hierarchical structure, or None if no associated 
            genetic unit.
            The default is None.
        
        Returns
        -------
        Component
            The Component object representing the context.
        """
        entityType = self.entityTypeMap['functional compartment']
        component = self.document.addComponent('context{}'.format(ID), name, 
                                               entityType, local = 'context')
        
        hostType = self.entityTypeMap['physical compartment']
        hostComponent = self.document.addComponent('host', name, hostType, 
                                                   local = component.ID())
        hostFeature = component.addSubComponent('host', hostComponent)
        
        if unit is not None:
            unitFeature = self._addUnit('1', component, unit)
            if contextType in self.interactionTypeMap:
                interactionType = self.interactionTypeMap[contextType]
            else:
                interactionType = self.interactionTypeMap['biological process']
            component.addInteraction(interactionType, 
                                     [hostFeature, unitFeature])
        
        return component
    
    def addExperiment(self, ID: int, name: str, date: str, author: str, 
                      globalEnvironment: list[dict] = None, 
                      records: list[dict[str, object]] = None, 
                      methodID: int = None):
        """
        Add an experimental dataset to the internal graph.
        
        Parameters
        ----------
        ID : int
            The ID of the experiment.
        name : str
            The name of the experiment.
        date : str
            The date of the experiment.
        author : str
            The author of the experiment.
        globalEnvironment : list[dict] or NoneType, optional
            A list of dictionaries representing global environmental conditions,
            each with 'name' and 'value' keys.
            The default is None.
        records : list[dict[str, object]] or NoneType, optional
            A list of dictionaries representing the details about records 
            included in the dataset, or None if no record.
            The default is None.
        methodID : int or NoneType, optional
            An integer representing the method associated with the experiment,
            or None if no associated method.
            The default is None.
        
        Returns
        -------
        None.
        """
        experiment = self.document.addExperiment('experiment{}'.format(ID), 
                                                 name, 
                                                 local = 'experiment')
        
        authorAgent = self.document.addAgent('author', author, 
                                             local = experiment.ID())
        if methodID is not None:
            plan = URIRef('{}/method/{}'.format(self.document.namespace, 
                                                methodID))
        else:
            plan = ''
        
        if records is not None:
            for i, record in enumerate(records):
                data = self.document.addExperimentalData(record['ID'], 
                                                         record['name'], 
                                                         record['value'], 
                                                         local = 
                                                         '{}/record'.format(
                                                             experiment.ID()), 
                                                         unit = record['unit'])
                
                activity = self.document.addActivity('activity', record['ID'], 
                                                     local = data.ID(), 
                                                     startTime = 
                                                     '{}T00:00:00'.
                                                     format(date))
                activity.addAssociation(authorAgent, SBOL['test'], plan)
                if record['contextID'] is not None:
                    contextID = record['contextID']
                    context = URIRef('{}/context/{}'.
                                     format(self.document.namespace,contextID))
                    activity.addQualifiedUsage('context{}'.format(contextID), 
                                               context, SBOL['build'])
                    data.setDerivedFrom(context)
                if record['partIDs'] is not None:
                    for partID in record['partIDs']:
                        part = URIRef('{}/part/{}'.
                                      format(self.document.namespace, partID))
                        activity.addQualifiedUsage('part{}'.format(partID), 
                                                   part, SBOL['build'])
                
                data.setActivity(activity)
                experiment.addMember(data)

    def addMethod(self, ID: int, name: str, date: str, author: str, 
                  operatingSteps: list[dict[str, str]]):
        """
        Add an experimental method to the internal graph.
        
        Parameters
        ----------
        ID : int
            The ID of the method.
        name : str
            The name of the method.
        date : str
            The date of creation of the method.
        author : str
            The author of the method.
        operatingSteps : list[[str, str]]
            A list of dictionaries of strings pointing to string representing 
            the descriptions for each operating step involved in the method.
        
        Returns
        -------
        None.
        """
        self.document.addPlan('method_{}'.format(ID), name, date, author, 
                              operatingSteps, local = 'method')
    
    def addPart(self, ID: int, name: str, functionality: str, 
                sequence: str = '', note: str = '', 
                regions: list[dict] = None):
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
        sequence : str, optional
            The biological sequence associated with the part.
            The default is an empty string, i.e. no associated sequence.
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
        
        if len(sequence) > 0:
            sequence = self.document.addSequence('sequence', sequence, 
                                                 local = component.ID())
            component.attachSequence(sequence)
        
        for region in regions:
            component.addSequenceFeature(sequence, region['start'], 
                                         region['stop'], region['annotation'])
    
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
