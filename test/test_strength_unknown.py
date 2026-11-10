"""Unknown measurements remain readable through the real part HTTP routes."""
import tempfile
import hashlib
import json
from pathlib import Path
import unittest
from types import SimpleNamespace

from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from infrastructure.config.Service import BaseServiceConfig
from infrastructure.database.StaticResource import PartDB
from model.environment.Environment import BaseEnvironment
from model.part.Functionality import RbsFunctionality
from model.part.Part import BasePart
from model.part.PartRepository import BasePartRepository
from model.part.Property import BaseProperty
from model.part.PropertyCollection import PropertyList
from model.part.Sequence import PartSequence
from model.quantity.Measure import BaseMeasure
from service.part import router


class UnknownStrengthHTTPTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.config = BaseServiceConfig(staticResourcePath=temporary.name,
                                        temporaryResourcePath=temporary.name)
        self.repository = BasePartRepository(PartDB(self.config.staticResource))
        app = FastAPI()

        @app.middleware('http')
        async def context(request: Request, call_next):
            request.state.context = SimpleNamespace(config=lambda: self.config)
            return await call_next(request)

        app.include_router(router)
        self.client = self.enterContext(TestClient(app, raise_server_exceptions=False))

    def save(self, values):
        part = BasePart(8, RbsFunctionality(), name='Unknown strength fixture',
                        sequence=PartSequence('ATCG'))
        collection = part.functionality.getProperty('strength')
        for index, value in enumerate(values):
            environment = BaseEnvironment({BaseMeasure('time', index, 'h')})
            collection.setProperties(
                PropertyList({BaseProperty('strength', BaseMeasure('strength', value, 'AU'))}),
                environment)
        self.repository.deposit(part)

    def test_page_skips_unknown_strength_and_selects_zero(self):
        self.save([None, 0])

        response = self.client.get('/part/view?pageSize=20')

        self.assertEqual(response.status_code, 200, response.text)
        summary = response.json()['items'][0]['strengthSummary']
        self.assertEqual(summary['selectionOutcome'], 'first-valid-default')
        self.assertEqual(summary['measurement']['measure']['value'], 0)


    def test_detail_preserves_unknown_value_without_selecting_it(self):
        self.save([None, 0])

        response = self.client.get('/part/detail/8')

        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        records = body['properties']['strength']
        self.assertEqual([item['measure']['value'] for item in records], [None, 0])
        self.assertFalse(records[0]['displayEligible'])
        self.assertIsNone(records[0]['measurementID'])
        self.assertEqual(body['strengthSummary']['measurement']['measure']['value'], 0)

    def test_configured_and_failed_defaults_agree_between_real_list_and_detail(self):
        self.save([None, 0, 2])
        rule = {'id': 'synthetic', 'enabled': True,
                'part': {'ID': 8, 'name': 'Unknown strength fixture',
                         'sequenceSha256': hashlib.sha256(b'ATCG').hexdigest()},
                'match': {'unit': 'AU', 'referenceID': None,
                          'environment': [{'name': 'time', 'value': 2, 'unit': 'h'}]}}
        path = Path(self.config.staticResource.staticPath) / 'strength-display.json'
        for state, reason, value in [('valid', 'display-default', 2),
                                     ('missing', 'default-unavailable', None),
                                     ('ambiguous', 'default-ambiguous', None),
                                     ('invalid', 'default-unavailable', None),
                                     ('disabled', 'first-valid-default', 0)]:
            with self.subTest(state=state):
                current = json.loads(json.dumps(rule))
                if state == 'missing':
                    current['part']['name'] = 'changed name'
                if state == 'disabled':
                    current['enabled'] = False
                rules = [current]
                if state == 'ambiguous':
                    other = json.loads(json.dumps(rule))
                    other['id'] = 'another'
                    rules.append(other)
                payload = '{bad' if state == 'invalid' else json.dumps({'version': 1, 'rules': rules})
                path.write_text(payload, encoding='utf-8')
                summaries = []
                for url in ['/part/view?pageSize=20', '/part/detail/8']:
                    response = self.client.get(url)
                    self.assertEqual(response.status_code, 200, response.text)
                    body = response.json()
                    summaries.append((body['items'][0] if 'items' in body else body)['strengthSummary'])
                self.assertEqual(summaries[0], summaries[1])
                self.assertEqual(summaries[0]['selectionOutcome'], reason)
                measurement = summaries[0]['measurement']
                self.assertEqual(measurement['measure']['value'] if measurement else None, value)
                self.assertEqual(path.read_text(encoding='utf-8'), payload)

    def test_all_unknown_measurements_return_explicit_empty_summary(self):
        self.save([None])

        for url in ['/part/view?pageSize=20', '/part/detail/8']:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200, response.text)
                body = response.json()
                item = body['items'][0] if 'items' in body else body
                self.assertEqual(item['strengthSummary'], {
                    'version': 1, 'selectionOutcome': 'no-valid-measurements', 'measurement': None})


if __name__ == '__main__':
    unittest.main()
