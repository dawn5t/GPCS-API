import tempfile
import unittest
from pathlib import Path
import sqlite3
from types import SimpleNamespace

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient

from relationship_fixture import make_dataset
from service import relationship, experiment


class AssociationSummaryHTTPTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.folder = Path(folder)
        self.config, _, _, self.experiments = make_dataset(folder, records=65)
        self.app = FastAPI()

        @self.app.middleware('http')
        async def context(request: Request, call_next):
            if request.headers.get('Authorization') == 'Denied':
                return JSONResponse({'detail':'Forbidden'}, status_code=403)
            request.state.context = SimpleNamespace(config=lambda: self.config)
            return await call_next(request)

        self.app.include_router(relationship.router)
        self.app.include_router(experiment.router)
        self.client = self.enterContext(TestClient(self.app))

    def test_experiment_summary_page_is_typed_unique_and_compatible_with_record_route(self):
        response = self.client.get('/part/3/experiments', params={'pageSize':1})
        self.assertEqual(response.status_code, 200, response.text)
        first = response.json()
        self.assertEqual(first['total'], 2)
        self.assertEqual(first['counts'], {'directExperiments':1,'contextExperiments':1,'allExperiments':2})
        self.assertEqual([(row['experimentId'],row['relation']) for row in first['items']], [(1,'direct')])
        self.assertEqual(first['items'][0]['methodState'], 'missing')
        self.assertEqual(first['items'][0]['methodSourceState'], 'id')
        second = self.client.get('/part/3/experiments', params={'pageSize':1,'cursor':first['nextCursor']}).json()
        self.assertEqual(second['items'][0]['experimentId'], 2)
        self.assertFalse(second['hasMore'])
        self.assertIsNone(second['nextCursor'])
        old = self.client.get('/part/3/relationships').json()
        self.assertEqual(old['counts']['directRecords'], 65)
        self.assertEqual(len(old['items']), 3)

    def test_batch_summary_is_lightweight_sorted_and_deduplicated(self):
        response = self.client.get('/experiment/summaries', params=[('ID',2),('ID',1),('ID',1)])
        self.assertEqual(response.status_code, 200, response.text)
        result = response.json()
        self.assertIsInstance(result['generation'], str)
        self.assertEqual([row['ID'] for row in result['items']], [1,2])
        self.assertEqual(result['items'][0]['recordCount'], 66)
        self.assertEqual(set(result['items'][0]), {'ID','name','recordCount'})

    def test_invalid_requests_business_missing_and_authorization_are_distinct(self):
        for params in ({'pageSize':0}, {'pageSize':51}, {'relation':'other'}, {'cursor':'bad'}):
            self.assertEqual(self.client.get('/part/3/experiments', params=params).status_code, 422)
        for params in ([], [('ID',0)], [('ID','x')], [('ID',1)] * 51):
            self.assertEqual(self.client.get('/experiment/summaries', params=params).status_code, 422)
        for url in ('/part/999999/experiments', '/experiment/summaries?ID=999999'):
            missing = self.client.get(url)
            self.assertEqual(missing.status_code, 404, missing.text)
            self.assertEqual(missing.json()['detail']['code'], 'object_not_found')
        for url in ('/part/3/experiments', '/experiment/summaries?ID=1'):
            self.assertEqual(self.client.get(url, headers={'Authorization':'Denied'}).status_code, 403)
            self.assertEqual(self.client.post(url).status_code, 405)
        self.assertEqual(self.client.get('/not-registered').json()['detail'], 'Not Found')

    def test_generation_change_invalidates_cursor(self):
        first = self.client.get('/part/3/experiments', params={'pageSize':1}).json()
        self.experiments.deposit(self.experiments.retrieveByID(1))
        response = self.client.get('/part/3/experiments', params={'pageSize':1,'cursor':first['nextCursor']})
        self.assertEqual(response.status_code, 409, response.text)
        self.assertEqual(response.json()['detail']['code'], 'source_changed')

    def test_corrupt_requested_part_metadata_is_source_unavailability(self):
        filename = self.folder / 'part/3/meta.txt'
        filename.write_text('\n'.join(line for line in filename.read_text().splitlines() if not line.startswith('name=')))
        response = self.client.get('/part/3/experiments')
        self.assertEqual(response.status_code, 503, response.text)
        self.assertEqual(response.json()['detail']['code'], 'relationship_index_unavailable')

    def test_legacy_index_requires_explicit_rebuild_only_for_new_endpoint(self):
        with sqlite3.connect(self.folder / '.relationships/index.sqlite3') as db:
            db.execute("DELETE FROM metadata WHERE name LIKE 'associationSummary%'")
        db.close()
        response = self.client.get('/part/3/experiments')
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()['detail']['code'], 'association_summary_unavailable')
        self.assertEqual(self.client.get('/part/3/relationships').status_code, 200)

    def test_truncated_source_is_unavailable_and_summary_does_not_read_records(self):
        filename = self.folder / 'experiment/1/result.tsv'
        filename.write_text('')
        response = self.client.get('/part/3/experiments')
        self.assertEqual(response.status_code, 503, response.text)
        self.assertEqual(response.json()['detail']['code'], 'relationship_index_unavailable')
        summary = self.client.get('/experiment/summaries?ID=1')
        self.assertEqual(summary.status_code, 200, summary.text)
        self.assertEqual(summary.json()['items'][0]['recordCount'], 66)

    def test_summaries_fail_as_a_whole_and_openapi_declares_typed_payloads(self):
        filename = self.folder / 'experiment/2/meta.txt'
        filename.write_text(filename.read_text().replace('Fixture context experiment','Changed'))
        response = self.client.get('/experiment/summaries?ID=1&ID=2')
        self.assertEqual(response.status_code, 503, response.text)
        self.assertNotIn('items', response.json())
        schema = self.client.get('/openapi.json').json()
        self.assertIn('/part/{ID}/experiments', schema['paths'])
        self.assertEqual(schema['components']['schemas']['AssociationResult']['properties']['total']['type'], 'integer')
        self.assertEqual(schema['components']['schemas']['ExperimentSummary']['properties']['recordCount']['type'], 'integer')
