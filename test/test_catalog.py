import tempfile
import unittest
from types import SimpleNamespace

from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from application.query.Method import MethodQuery
from infrastructure.config.Service import BaseServiceConfig
from infrastructure.versioning.Datetime import Date
from model.method.Method import BaseMethod
from model.method.Operation import BaseOperation
from service import method, part
from application.query.Part import PartQuery
from model.part.Part import BasePart
from model.part.Functionality import RbsFunctionality
from model.part.Sequence import PartSequence
from service import context as context_service, experiment
from application.query.Context import ContextQuery
from application.query.Experiment import ExperimentQuery
from model.context.Context import BaseContext
from model.experiment.Experiment import BaseExperiment


class CatalogHTTPTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.config = BaseServiceConfig(staticResourcePath=folder, temporaryResourcePath=folder)
        repository = MethodQuery(self.config).repository
        for ID, day in [(1, '2024-12-31'), (2, '2025-01-01'), (3, '2026-01-01')]:
            repository.deposit(BaseMethod(ID, f'Method {ID}', BaseOperation([]),
                               date=Date.fromString(day)))
        app = FastAPI()

        @app.middleware('http')
        async def context(request: Request, call_next):
            request.state.context = SimpleNamespace(config=lambda: self.config)
            return await call_next(request)

        app.include_router(method.router)
        app.include_router(context_service.router)
        app.include_router(experiment.router)
        app.include_router(part.router)
        self.client = self.enterContext(TestClient(app))

    def test_dates_sort_and_count_are_applied_by_http_query(self):
        response = self.client.get('/method/view', params={
            'dateFrom': '2025-01-01', 'sortBy': 'date', 'sortOrder': 'desc', 'pageSize': 1})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual([item['ID'] for item in response.json()['items']], [3])
        self.assertEqual(response.json()['pagination']['itemCount'], 2)

    def test_invalid_queries_are_errors_not_unfiltered_success(self):
        for params in [{'dateFrom': '2025'}, {'sortBy': 'missing'}, {'pageSize': 0},
                       {'filter': 'nonsense'}, {'filter': 'missing=1'},
                       {'filter': 'ID=1.5'}, {'searchField': 'ID', 'searchText': '1.5'},
                       {'dateFrom': '2025-02-30'}, {'dateFrom': '2026-01-01', 'dateTo': '2025-01-01'},
                       {'filter': 'ID=1', 'searchField': 'name', 'searchText': 'Method'}]:
            with self.subTest(params=params):
                response = self.client.get('/method/view', params=params)
                self.assertEqual(response.status_code, 422, response.text)

    def test_part_name_search_preserves_punctuation_and_filtered_total(self):
        repository = PartQuery(self.config).repository
        for ID, name in [(1, 'Alpha,beta'), (2, 'Another')]:
            repository.deposit(BasePart(ID, RbsFunctionality(), name=name, sequence=PartSequence('ATGC')))
        response = self.client.get('/part/view', params={'searchField': 'name', 'searchText': ',beta', 'pageSize': 1})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual([item['ID'] for item in response.json()['items']], [1])
        self.assertEqual(response.json()['pagination']['itemCount'], 1)

    def test_part_type_combines_with_structured_search(self):
        repository = PartQuery(self.config).repository
        repository.deposit(BasePart(1, RbsFunctionality(), name='Alpha', sequence=PartSequence('ATGC')))
        response = self.client.get('/part/view', params={'searchField': 'name', 'searchText': 'Alpha', 'partType': 'Promoter'})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()['items'], [])

    def test_legacy_numeric_looking_name_keeps_leading_zeroes(self):
        MethodQuery(self.config).repository.deposit(BaseMethod(4, '001', BaseOperation([])))
        response = self.client.get('/method/view', params={'filter': 'name#001'})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual([item['ID'] for item in response.json()['items']], [4])

    def test_context_facets_include_hosts_outside_first_page(self):
        repository = ContextQuery(self.config).repository
        repository.deposit(BaseContext(1, 'replication', 'E. coli', name='One'))
        repository.deposit(BaseContext(2, 'translation', 'Yeast', name='Two'))
        first = self.client.get('/context/view?pageSize=1')
        self.assertEqual(len(first.json()['items']), 1)
        response = self.client.get('/context/facets')
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()['hosts'], ['E. coli', 'Yeast'])
        filtered = self.client.get('/context/view', params={'hosts': 'yeast'})
        self.assertEqual([item['ID'] for item in filtered.json()['items']], [2])

    def test_relationship_id_search_uses_membership_for_new_and_legacy_queries(self):
        from test_infrastructure.relationship.fixtures import makeDataset
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.config, _ = makeDataset(folder)
        for entity, expected in [('context', [1, 2]), ('experiment', [1, 3])]:
            for params in [{'searchField': 'partID', 'searchText': '3'}, {'filter': 'partID@3'}]:
                response = self.client.get(f'/{entity}/view', params=params)
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual([item['ID'] for item in response.json()['items']], expected)

    def test_experiment_date_range_is_not_an_environment_condition(self):
        repository = ExperimentQuery(self.config).repository
        for ID, day in [(1, '2024-01-01'), (2, '2026-01-01')]:
            repository.deposit(BaseExperiment(ID, name=f'Run {ID}', date=Date.fromString(day)))
        response = self.client.get('/experiment/view', params={'dateFrom': '2025-01-01'})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual([item['ID'] for item in response.json()['items']], [2])


if __name__ == '__main__':
    unittest.main()
