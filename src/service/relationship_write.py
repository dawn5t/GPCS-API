"""Run complete synchronous write operations under the dataset lock."""
from application.maintenance.RelationshipBatch import relationshipBatch


def runRelationshipWrite(config, operation, *args, **kwargs):
    # Acquire before operation reads existing objects; repository-only locking
    # would allow concurrent read/modify/write requests to overwrite each other.
    with relationshipBatch(config, eager=True):
        return operation(*args, **kwargs)
