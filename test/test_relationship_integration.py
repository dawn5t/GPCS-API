"""Repository -> persisted index -> real HTTP query integration in temporary datasets."""
import sqlite3
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from service.relationship import router
from application.maintenance.RebuildRelationships import rebuildRelationships
from relationship_fixture import make_dataset
from infrastructure.database.StaticResource import BaseStaticResource
from infrastructure.file.Metafile import BaseMetafile
from model.relationship.Maintenance import createRelationshipIndex
from infrastructure.relationship.Index import RelationshipIndex


class RelationshipIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.config, self.parts, self.contexts, self.experiments = make_dataset(self.temp.name, records=12)
        rebuildRelationships(self.config)
        self.app = FastAPI()

        @self.app.middleware('http')
        async def context(request: Request, call_next):
            request.state.context = SimpleNamespace(config=lambda: self.config)
            return await call_next(request)

        self.app.include_router(router)
        self.client = TestClient(self.app)
        self.addCleanup(self.client.close)

    def test_unsupported_coordination_mode_returns_503_without_automatic_conversion(self):
        index = createRelationshipIndex(self.config.staticResource)
        connection = sqlite3.connect(index.lockFile)
        try:
            self.assertEqual(connection.execute('PRAGMA journal_mode=WAL').fetchone()[0], 'wal')
        finally:
            connection.close()
        response = self.client.get('/part/3/relationships')
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()['detail'], {'code': 'RELATIONSHIP_INDEX_UNAVAILABLE'})
        connection = sqlite3.connect(index.lockFile)
        try:
            self.assertEqual(connection.execute('PRAGMA journal_mode').fetchone()[0], 'wal')
            connection.execute('PRAGMA journal_mode=DELETE')
        finally:
            connection.close()
        self.assertEqual(self.client.get('/part/3/relationships').status_code, 200)

    def test_real_index_page_counts_exclusions_and_nested_structure(self):
        first = self.client.get('/part/3/relationships?pageSize=10').json()
        second = self.client.get('/part/3/relationships?page=2&pageSize=10').json()
        self.assertEqual(first['counts'], {'directRecords': 12, 'structuralContexts': 1, 'contextRecords': 1})
        self.assertEqual(len(first['items']), 10)
        self.assertEqual(len(second['items']), 2)
        self.assertEqual(first['indexVersion'], second['indexVersion'])
        self.assertEqual(len({row['key'] for row in first['items'] + second['items']}), 12)
        self.assertIn('method', first['items'][0]['missing'])
        indirect = self.client.get('/part/3/relationships?kind=context-records').json()
        self.assertEqual([str(row['experimentID']) for row in indirect['items']], ['2'])
        structural = self.client.get('/context/2/relationships?kind=structural-parts').json()
        self.assertEqual({str(row['partID']) for row in structural['items']}, {'3', '5'})
        self.assertEqual(self.client.get('/context/2/relationships').json()['pagination']['total'], 14)

    def test_http_query_does_not_enumerate_source_repositories(self):
        with patch.object(BaseStaticResource, 'idList', side_effect=AssertionError('GET scanned sources')):
            response = self.client.get('/part/3/relationships')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()['items']), 3)

    def test_successful_write_refreshes_relationships_without_manual_rebuild(self):
        before = self.client.get('/part/3/relationships').json()['indexVersion']
        part = self.parts.retrieveByID(3)
        part.name = 'Updated fixture'
        self.parts.deposit(part)
        after = self.client.get('/part/3/relationships')
        self.assertEqual(after.status_code, 200)
        self.assertNotEqual(before, after.json()['indexVersion'])
        structural = self.client.get('/context/2/relationships?kind=structural-parts').json()
        self.assertEqual(next(row['partName'] for row in structural['items'] if row['partID'] == '3'), part.name)
        self.parts.discard(3)
        self.assertEqual(self.client.get('/part/3/relationships').status_code, 404)
        structural = self.client.get('/context/2/relationships?kind=structural-parts').json()
        self.assertEqual(next(row['missing'] for row in structural['items'] if row['partID'] == '3'), ['part'])

    def test_failed_source_write_stays_unavailable_after_unrelated_success(self):
        part = self.parts.retrieveByID(3)
        with patch.object(BaseMetafile, 'put', side_effect=OSError('injected source failure')):
            with self.assertRaises(OSError):
                self.parts.deposit(part)
        response = self.client.get('/part/3/relationships')
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()['detail']['code'], 'RELATIONSHIP_INDEX_UNAVAILABLE')
        self.parts.deposit(self.parts.retrieveByID(4))
        self.assertEqual(self.client.get('/part/3/relationships').status_code, 503)
        rebuildRelationships(self.config)
        self.assertEqual(self.client.get('/part/3/relationships').status_code, 200)

    def test_failed_projection_keeps_source_result_and_retries_on_next_write(self):
        part = self.parts.retrieveByID(3)
        part.name = 'Saved despite projection failure'
        with patch.object(RelationshipIndex, '_populate', side_effect=OSError('injected projection failure')):
            with self.assertLogs('infrastructure.relationship.Index', level='ERROR'):
                self.assertEqual(self.parts.deposit(part), 3)
        self.assertEqual(self.parts.retrieveByID(3).name, part.name)
        self.assertEqual(self.client.get('/part/3/relationships').status_code, 503)
        self.parts.deposit(self.parts.retrieveByID(4))
        self.assertEqual(self.client.get('/part/3/relationships').status_code, 200)

    def test_empty_missing_and_out_of_range_are_distinct(self):
        empty = self.client.get('/part/32/relationships')
        self.assertEqual(empty.status_code, 200)
        self.assertEqual(empty.json()['items'], [])
        self.assertEqual(self.client.get('/part/777/relationships').status_code, 404)
        page = self.client.get('/part/3/relationships?page=999').json()
        self.assertEqual(page['items'], [])
        self.assertEqual(page['pagination']['total'], 12)

    def test_distinct_dataset_does_not_reuse_previous_index(self):
        with tempfile.TemporaryDirectory() as directory:
            other, *_ = make_dataset(directory, records=1, prefix='Other')
            self.config = other
            response = self.client.get('/part/3/relationships').json()
            self.assertEqual(response['pagination']['total'], 1)
            self.assertTrue(response['items'][0]['experimentName'].startswith('Other'))


if __name__ == '__main__':
    unittest.main()
