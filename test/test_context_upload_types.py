import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from infrastructure.config.Service import BaseServiceConfig
from infrastructure.database.StaticResource import TemplateDB
from infrastructure.localization.Lookup import LookupTranslation
from model.template.FileTemplate import FileTemplate, TemplateFile
from model.template.TemplateRepository import FileTemplateRepository
from service import context
from test_infrastructure.annotations.fixtures import write_genbank


class ContextUploadTypeHTTPTests(unittest.TestCase):
    def test_translation_and_other_survive_upload_detail_and_filter(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            config = BaseServiceConfig(staticResourcePath=folder, temporaryResourcePath=folder)
            template = TemplateFile('synthetic', '.gb', staticPath=str(root / 'nonexistent-template'),
                                    translation=LookupTranslation({}))
            FileTemplateRepository(TemplateDB(config.staticResource)).deposit(
                FileTemplate(1, 'Genbank', 'context', [template], subtype='Genbank'))
            app = FastAPI()
            @app.middleware('http')
            async def dataset(request: Request, call_next):
                request.state.context = SimpleNamespace(config=lambda: config, allowCommand=lambda: True,
                                                        currentLocale=lambda: 'en')
                return await call_next(request)
            app.include_router(context.router)
            content = write_genbank(root / 'synthetic.gb').read_bytes()
            with TestClient(app) as client:
                for kind in ['translation', 'other']:
                    with self.subTest(kind=kind):
                        payload = {'fileType': 'Genbank', 'metadata': [
                            {'ID': 1, 'value': 'Synthetic host'}, {'ID': 2, 'value': kind},
                            {'ID': 3, 'value': kind}]}
                        response = client.post('/context/register', data={'data': json.dumps(payload)},
                                               files={'files': ('synthetic.gb', content, 'application/octet-stream')})
                        self.assertEqual(response.status_code, 200, response.text)
                        ID = response.json()['contextID']
                        self.assertGreater(ID, 0, response.text)
                        detail = client.get(f'/context/detail/{ID}')
                        self.assertEqual(detail.status_code, 200, detail.text)
                        self.assertEqual(detail.json()['type'], kind)
                        listing = client.get('/context/view', params={'types': kind}).json()
                        self.assertEqual([item['ID'] for item in listing['items']], [ID])
                        self.assertEqual(listing['pagination']['itemCount'], 1)
                self.assertEqual(client.get('/context/facets').json()['types'], ['other', 'translation'])
