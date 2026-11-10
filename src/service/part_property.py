"""Part property responses and Core strength selection adaptation."""
from math import isfinite
from typing import Literal
from pydantic import BaseModel, Field
from application.query.StrengthDisplay import StrengthDisplayPreferences
from .measure import Measure


class PartProperty(BaseModel):
    measure: Measure
    environment: list[Measure] = []
    referenceID: int | None = None
    calibrationID: int | None = None
    measurementID: str | None = None
    measurementIdentityScope: Literal['content'] | None = None
    displayEligible: bool | None = None

class StrengthSummary(BaseModel):
    version: Literal[1] = 1
    selectionOutcome: Literal['display-default', 'first-valid-default', 'no-valid-measurements',
                    'default-unavailable', 'default-ambiguous'] = Field(
        serialization_alias='reason',
        description=('Default strength selection outcome: display-default selects the configured '
                     'measurement; first-valid-default selects the first eligible measurement; '
                     'no-valid-measurements means none are eligible; default-unavailable means '
                     'the configured default is invalid or missing; default-ambiguous means '
                     'it cannot be uniquely selected.'))
    measurement: PartProperty | None = None

class StrengthDisplayDefault(BaseModel):
    version: Literal[1] = 1
    status: Literal['selected', 'unconfigured', 'missing', 'ambiguous', 'invalid'] = 'unconfigured'
    ruleID: str | None = None
    measurementID: str | None = None

def strengthData(config, result, preferences: StrengthDisplayPreferences | None = None):
    """Serialize once and select a coherent measurement for list and detail."""
    uniquePropertyNames = set(X.name for X in result.properties)
    properties = {name:
                  [PartProperty(name = X.name,
                                measure = Measure.fromModel(X.property),
                                environment = [Measure(name = Y.name,
                                                       value = Y.value,
                                                       unit = Y.unit)
                                               for Y in X.environment],
                                referenceID = X.referenceID,
                                calibrationID = X.calibrationID)
                   for X in result.properties if X.name == name]
                  for name in uniquePropertyNames}
    strengthRecords = []
    eligible = []
    for source, property in zip(
            (item for item in result.properties if item.name == 'strength'),
            properties.get('strength', [])):
        property.displayEligible = False
        rawValue = source.property.value
        if (type(rawValue) not in (int, float)
                or (type(rawValue) is float and not isfinite(rawValue))):
            # Keep legacy response serialization, but never identify/select
            # a bool or nonnumeric value after that serialization coerces it.
            continue
        if any(type(condition.value) is bool for condition in source.environment):
            # Environment booleans must not become numeric matching conditions.
            continue
        record = property.model_dump(exclude={'measurementID', 'measurementIdentityScope', 'displayEligible'})
        for key in ('methodID', 'provenance'):
            if hasattr(source, key):
                record[key] = getattr(source, key)
        property.displayEligible = True
        eligible.append(property)
        strengthRecords.append(record)
    if preferences is None:
        preferences = StrengthDisplayPreferences(config.staticResource.staticPath)
    selection = preferences.select(
        result.ID, result.name, result.sequence.sequence, strengthRecords)
    for property, identity in zip(eligible, selection.measurementIDs):
        property.measurementID = identity
        property.measurementIdentityScope = 'content' if identity is not None else None
    measurement = eligible[selection.index] if selection.index is not None else None
    return properties, selection.default, StrengthSummary(
        selectionOutcome=selection.selectionOutcome, measurement=measurement)
