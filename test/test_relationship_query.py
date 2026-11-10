"""HTTP contract tests without real databases or the application's settings."""
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from service import relationship


class RelationshipHTTPTests(unittest.TestCase):
    def setUp(self):
        self.configs = {'': object(), 'Context other': object()}
        self.app = FastAPI(root_path='/api')

        @self.app.middleware('http')
        async def context(request: Request, call_next):
            config = self.configs[request.headers.get('Authorization', '')]
            request.state.context = SimpleNamespace(config=lambda: config)
            return await call_next(request)

        self.app.include_router(relationship.router)
        self.client = TestClient(self.app)
        self.patch = patch.object(relationship, 'RelationshipQuery')
        self.query = self.patch.start()
        self.addCleanup(self.patch.stop)
        self.addCleanup(self.client.close)
        self.page = {
            'entityType': 'part', 'entityID': '3', 'kind': 'direct-records',
            'indexVersion': 'v1', 'counts': {'directRecords': 0, 'structuralContexts': 0, 'contextRecords': 0},
            'items': [], 'pagination': {'page': 1, 'pageSize': 3, 'total': 0, 'hasMore': False},
            'partial': False,
        }
        self.query.return_value.view.return_value = self.page

    def test_default_part_preview_and_empty_result(self):
        response = self.client.get('/part/3/relationships')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), self.page)
        self.query.assert_called_once_with(self.configs[''])
        self.query.return_value.view.assert_called_once_with('part', 3, 'direct-records', page=1, pageSize=3)

    def test_context_page_uses_current_request_dataset(self):
        response = self.client.get('/context/2/relationships?kind=structural-parts&page=2&pageSize=10', headers={'Authorization': 'Context other'})
        self.assertEqual(response.status_code, 200)
        self.query.assert_called_once_with(self.configs['Context other'])
        self.query.return_value.view.assert_called_once_with('context', 2, 'structural-parts', page=2, pageSize=10)

    def test_route_accepts_all_supported_kinds(self):
        for entity, kinds in [('part', ['direct-records', 'structural-contexts', 'context-records']), ('context', ['records', 'structural-parts'])]:
            for kind in kinds:
                with self.subTest(entity=entity, kind=kind):
                    self.assertEqual(self.client.get(f'/{entity}/3/relationships?kind={kind}').status_code, 200)

    def test_invalid_identity_kind_and_pagination_rejected_before_query(self):
        for url in ['/part/0/relationships', '/part/no/relationships', '/part/3/relationships?kind=records', '/context/2/relationships?kind=direct-records', '/part/3/relationships?page=0', '/part/3/relationships?pageSize=51', '/part/3/relationships?pageSize=0', '/part/3/relationships?page=1.5']:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 422)
        self.query.assert_not_called()

    def test_missing_root_and_unavailable_index_are_distinct(self):
        for exception, status, code in [
            (relationship.RelationshipNotFound(), 404, 'RELATIONSHIP_ENTITY_NOT_FOUND'),
            (relationship.RelationshipIndexUnavailable(), 503, 'RELATIONSHIP_INDEX_UNAVAILABLE'),
            (relationship.RelationshipInvalidQuery(), 422, 'INVALID_RELATIONSHIP_QUERY'),
        ]:
            with self.subTest(status=status):
                self.query.return_value.view.side_effect = exception
                response = self.client.get('/part/3/relationships')
                self.assertEqual(response.status_code, status)
                self.assertEqual(response.json(), {'detail': {'code': code}})

    def test_records_and_partial_missing_evidence_are_not_discarded(self):
        self.page['items'] = [{'key': '1:10', 'experimentID': '1', 'recordID': '10', 'missing': ['method']}]
        self.page['partial'] = True
        self.page['pagination']['total'] = 1
        response = self.client.get('/part/3/relationships')
        self.assertEqual(response.json()['items'], self.page['items'])
        self.assertTrue(response.json()['partial'])

    def test_no_write_endpoint(self):
        self.assertEqual(self.client.post('/part/3/relationships').status_code, 405)
        self.query.assert_not_called()


if __name__ == '__main__':
    unittest.main()
