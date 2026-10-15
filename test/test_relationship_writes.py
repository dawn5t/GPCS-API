"""Write routes publish fresh relationships and preserve sequential source access."""
from concurrent.futures import ThreadPoolExecutor, TimeoutError
import builtins
import json
import tempfile
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from application.maintenance.RelationshipBatch import relationshipBatch
from infrastructure.database.StaticResource import TemplateDB, MethodDB
from infrastructure.relationship.Index import RelationshipIndex
from infrastructure.versioning.Datetime import Date
from model.template.Template import BaseTemplate
from model.template.TemplateRepository import BaseTemplateRepository
from model.method.Method import BaseMethod
from model.method.MethodRepository import BaseMethodRepository
from model.method.Operation import BaseOperation
from service import part, context, experiment, method, relationship
from relationship_fixture import make_dataset


class RelationshipWriteTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.config, self.parts, self.contexts, self.experiments = make_dataset(self.temp.name)
        BaseTemplateRepository(TemplateDB(self.config.staticResource)).deposit(
            BaseTemplate(1, 'Synthetic input', 'part', 'INPUT'))
        with relationshipBatch(self.config):
            item = self.contexts.retrieveByID(2)
            item.ID = 3
            self.contexts.deposit(item)
            methods = BaseMethodRepository(MethodDB(self.config.staticResource))
            for ID in (10, 11):
                methods.deposit(BaseMethod(ID, 'Fixture', BaseOperation([]),
                                           date=Date.fromString('2026-10-15')))
        self.allowed = True
        self.app = FastAPI()

        @self.app.middleware('http')
        async def attach_context(request: Request, call_next):
            request.state.context = SimpleNamespace(
                config=lambda: self.config, allowCommand=lambda: self.allowed,
                currentLocale=lambda: 'en')
            return await call_next(request)

        for module in (part, context, experiment, method, relationship):
            self.app.include_router(module.router)
        # Keep one ASGI portal for concurrent requests, rather than a new loop per request.
        self.client = self.enterContext(TestClient(self.app))

    def test_all_four_bulk_delete_routes_publish_once(self):
        for entity, IDs in [('part', [28, 32]), ('context', [2, 3]),
                            ('experiment', [1, 2]), ('method', [10, 11])]:
            with self.subTest(entity=entity):
                builds = []
                original = RelationshipIndex._populate

                def populate(index, connection):
                    builds.append(str(index.root))
                    return original(index, connection)

                before = self.client.get('/part/3/relationships').json()['indexVersion']
                with patch.object(RelationshipIndex, '_populate', new=populate):
                    response = self.client.post(f'/{entity}/delete', json={'itemIDs': IDs})
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(response.json(), [True, True])
                self.assertEqual(len(builds), 1)
                after = self.client.get('/part/3/relationships')
                self.assertEqual(after.status_code, 200, after.text)
                self.assertNotEqual(before, after.json()['indexVersion'])

    def test_empty_and_denied_deletes_do_not_touch_index(self):
        for entity in ('part', 'context', 'experiment', 'method'):
            with self.subTest(entity=entity):
                with patch.object(RelationshipIndex, '_populate', side_effect=AssertionError('Unexpected rebuild')):
                    self.allowed = True
                    response = self.client.post(f'/{entity}/delete', json={'itemIDs': []})
                    self.assertEqual(response.json(), [])
                    self.allowed = False
                    response = self.client.post(f'/{entity}/delete', json={'itemIDs': [3]})
                    self.assertEqual(response.status_code, 401)

    def test_part_update_changes_structural_name_immediately(self):
        response = self.client.post('/part/update', json={
            'ID': 3, 'metadata': [{'ID': 1, 'value': 'Renamed via HTTP'}]})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()['partID'], 3, response.text)
        rows = self.client.get('/context/2/relationships?kind=structural-parts').json()['items']
        self.assertEqual(next(row['partName'] for row in rows if row['partID'] == '3'), 'Renamed via HTTP')

    def test_manual_registration_publishes_immediately(self):
        data = {'fileType': 'INPUT', 'metadata': [
            {'ID': 1, 'value': 'Registered fixture'}, {'ID': 2, 'value': 'ACGT'},
            {'ID': 3, 'value': 'RBS'}]}
        response = self.client.post('/part/register', data={'data': json.dumps(data)})
        self.assertEqual(response.status_code, 200, response.text)
        ID = response.json()['partID']
        self.assertGreater(ID, 0, response.text)
        self.assertEqual(self.client.get(f'/part/{ID}/relationships').status_code, 200)

    def paused_source_write(self, callback):
        entered = threading.Event()
        release = threading.Event()
        original = builtins.open

        def paused_open(filename, mode='r', *args, **kwargs):
            stream = original(filename, mode, *args, **kwargs)
            if mode == 'w' and str(filename).replace('\\', '/').endswith('/part/3/meta.txt'):
                entered.set()  # The actual source file is now truncated.
                if not release.wait(10):
                    stream.close()
                    raise AssertionError('Test did not release source write')
            return stream

        with patch('builtins.open', side_effect=paused_open), ThreadPoolExecutor(2) as pool:
            writing = pool.submit(self.client.post, '/part/update', json={
                'ID': 3, 'metadata': [{'ID': 1, 'value': 'Updated safely'}]})
            try:
                self.assertTrue(entered.wait(5), 'Update did not reach source write')
                following = callback(pool)
                # Existing source readers are not lock-aware. Keep the original
                # single-worker sequential boundary until the write is complete.
                with self.assertRaises(TimeoutError):
                    following.result(timeout=0.2)
            finally:
                release.set()
            self.assertEqual(writing.result(timeout=5).status_code, 200)
            return following.result(timeout=5)

    def test_detail_never_observes_a_partially_written_source_file(self):
        response = self.paused_source_write(
            lambda pool: pool.submit(self.client.get, '/part/detail/3'))
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()['name'], 'Updated safely')

    def test_concurrent_field_updates_preserve_both_changes(self):
        response = self.paused_source_write(lambda pool: pool.submit(
            self.client.post, '/part/update', json={
                'ID': 3, 'metadata': [{'ID': 7, 'value': 'Updated note'}]}))
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()['partID'], 3)
        item = self.parts.retrieveByID(3)
        self.assertEqual(item.name, 'Updated safely')
        self.assertEqual(item.note, 'Updated note')


if __name__ == '__main__':
    unittest.main()
