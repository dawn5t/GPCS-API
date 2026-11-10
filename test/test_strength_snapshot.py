"""Request snapshots through real HTTP queries and disposable repositories."""
from contextlib import contextmanager
import json
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from infrastructure.config.Service import BaseServiceConfig
from infrastructure.database.StaticResource import PartDB
from model.part.Part import BasePart
from model.part.PartRepository import BasePartRepository
from model.part.Functionality import RbsFunctionality
from model.part.Sequence import PartSequence
from service import part


class StrengthSnapshotHTTPTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root / 'dataset').mkdir()
        self.config = BaseServiceConfig(staticResourcePath=str(self.root / 'dataset'))
        repo = BasePartRepository(PartDB(self.config.staticResource))
        self.ids = [repo.deposit(BasePart(None, RbsFunctionality('rbs'),
                    name=f'Part {i}', sequence=PartSequence('ATGC'))) for i in range(2)]
        self.file = Path(self.config.staticResource.staticPath) / 'strength-display.json'
        app = FastAPI()
        @app.middleware('http')
        async def context(request: Request, call_next):
            request.state.context = SimpleNamespace(config=lambda: self.config)
            return await call_next(request)
        app.include_router(part.router)
        self.client = self.enterContext(TestClient(app))

    def page(self, suffix=''):
        response = self.client.get('/part/view?pageSize=10' + suffix)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()['items']

    def reasons(self, items):
        return [item['strengthSummary']['selectionOutcome'] for item in items]

    def test_page_keeps_snapshot_when_file_changes_during_read(self):
        self.file.write_text(json.dumps({'version': 1, 'rules': []}), encoding='utf-8')
        realOpen = Path.open
        changed = False
        @contextmanager
        def changingOpen(path, *args, **kwargs):
            nonlocal changed
            with realOpen(path, *args, **kwargs) as stream:
                yield stream
            if path == self.file and args and args[0] == 'rb' and not changed:
                changed = True
                self.file.write_text('{bad', encoding='utf-8')
        with patch.object(Path, 'open', changingOpen):
            first = self.page()
        self.assertTrue(changed)
        self.assertEqual(self.reasons(first), ['no-valid-measurements'] * 2)
        self.assertEqual(self.reasons(self.page()), ['default-unavailable'] * 2)
        detail = self.client.get(f'/part/detail/{self.ids[0]}').json()
        self.assertEqual(detail['strengthDisplayDefault']['status'], 'invalid')

    def test_later_requests_see_repair_removal_and_different_dataset(self):
        self.file.write_text('{bad', encoding='utf-8')
        self.assertEqual(self.reasons(self.page()), ['default-unavailable'] * 2)
        self.file.write_text(json.dumps({'version': 1, 'rules': []}), encoding='utf-8')
        self.assertEqual(self.reasons(self.page()), ['no-valid-measurements'] * 2)
        self.file.unlink()
        self.assertEqual(self.reasons(self.page()), ['no-valid-measurements'] * 2)
        self.file.write_text('{bad', encoding='utf-8')
        (self.root / 'other').mkdir()
        other = BaseServiceConfig(staticResourcePath=str(self.root / 'other'))
        repo = BasePartRepository(PartDB(other.staticResource))
        repo.deposit(BasePart(None, RbsFunctionality('rbs'), name='Other', sequence=PartSequence('ATGC')))
        self.config = other
        self.assertEqual(self.reasons(self.page()), ['no-valid-measurements'])
        self.config = BaseServiceConfig(staticResourcePath=str(self.root / 'dataset'))
        self.assertEqual(self.reasons(self.page()), ['default-unavailable'] * 2)

    def test_empty_page_and_missing_detail_do_not_read_preferences(self):
        realOpen = Path.open
        def forbidden(path, *args, **kwargs):
            if path == self.file:
                raise AssertionError('No preference needed without response parts')
            return realOpen(path, *args, **kwargs)
        with patch.object(Path, 'open', forbidden):
            self.assertEqual(self.page('&pageIndex=99'), [])
            self.assertEqual(self.client.get('/part/detail/99999').status_code, 404)
