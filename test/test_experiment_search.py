import json
from pathlib import Path
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient
from application.maintenance.RelationshipBatch import relationshipBatch
from infrastructure.config.Service import BaseServiceConfig
from infrastructure.relationship import Index as relationshipIndex
from infrastructure.versioning.Datetime import Date
from application.query.Experiment import ExperimentQuery
from model.environment.Environment import BaseEnvironment
from model.experiment.Experiment import BaseExperiment
from model.quantity.Measure import BaseMeasure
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
            if request.headers.get('Authorization') == 'Denied':
                return JSONResponse({'detail': 'Forbidden'}, status_code=403)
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

    def test_field_checks_are_opt_in_and_keep_explicit_nulls(self):
        for params, enabled in (
            ({}, False),
            ({'checkConditionFields': 'false'}, False),
            ({'checkConditionFields': 'true'}, True),
        ):
            with self.subTest(params=params):
                response = self.client.get('/experiment/search', params=params)
                self.assertEqual(response.status_code, 200, response.text)
                page = response.json()
                self.assertEqual(page['items'][0]['experimentId'], 1)
                self.assertIsNone(page['nextCursor'])
                self.assertIsNone(page['items'][0]['methodId'])
                if enabled:
                    self.assertEqual(page['conditionFieldChecks'], [])
                else:
                    self.assertNotIn('conditionFieldChecks', page)

    def test_field_checks_keep_spelling_order_and_report_partial_scan(self):
        self.query.repository.deposit(BaseExperiment(
            1, name='Culture experiment', date=Date.fromString('2026-01-01'),
            globalEnvironment=BaseEnvironment({BaseMeasure('medium', 'LB')}),
        ))
        self.query.repository.deposit(BaseExperiment(2, name='Next experiment', date=Date.fromString('2026-01-01')))
        params = [('checkConditionFields', 'true')]
        params.extend(('condition', json.dumps({'field': field, 'op': 'eq', 'value': 'M9'}))
                      for field in ('Medium', 'medium', 'Missing'))

        complete = self.client.get('/experiment/search', params=params)
        self.assertEqual(complete.status_code, 200, complete.text)
        self.assertEqual(complete.json()['items'], [])
        self.assertEqual(complete.json()['conditionFieldChecks'], [
            {'field': 'Medium', 'state': 'present'},
            {'field': 'medium', 'state': 'present'},
            {'field': 'Missing', 'state': 'absent'},
        ])
        with patch.object(relationshipIndex, 'FIELD_SCAN_MAX_PROJECTIONS', 1):
            partial = self.client.get('/experiment/search', params=params)
        self.assertEqual(partial.status_code, 200, partial.text)
        self.assertEqual(partial.json()['conditionFieldChecks'], [
            {'field': 'Medium', 'state': 'present'},
            {'field': 'medium', 'state': 'present'},
            {'field': 'Missing', 'state': 'unverified'},
        ])

        other = self.enterContext(tempfile.TemporaryDirectory())
        self.config = BaseServiceConfig(staticResourcePath=other)
        ExperimentQuery(self.config).repository.deposit(
            BaseExperiment(90, name='Separate dataset', date=Date.fromString('2026-01-01')))
        isolated = self.client.get('/experiment/search', params=params)
        self.assertEqual(isolated.status_code, 200, isolated.text)
        self.assertEqual(isolated.json()['conditionFieldChecks'], [
            {'field': 'Medium', 'state': 'absent'},
            {'field': 'medium', 'state': 'absent'},
            {'field': 'Missing', 'state': 'absent'},
        ])

    def test_positive_field_check_retains_null_record_identity_for_global_evidence(self):
        self.query.repository.deposit(BaseExperiment(
            1, name='Culture experiment', date=Date.fromString('2026-01-01'),
            globalEnvironment=BaseEnvironment({BaseMeasure('Medium', 'LB')}),
        ))
        condition = json.dumps({'field': 'Medium', 'op': 'eq', 'value': 'LB', 'scope': 'experiment'})
        params = [('checkConditionFields', 'true'), ('condition', condition), ('condition', condition)]

        response = self.client.get('/experiment/search', params=params)

        self.assertEqual(response.status_code, 200, response.text)
        page = response.json()
        self.assertEqual(page['total'], 1)
        self.assertEqual([evidence['recordId'] for evidence in page['items'][0]['conditions']], [None, None])
        self.assertEqual(page['conditionFieldChecks'], [{'field': 'Medium', 'state': 'present'}])

    def test_openapi_declares_optional_nonnullable_field_checks(self):
        schema = self.client.get('/openapi.json').json()
        parameters = schema['paths']['/experiment/search']['get']['parameters']
        option = next(parameter for parameter in parameters if parameter['name'] == 'checkConditionFields')
        self.assertFalse(option['required'])
        self.assertEqual(option['schema']['type'], 'boolean')
        self.assertEqual(option['schema']['default'], False)
        models = schema['components']['schemas']
        self.assertNotIn('conditionFieldChecks', models['SearchResult']['required'])
        checks = models['SearchResult']['properties']['conditionFieldChecks']
        self.assertEqual(checks['type'], 'array')
        self.assertEqual(checks['items']['$ref'], '#/components/schemas/SearchConditionFieldCheck')
        self.assertEqual(models['SearchConditionFieldCheck']['properties']['state']['enum'],
                         ['present', 'absent', 'unverified'])

    def test_enabling_checks_keeps_authorization_busy_and_dirty_errors(self):
        params = {'checkConditionFields': 'true'}
        denied = self.client.get('/experiment/search', params=params, headers={'Authorization': 'Denied'})
        self.assertEqual(denied.status_code, 403)
        self.assertNotIn('conditionFieldChecks', denied.json())
        with relationshipBatch(self.config, eager=True):
            busy = self.client.get('/experiment/search', params=params)
            self.assertEqual(busy.status_code, 503, busy.text)
            self.assertNotIn('conditionFieldChecks', busy.json())

        statePath = Path(self.config.staticResource.staticPath) / '.relationships' / 'state.json'
        state = json.loads(statePath.read_text(encoding='utf-8'))
        state['status'] = 'source-failed'
        statePath.write_text(json.dumps(state), encoding='utf-8')
        dirty = self.client.get('/experiment/search', params=params)
        self.assertEqual(dirty.status_code, 503, dirty.text)
        self.assertNotIn('conditionFieldChecks', dirty.json())

    def test_http_paging_update_and_authorized_dataset_isolation(self):
        for ID in (2,3):
            self.query.repository.deposit(BaseExperiment(ID, name=f'E{ID}', date=Date.fromString('2026-01-01')))
        first = self.client.get('/experiment/search', params={'pageSize': 1, 'checkConditionFields': 'true'}).json()
        self.assertEqual(first['conditionFieldChecks'], [])
        second = self.client.get('/experiment/search',params={'pageSize':1,'cursor':first['nextCursor']})
        self.assertEqual(second.status_code,200,second.text)
        self.assertEqual(second.json()['items'][0]['experimentId'],2)
        self.assertNotIn('conditionFieldChecks', second.json())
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
        self.assertEqual(self.client.get('/experiment/search', params={'checkConditionFields': 'true'}).status_code, 503)
        for params in [{'pageSize':0},{'pageSize':51},{'host':''},{'condition':['{}']*4},{'cursor':'notbase64'},
                       {'checkConditionFields': 'invalid'}]:
            response=self.client.get('/experiment/search',params=params)
            self.assertEqual(response.status_code,422,response.text)
