import tempfile
import unittest
from types import SimpleNamespace
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from starlette.responses import JSONResponse
from application.query.Method import MethodQuery
from infrastructure.config.Service import BaseServiceConfig
from infrastructure.versioning.Datetime import Date
from model.method.Method import BaseMethod
from model.method.Operation import BaseOperation, BaseOperatingStep
from service import method


class MethodSearchHTTPTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.config = BaseServiceConfig(staticResourcePath=folder)
        self.query = MethodQuery(self.config)
        for ID in (3, 1, 2):
            self.query.repository.deposit(BaseMethod(ID, f'Protocol {ID}', BaseOperation([
                BaseOperatingStep('Preparation', 'Plain buffer.'),
                BaseOperatingStep('Culture', 'Grow yeast at 30 C.\nKeep original text.')]), date=Date.fromString('2026-01-01')))
        app = FastAPI()
        @app.middleware('http')
        async def current(request: Request, call_next):
            request.state.context = SimpleNamespace(config=lambda: self.config)
            return await call_next(request)
        app.include_router(method.router)
        self.client = self.enterContext(TestClient(app))

    def test_body_match_preserves_step_and_paginates(self):
        response = self.client.get('/method/search', params={'text': 'YEAST', 'pageSize': 1})
        self.assertEqual(response.status_code, 200, response.text)
        first = response.json()
        self.assertEqual(first['total'], 3)
        self.assertEqual(first['items'][0], {'methodId': 1, 'name': 'Protocol 1', 'steps': [
            {'index': 2, 'name': 'Culture', 'description': 'Grow yeast at 30 C.\nKeep original text.'}]})
        second = self.client.get('/method/search', params={'text': 'YEAST', 'pageSize': 1, 'cursor': first['nextCursor']}).json()
        self.assertEqual(second['items'][0]['methodId'], 2)
        third = self.client.get('/method/search', params={'text': 'YEAST', 'pageSize': 1, 'cursor': second['nextCursor']}).json()
        self.assertEqual(third['items'][0]['methodId'], 3)
        self.assertFalse(third['hasMore'])
    def test_update_expiry_scope_isolation_and_empty_results(self):
        first = self.client.get('/method/search', params={'text': 'yeast', 'pageSize': 1}).json()
        updated = self.query.repository.retrieveByID(1)
        updated.operation.steps[1].description = 'New text'
        self.query.repository.deposit(updated)
        response = self.client.get('/method/search', params={'text': 'yeast', 'pageSize': 1, 'cursor': first['nextCursor']})
        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.client.get('/method/search', params={'text': 'yeast'}).json()['total'], 2)
        other = self.enterContext(tempfile.TemporaryDirectory())
        self.config = BaseServiceConfig(staticResourcePath=other)
        MethodQuery(self.config).repository.deposit(BaseMethod(90, 'Secret-free scope', BaseOperation([
            BaseOperatingStep('Step', 'yeast')]), date=Date.fromString('2026-01-01')))
        result = self.client.get('/method/search', params={'text': 'yeast'}).json()
        self.assertEqual([item['methodId'] for item in result['items']], [90])
        self.assertEqual(result['total'], 1)
        self.assertEqual(self.client.get('/method/search', params={'text': 'missing'}).json()['total'], 0)
        self.assertEqual(self.client.get('/method/search', params={'text': 'yeast', 'pageSize': 1, 'cursor': first['nextCursor']}).status_code, 409)

    def test_title_only_step_name_and_input_limits(self):
        title = self.client.get('/method/search', params={'text': 'Protocol 1'}).json()
        self.assertEqual(title['total'], 1)
        self.assertEqual(title['items'][0]['steps'], [])
        step = self.client.get('/method/search', params={'text': 'preparation'}).json()
        self.assertEqual(step['items'][0]['steps'][0]['index'], 1)
        for params in [{}, {'text': ''}, {'text': ' '}, {'text': 'x' * 513}, {'text': 'yeast', 'pageSize': 0}, {'text': 'yeast', 'pageSize': 51}, {'text': 'yeast', 'cursor': 'bad'}]:
            self.assertEqual(self.client.get('/method/search', params=params).status_code, 422)

    def test_permission_denial_is_not_an_empty_result(self):
        app = FastAPI()
        @app.middleware('http')
        async def deny(request: Request, call_next):
            return JSONResponse({'detail': 'Denied'}, status_code=403)
        app.include_router(method.router)
        with TestClient(app) as client:
            self.assertEqual(client.get('/method/search', params={'text': 'yeast'}).status_code, 403)
