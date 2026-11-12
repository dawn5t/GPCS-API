import os
import io
import zipfile
import tempfile
import unittest
from types import SimpleNamespace

from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from application.query.Method import MethodQuery
from infrastructure.config.Service import BaseServiceConfig
from infrastructure.versioning.Datetime import Date
from model.method.Method import BaseMethod
from model.method.Operation import BaseOperation, BaseOperatingStep
from service import method


class MethodDocumentHTTPTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        config = BaseServiceConfig(staticResourcePath=folder, temporaryResourcePath=folder)
        MethodQuery(config).repository.deposit(BaseMethod(1, '中文方法', BaseOperation([
            BaseOperatingStep('第一步', r'Measure $x_i^2$.'),
            BaseOperatingStep('第二步', 'Keep the sample at 37 C.')]), date=Date.fromString('2025-01-01'), author='张'))
        self.config = config
        app = FastAPI()

        @app.middleware('http')
        async def context(request: Request, call_next):
            request.state.context = SimpleNamespace(config=lambda: config,
                methodDocumentOptions=lambda: {'pandoc': os.environ.get('GPCS_TEST_PANDOC', 'pandoc'),
                    'chromium': os.environ.get('GPCS_TEST_CHROMIUM', 'chromium')})
            return await call_next(request)
        app.include_router(method.router)
        self.client = self.enterContext(TestClient(app))

    @unittest.skipUnless(os.environ.get('GPCS_TEST_PANDOC'), 'Set GPCS_TEST_PANDOC for real document conversion')
    def test_markdown_download_contains_ordered_steps_metadata_and_formula_source(self):
        response = self.client.get('/method/document/1?format=md')
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIn('中文方法', response.text)
        self.assertIn('$x_i^2$', response.text)
        self.assertLess(response.text.index('第一步'), response.text.index('第二步'))
        self.assertIn('2025-01-01', response.text)
        self.assertIn('attachment;', response.headers['content-disposition'])

    def test_missing_method_and_invalid_format_are_distinct(self):
        self.assertEqual(self.client.get('/method/document/99?format=md').status_code, 404)
        self.assertEqual(self.client.get('/method/document/1?format=exe').status_code, 422)

    @unittest.skipUnless(os.environ.get('GPCS_TEST_PANDOC'), 'Set GPCS_TEST_PANDOC for real document conversion')
    def test_word_is_a_real_docx_with_editable_math_and_chinese_text(self):
        response = self.client.get('/method/document/1?format=docx')
        self.assertEqual(response.status_code, 200, response.text[:200])
        with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
            xml = archive.read('word/document.xml').decode('utf-8')
        self.assertIn('中文方法', xml)
        self.assertIn('m:oMath', xml)
        self.assertIn('第一步', xml)

    @unittest.skipUnless(os.environ.get('GPCS_TEST_CHROMIUM'), 'Set GPCS_TEST_CHROMIUM for real PDF conversion')
    def test_pdf_contains_selectable_chinese_text(self):
        from pypdf import PdfReader
        response = self.client.get('/method/document/1?format=pdf')
        self.assertEqual(response.status_code, 200, response.text[:200])
        document = PdfReader(io.BytesIO(response.content))
        text = '\n'.join(page.extract_text() for page in document.pages)
        self.assertIn('中文方法', text)
        self.assertIn('第一步', text)

    @unittest.skipUnless(os.environ.get('GPCS_TEST_PANDOC'), 'Set GPCS_TEST_PANDOC for real document conversion')
    def test_unsupported_formula_reports_step_instead_of_silent_loss(self):
        MethodQuery(self.config).repository.deposit(BaseMethod(2, 'Invalid formula', BaseOperation([
            BaseOperatingStep('Bad equation', r'$\unsupportedCommand{x}$')]), date=Date.fromString('2025-01-01')))
        response = self.client.get('/method/document/2?format=docx')
        self.assertEqual(response.status_code, 422, response.text[:500])
        self.assertIn('Bad equation', response.json()['detail'])

    @unittest.skipUnless(os.environ.get('GPCS_TEST_PANDOC'), 'Set GPCS_TEST_PANDOC for real document conversion')
    def test_unavailable_image_has_a_step_error_and_is_not_fetched(self):
        MethodQuery(self.config).repository.deposit(BaseMethod(2, 'Invalid image', BaseOperation([
            BaseOperatingStep('Image step', '![private](http://127.0.0.1/private.png)')]), date=Date.fromString('2025-01-01')))
        response = self.client.get('/method/document/2?format=md')
        self.assertEqual(response.status_code, 422, response.text)
        self.assertIn('Image step', response.json()['detail'])
