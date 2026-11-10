"""HTTP tests use a patched single-Part query and real disposable config files."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch

from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from application.query.Result import Measure, Distribution
from service import part


class StrengthDisplayHTTPTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.config = SimpleNamespace(staticResource=SimpleNamespace(staticPath=str(self.root)))
        self.app = FastAPI()

        @self.app.middleware('http')
        async def context(request: Request, call_next):
            request.state.context = SimpleNamespace(config=lambda: self.config)
            return await call_next(request)

        self.app.include_router(part.router)
        self.client = TestClient(self.app)
        self.addCleanup(self.client.close)
        patcher = patch.object(part, 'PartQuery')
        self.query = patcher.start()
        self.addCleanup(patcher.stop)
        self.query.return_value.exists.return_value = True
        self.environment = [{'name': 'strain', 'value': 'E.coli MG1655', 'unit': ''},
                            {'name': 'time', 'value': 5, 'unit': 'h'}]
        self.strength = SimpleNamespace(name='strength', property=Measure('strength', 0, 'AU', Distribution([0, 1], [2, 1])),
            environment=[Measure(**entry) for entry in self.environment], referenceID=None, calibrationID=14)
        self.result = SimpleNamespace(ID=8, name='example', functionality='RBS', note='original note',
            properties=[self.strength], references=[], sequence=SimpleNamespace(
                sequence='ATGC', start=0, insertStart=0, insertStop=4, regions=[],
                featuresVersion=1, features=[], featureCoordinateSystem='zero-based-half-open',
                sequenceSha256=hashlib.sha256(b'ATGC').hexdigest(), sourceFiles=[]))
        self.query.return_value.viewDetail.return_value = self.result
        self.rule = {'id': 'example-display', 'enabled': True,
                     'part': {'ID': 8, 'name': 'example', 'sequenceSha256': self.result.sequence.sequenceSha256},
                     'match': {'unit': 'AU', 'referenceID': None, 'environment': self.environment}}

    def test_openapi_explains_strength_selection_outcome(self):
        response = self.client.get('/openapi.json')
        self.assertEqual(response.status_code, 200)
        schema = response.json()['components']['schemas']['StrengthSummary']
        self.assertNotIn('reason', schema['properties'])
        self.assertIn('Default strength selection outcome',
                      schema['properties']['selectionOutcome']['description'])
        self.assertEqual(self.get()['strengthSummary']['selectionOutcome'], 'first-valid-default')

    def configure(self):
        (self.root / 'strength-display.json').write_text(json.dumps({'version': 1, 'rules': [self.rule]}), encoding='utf-8')

    def get(self, suffix=''):
        response = self.client.get('/part/detail/8' + suffix)
        self.assertEqual(response.status_code, 200)
        return response.json()

    def test_response_preserves_original_measurements_and_adds_content_identity(self):
        self.configure()
        before = (self.root / 'strength-display.json').read_bytes()
        body = self.get()
        record = body['properties']['strength'][0]
        self.assertEqual(record['measure'], {'name': 'strength', 'value': 0, 'unit': 'AU',
            'distribution': {'values': [0, 1], 'densities': [2, 1]}})
        self.assertEqual(record['calibrationID'], 14)
        self.assertIsNone(record['referenceID'])
        self.assertEqual(record['measurementIdentityScope'], 'content')
        self.assertRegex(record['measurementID'], r'^[0-9a-f]{64}$')
        self.assertEqual(body['strengthDisplayDefault'], {'version': 1, 'status': 'selected',
            'ruleID': 'example-display', 'measurementID': record['measurementID']})
        self.assertEqual(body['sequence'], 'ATGC')
        self.assertEqual(body['note'], 'original note')
        self.assertEqual((self.root / 'strength-display.json').read_bytes(), before)
        self.assertNotIn('standard', str(body).lower())
        self.query.return_value.view.assert_not_called()
        self.query.return_value.viewDetail.assert_called_once_with(8)

    def test_no_config_and_malformed_config_leave_detail_usable(self):
        self.assertEqual(self.get()['strengthDisplayDefault']['status'], 'unconfigured')
        self.assertEqual(list(self.root.iterdir()), [])
        (self.root / 'strength-display.json').write_text('{bad', encoding='utf-8')
        body = self.get()
        self.assertEqual(body['strengthDisplayDefault']['status'], 'invalid')
        self.assertEqual(body['properties']['strength'][0]['measure']['value'], 0)
        self.assertNotIn(str(self.root), json.dumps(body))

    def test_client_query_cannot_supply_or_override_default(self):
        self.assertEqual(self.get('?strengthDisplayDefault=selected&ruleID=evil&measurementID=evil')['strengthDisplayDefault']['status'], 'unconfigured')
        self.configure()
        self.assertEqual(self.get('?ruleID=evil')['strengthDisplayDefault']['ruleID'], 'example-display')
        parameters = self.app.openapi()['paths']['/part/detail/{ID}']['get']['parameters']
        self.assertEqual([parameter['name'] for parameter in parameters], ['ID'])

    def test_ambiguous_duplicate_records_keep_same_content_id(self):
        self.configure()
        self.result.properties.append(deepcopy(self.strength))
        body = self.get()
        records = body['properties']['strength']
        self.assertEqual(records[0]['measurementID'], records[1]['measurementID'])
        self.assertEqual(body['strengthDisplayDefault']['status'], 'ambiguous')
        self.assertIsNone(body['strengthDisplayDefault']['measurementID'])

    def test_ids_survive_reorder_and_change_when_provenance_changes(self):
        first = self.get()['properties']['strength'][0]['measurementID']
        self.strength.environment.reverse()
        other = deepcopy(self.strength)
        other.property.value = 42
        self.result.properties.insert(0, other)
        records = self.get()['properties']['strength']
        self.assertEqual(first, records[1]['measurementID'])
        self.assertNotEqual(first, records[0]['measurementID'])
        self.strength.methodID = 2
        self.assertNotEqual(first, self.get()['properties']['strength'][1]['measurementID'])

    def test_non_strength_fields_remain_ordinary_and_method_is_not_guessed(self):
        other = deepcopy(self.strength)
        other.name = 'length'
        self.result.properties.append(other)
        body = self.get()
        self.assertIsNone(body['properties']['length'][0]['measurementID'])
        self.assertIsNone(body['properties']['length'][0]['measurementIdentityScope'])
        self.assertNotIn('methodID', body['properties']['strength'][0])

    def test_missing_part_preserves_404(self):
        self.query.return_value.exists.return_value = False
        self.assertEqual(self.client.get('/part/detail/999').status_code, 404)
        self.query.return_value.viewDetail.assert_not_called()

    def test_raw_boolean_and_string_values_do_not_receive_identity_or_default(self):
        self.configure()
        for value in [True, False, '1', '']:
            with self.subTest(value=value):
                self.strength.property.value = value
                body = self.get()
                record = body['properties']['strength'][0]
                self.assertEqual(body['strengthDisplayDefault']['status'], 'missing')
                self.assertIsNone(record['measurementID'])
                self.assertIsNone(record['measurementIdentityScope'])
                # Existing Measure serialization coerces bool to int. This
                # change guards selection without changing that legacy field.
                self.assertEqual(record['measure']['value'], int(value) if type(value) is bool else value)
                self.assertEqual(record['calibrationID'], 14)

    def test_raw_boolean_does_not_make_valid_numeric_default_ambiguous(self):
        self.configure()
        invalid = deepcopy(self.strength)
        self.result.properties = [invalid, self.strength]
        for invalidValue in [True, False]:
            for validValue in [0, 1]:
                with self.subTest(invalidValue=invalidValue, validValue=validValue):
                    invalid.property.value = invalidValue
                    self.strength.property.value = validValue
                    body = self.get()
                    records = body['properties']['strength']
                    self.assertIsNone(records[0]['measurementID'])
                    self.assertEqual(records[1]['measurementIdentityScope'], 'content')
                    self.assertEqual(body['strengthDisplayDefault']['status'], 'selected')
                    self.assertEqual(body['strengthDisplayDefault']['measurementID'], records[1]['measurementID'])

    def test_raw_boolean_environment_cannot_match_numeric_condition(self):
        for invalidValue, validValue in [(True, 1), (False, 0)]:
            with self.subTest(invalidValue=invalidValue):
                self.rule['match']['environment'][1]['value'] = validValue
                self.configure()
                self.strength.environment[1].value = invalidValue
                body = self.get()
                record = body['properties']['strength'][0]
                self.assertEqual(body['strengthDisplayDefault']['status'], 'missing')
                self.assertIsNone(record['measurementID'])
                self.assertIsNone(record['measurementIdentityScope'])
                self.assertEqual(record['environment'][1]['value'], validValue)
                self.strength.environment[1].value = validValue
                self.assertEqual(self.get()['strengthDisplayDefault']['status'], 'selected')


    def page(self, suffix=''):
        page = SimpleNamespace(successful=True, IDs=[8], functionalities=['RBS'],
            names=['example'], sequences=['TG'], propertyDetails=[self.result],
            pagination=SimpleNamespace(pageCount=1, pageIndex=0, itemCount=1, start=0, stop=1))
        self.query.return_value.view.return_value = page
        self.query.return_value.viewByProperty.return_value = page
        response = self.client.get('/part/view?pageSize=20' + suffix)
        self.assertEqual(response.status_code, 200)
        self.query.return_value.viewDetail.assert_not_called()
        return response.json()['items'][0]

    def test_page_summary_is_one_measurement_and_matches_detail(self):
        other = deepcopy(self.strength)
        other.property.value = 77
        other.environment[0].value = 'different host'
        self.result.properties.insert(0, other)
        self.configure()
        item = self.page()
        self.assertEqual(item['sequence'], 'TG')
        self.assertNotIn('properties', item)
        self.assertNotIn('features', item)
        self.assertEqual(item['strengthSummary']['measurement']['measure']['value'], 0)
        self.assertEqual(item['strengthSummary'], self.get()['strengthSummary'])

    def test_page_fallback_skips_invalid_and_accepts_zero(self):
        invalid = deepcopy(self.strength)
        self.result.properties.insert(0, invalid)
        for value in [True, False, '1', '']:
            invalid.property.value = value
            summary = self.page()['strengthSummary']
            self.assertEqual(summary['selectionOutcome'], 'first-valid-default')
            self.assertEqual(summary['measurement']['measure']['value'], 0)
            self.assertTrue(summary['measurement']['displayEligible'])

    def test_property_filtered_page_has_same_summary(self):
        item = self.page('&propertyFilter=strength>0')
        self.query.return_value.viewByProperty.assert_called_once()
        self.query.return_value.view.assert_not_called()
        self.assertEqual(item['strengthSummary'], self.get()['strengthSummary'])

    def test_page_empty_strength_is_explicit(self):
        self.result.properties = []
        self.assertEqual(self.page()['strengthSummary'],
                         {'version': 1, 'selectionOutcome': 'no-valid-measurements', 'measurement': None})

    def test_page_invalid_and_missing_defaults_fail_closed(self):
        self.configure()
        self.result.name = 'changed'
        self.assertEqual(self.page()['strengthSummary']['selectionOutcome'], 'default-unavailable')
        (self.root / 'strength-display.json').write_text('{bad', encoding='utf-8')
        self.assertIsNone(self.page()['strengthSummary']['measurement'])

    def test_page_duplicate_configured_measurement_is_ambiguous(self):
        self.configure()
        self.result.properties.append(deepcopy(self.strength))
        self.assertEqual(self.page()['strengthSummary'],
                         {'version': 1, 'selectionOutcome': 'default-ambiguous', 'measurement': None})


if __name__ == '__main__':
    unittest.main()
