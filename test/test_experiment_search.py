import json
import tempfile
import unittest
from types import SimpleNamespace
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from infrastructure.config.Service import BaseServiceConfig
from infrastructure.versioning.Datetime import Date
from application.query.Experiment import ExperimentQuery
from model.experiment.Experiment import BaseExperiment
from service import experiment

class ExperimentSearchHTTPTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.config = BaseServiceConfig(staticResourcePath=folder)
        self.query = ExperimentQuery(self.config)
        self.query.repository.deposit(BaseExperiment(1, name='Independent', date=Date.fromString('2026-01-01')))
        app = FastAPI()
        @app.middleware('http')
        async def context(request: Request, call_next):
            request.state.context = SimpleNamespace(config=lambda: self.config)
            return await call_next(request)
        app.include_router(experiment.router)
        self.client = self.enterContext(TestClient(app))

    def test_search_returns_typed_page_and_rejects_invalid_conditions(self):
        result = self.client.get('/experiment/search')
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(result.json()['total'], 1)
        self.assertEqual(result.json()['items'][0]['experimentId'], 1)
        self.assertFalse(result.json()['hasMore'])
        for condition in ['broken', json.dumps({'field':'temperature', 'op':'gte','value':True}), json.dumps({'field':'temperature','op':'unknown','value':30})]:
            response = self.client.get('/experiment/search', params={'condition':condition})
            self.assertEqual(response.status_code, 422, response.text)
    def test_http_paging_update_and_authorized_dataset_isolation(self):
        for ID in (2,3):
            self.query.repository.deposit(BaseExperiment(ID, name=f'E{ID}', date=Date.fromString('2026-01-01')))
        first = self.client.get('/experiment/search',params={'pageSize':1}).json()
        second = self.client.get('/experiment/search',params={'pageSize':1,'cursor':first['nextCursor']})
        self.assertEqual(second.status_code,200,second.text)
        self.assertEqual(second.json()['items'][0]['experimentId'],2)
        self.query.repository.deposit(BaseExperiment(4,name='Added',date=Date.fromString('2026-01-01')))
        self.assertEqual(self.client.get('/experiment/search',params={'pageSize':1,'cursor':first['nextCursor']}).status_code,409)
        other=self.enterContext(tempfile.TemporaryDirectory())
        self.config=BaseServiceConfig(staticResourcePath=other)
        ExperimentQuery(self.config).repository.deposit(BaseExperiment(90,name='Other dataset',date=Date.fromString('2026-01-01')))
        result=self.client.get('/experiment/search').json()
        self.assertEqual(result['total'],1)
        self.assertEqual(result['items'][0]['experimentId'],90)
        self.assertEqual(self.client.get('/experiment/search',params={'pageSize':1,'cursor':first['nextCursor']}).status_code,409)

    def test_unbuilt_index_is_retryable_and_limits_are_validated(self):
        other=self.enterContext(tempfile.TemporaryDirectory())
        self.config=BaseServiceConfig(staticResourcePath=other)
        self.assertEqual(self.client.get('/experiment/search').status_code,503)
        for params in [{'pageSize':0},{'pageSize':51},{'host':''},{'condition':['{}']*4},{'cursor':'notbase64'}]:
            response=self.client.get('/experiment/search',params=params)
            self.assertEqual(response.status_code,422,response.text)
