"""HTTP import batches use real repositories; external transport is replaced locally."""
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from application.maintenance.RebuildRelationships import rebuildRelationships
from infrastructure.database.StaticResource import BaseStaticResource, TemplateDB
from model.relationship.Maintenance import createRelationshipIndex
from infrastructure.relationship.Index import RelationshipIndex
from model.template.Template import BaseTemplate
from model.template.TemplateRepository import BaseTemplateRepository
from service import importing, relationship
from external.DatabaseException import DatabaseInaccessibleException
from relationship_fixture import make_dataset


class RelationshipImportTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.config, self.parts, self.contexts, self.experiments = make_dataset(self.temp.name)
        BaseTemplateRepository(TemplateDB(self.config.staticResource)).deposit(
            BaseTemplate(1, 'Synthetic manual input', 'part', 'INPUT'))
        rebuildRelationships(self.config)
        self.allowed = True
        self.app = FastAPI()

        @self.app.middleware('http')
        async def context(request: Request, call_next):
            request.state.context = SimpleNamespace(
                config=lambda: self.config, allowCommand=lambda: self.allowed,
                currentLocale=lambda: 'en', externalDatabase=lambda name: object())
            return await call_next(request)

        self.app.include_router(importing.router)
        self.app.include_router(relationship.router)
        self.client = TestClient(self.app)
        self.addCleanup(self.client.close)
        self.builds = []
        original = RelationshipIndex._populate

        def populate(index, connection):
            self.builds.append(str(index.root))
            return original(index, connection)

        self.populate_patch = patch.object(RelationshipIndex, '_populate', new=populate)
        self.populate_patch.start()
        self.addCleanup(self.populate_patch.stop)

    def item(self, name, **values):
        values = {'name': name, 'functionality': 'RBS', 'sequence': 'ACGT', **values}
        return SimpleNamespace(properties=[SimpleNamespace(name=key, value=value)
                                           for key, value in values.items()], references=[])

    def test_part_import_builds_once_and_queries_immediately(self):
        before = self.client.get('/part/3/relationships').json()['indexVersion']
        # Transport finishes before the batch starts writing: the current index stays readable.
        def get_item(ID):
            self.assertEqual(createRelationshipIndex(self.config.staticResource).view(
                'part', 3, 'direct-records')['indexVersion'], before)
            return self.item('Imported ' + ID)

        with patch.object(importing, 'IgemDatabase') as database:
            database.return_value.getItem.side_effect = get_item
            response = self.client.post('/import/part?source=igem', json=['one', 'two', 'three'])
        self.assertEqual(response.status_code, 200, response.text)
        IDs = response.json()['targetIDs']
        self.assertEqual(len(IDs), 3)
        self.assertTrue(all(ID is not None for ID in IDs), response.text)
        self.assertEqual(len(self.builds), 1)
        with patch.object(BaseStaticResource, 'idList', side_effect=AssertionError('GET source scan')):
            for ID in IDs:
                result = self.client.get(f'/part/{ID}/relationships')
                self.assertEqual(result.status_code, 200, result.text)
                self.assertNotEqual(result.json()['indexVersion'], before)
                self.assertEqual(result.json()['pagination']['total'], 0)

    def test_context_import_loop_builds_once(self):
        # Parsing belongs to the Core file tests; this test exercises HTTP batching with real deposits.
        class Registration:
            config = self.config

            def metadataSpecification(self, file_format):
                return []

            def registerFile(inner, file_format, filename, metadata):
                item = self.contexts.retrieveByID(2)
                item.ID = 101 if filename == 'first' else 102
                item.name = 'Imported ' + filename
                self.contexts.deposit(item)
                return SimpleNamespace(ID=item.ID, successful=True)

        with patch.object(importing, 'LabDatabase') as database, \
             patch.object(importing, 'ContextFileRegistration', return_value=Registration()):
            database.return_value.getItem.side_effect = [
                self.item('First', filename='first', fileformat='genbank'),
                self.item('Second', filename='second', fileformat='genbank')]
            response = self.client.post('/import/context?source=labdatabase&host=Fixture', json=['1', '2'])
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()['targetIDs'], [101, 102])
        self.assertEqual(len(self.builds), 1)
        self.assertEqual(self.client.get('/part/3/relationships').json()['counts']['structuralContexts'], 3)

    def test_empty_and_denied_imports_do_not_rebuild_or_fetch(self):
        with patch.object(importing, 'IgemDatabase') as database:
            response = self.client.post('/import/part?source=igem', json=[])
            self.assertEqual(response.json()['targetIDs'], [])
            database.return_value.getItem.assert_not_called()
            self.assertEqual(self.builds, [])
            database.reset_mock()
            self.allowed = False
            response = self.client.post('/import/part?source=igem', json=['1'])
            self.assertEqual(response.status_code, 401)
            database.assert_not_called()
            self.assertEqual(self.builds, [])

    def test_remote_failure_does_not_dirty_existing_index(self):
        before = self.client.get('/part/3/relationships').json()['indexVersion']
        with patch.object(importing, 'IgemDatabase') as database:
            database.return_value.getItem.side_effect = DatabaseInaccessibleException('Fixture', 'https://example.invalid')
            response = self.client.post('/import/part?source=igem', json=['1'])
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['targetIDs'], [])
        self.assertEqual(self.builds, [])
        self.assertEqual(self.client.get('/part/3/relationships').json()['indexVersion'], before)


if __name__ == '__main__':
    unittest.main()
