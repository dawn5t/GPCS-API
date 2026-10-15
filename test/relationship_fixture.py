"""Synthetic persisted graph for relationship HTTP tests; caller owns the directory."""
from application.maintenance.RelationshipBatch import relationshipBatch
from infrastructure.config.Service import BaseServiceConfig
from infrastructure.versioning.Datetime import Date
from infrastructure.database.StaticResource import PartDB, ContextDB, ExperimentDB
from infrastructure.reference.Reference import InternalReference
from infrastructure.reference.ReferenceCollection import ReferenceList
from model.part.Part import BasePart
from model.part.PartRepository import BasePartRepository
from model.part.Functionality import RbsFunctionality
from model.part.Sequence import PartSequence
from model.context.ContextRepository import BaseContextRepository
from model.context.Replication import ReplicationalContext
from model.context.Unit import ReplicationUnit, BaseUnit
from model.experiment.ExperimentRepository import BaseExperimentRepository
from model.experiment.Experiment import BaseExperiment
from model.experiment.Gene import BaseGene
from model.experiment.Measurement import BaseMeasurement
from model.quantity.Measure import BaseMeasure


def make_dataset(path, records=1, prefix='Fixture'):
    config = BaseServiceConfig(staticResourcePath=path, temporaryResourcePath=path)
    parts = BasePartRepository(PartDB(config.staticResource))
    contexts = BaseContextRepository(ContextDB(config.staticResource))
    experiments = BaseExperimentRepository(ExperimentDB(config.staticResource))
    with relationshipBatch(config):
        for ID in [3, 4, 5, 28, 32, 1147, 999001, 999002, 999003, 999004]:
            parts.deposit(BasePart(ID, RbsFunctionality(), name=f'{prefix} part {ID}', sequence=PartSequence('ACGT')))
        references = ReferenceList([InternalReference('3', 'part'), InternalReference('3', 'part')])
        nested = BaseUnit('nested', references=ReferenceList([InternalReference('5', 'part')]))
        contexts.deposit(ReplicationalContext(2, 'Fixture host', ReplicationUnit('root', references, payload=nested), f'{prefix} context'))
        direct = BaseExperiment(1, date=Date.fromString('2026-10-14'), name=f'{prefix} direct experiment', methodID=99)
        for index in range(records):
            direct.addRecord(BaseMeasurement(str(10 + index), BaseMeasure('test', index, 'AU'), gene=BaseGene(contextID=2, partIDs={3})))
        # Same experiment's context-only record must be excluded from part3's indirect results.
        direct.addRecord(BaseMeasurement('90', BaseMeasure('test', 90, 'AU'), gene=BaseGene(contextID=2, partIDs={4})))
        experiments.deposit(direct)
        indirect = BaseExperiment(2, date=Date.fromString('2026-10-14'), name=f'{prefix} context experiment')
        indirect.addRecord(BaseMeasurement('11', BaseMeasure('test', 20, 'AU'), gene=BaseGene(contextID=2, partIDs={4})))
        experiments.deposit(indirect)
    return config, parts, contexts, experiments
