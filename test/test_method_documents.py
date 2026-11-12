import os
import io
import zipfile
import base64
from pathlib import Path
from unittest.mock import patch
import builtins
import threading
from concurrent.futures import ThreadPoolExecutor, TimeoutError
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
from infrastructure.reference.Reference import LinkReference
from infrastructure.reference.ReferenceCollection import ReferenceList
from service import method


class MethodDocumentHTTPTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.folder = folder
        config = BaseServiceConfig(staticResourcePath=folder, temporaryResourcePath=folder)
        MethodQuery(config).repository.deposit(BaseMethod(1, '中文方法', BaseOperation([
            BaseOperatingStep('第一步', r'Measure $x_i^2$.'),
            BaseOperatingStep('第二步', 'Keep the sample at 37 C.')]), date=Date.fromString('2025-01-01'), author='张'))
        self.config = config
        self.options = {'pandoc': os.environ.get('GPCS_TEST_PANDOC', 'pandoc'),
                        'chromium': os.environ.get('GPCS_TEST_CHROMIUM', 'chromium')}
        app = FastAPI()

        @app.middleware('http')
        async def context(request: Request, call_next):
            request.state.context = SimpleNamespace(config=lambda: config,
                allowCommand=lambda: True,
                methodDocumentOptions=lambda: self.options)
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

    @unittest.skipUnless(os.environ.get('GPCS_TEST_CHROMIUM') and os.environ.get('GPCS_TEST_PANDOC'), 'Set both converter paths')
    def test_shared_rich_sample_in_all_three_formats(self):
        from PIL import Image
        from pypdf import PdfReader
        buffer = io.BytesIO()
        Image.new('RGB', (120, 40), '#176f60').save(buffer, 'PNG')
        image = base64.b64encode(buffer.getvalue()).decode('ascii')
        description = r'''中文说明，保留公式 $x_i^2 + \nu$。

$$\frac{a_1 + b^2}{c}$$

$$\begin{pmatrix}1 & 2 \\ 3 & 4\end{pmatrix}$$

| Reagent | Value |
| --- | --- |
| Buffer | 10 |

`$code$` and prices $5 and $10.
'''
        description += '\n![Sample image](data:image/png;base64,' + image + ')\n'
        method = BaseMethod(3, '中文综合方法', BaseOperation([
            BaseOperatingStep('步骤一', description), BaseOperatingStep('步骤二', 'Finish the experiment.')]),
            date=Date.fromString('2025-01-01'), author='张',
            references=ReferenceList([LinkReference('https://example.org/protocol')]))
        MethodQuery(self.config).repository.deposit(method)
        for format in ('md', 'docx', 'pdf'):
            with self.subTest(format=format):
                response = self.client.get('/method/document/3', params={'format': format})
                self.assertEqual(response.status_code, 200, response.text[:500])
                if format == 'md':
                    self.assertIn(r'\nu', response.text)
                    self.assertIn('data:image/png;base64,', response.text)
                    self.assertIn('example.org/protocol', response.text)
                elif format == 'docx':
                    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
                        xml = archive.read('word/document.xml').decode('utf-8')
                        self.assertIn('m:f', xml)
                        self.assertIn('m:m', xml)
                        self.assertIn('w:tbl', xml)
                        self.assertTrue(any(name.startswith('word/media/') for name in archive.namelist()))
                        self.assertIn('example.org/protocol', archive.read('word/_rels/document.xml.rels').decode('utf-8'))
                else:
                    pdf = PdfReader(io.BytesIO(response.content))
                    text = '\n'.join(page.extract_text() for page in pdf.pages)
                    self.assertIn('中文综合方法', text)
                    self.assertIn('步骤二', text)
                    self.assertIn('$5 and $10', text)
                    self.assertTrue(any(page.images for page in pdf.pages))
                if os.environ.get('GPCS_DOCUMENT_PROOF_DIR'):
                    Path(os.environ['GPCS_DOCUMENT_PROOF_DIR'], f'method-rich.{format}').write_bytes(response.content)

    def test_missing_converter_and_input_limit_have_distinct_status(self):
        self.options['pandoc'] = str(Path(self.folder) / 'missing-gpcs-pandoc.exe')
        self.assertEqual(self.client.get('/method/document/1?format=md').status_code, 503)
        self.options['maxInputBytes'] = 1
        self.assertEqual(self.client.get('/method/document/1?format=md').status_code, 413)

    @unittest.skipUnless(os.environ.get('GPCS_TEST_PANDOC'), 'Set GPCS_TEST_PANDOC for real document conversion')
    def test_missing_optional_image_dependency_does_not_disable_text_documents(self):
        MethodQuery(self.config).repository.deposit(BaseMethod(2, 'Image', BaseOperation([
            BaseOperatingStep('Image step', '![sample](data:image/png;base64,aGVsbG8=)')]), date=Date.fromString('2025-01-01')))
        with patch.dict('sys.modules', {'PIL': None}):
            self.assertEqual(self.client.get('/method/document/1?format=md').status_code, 200)
            response = self.client.get('/method/document/2?format=md')
            self.assertEqual(response.status_code, 503)
            self.assertIn('Image step', response.json()['detail'])

    @unittest.skipUnless(os.environ.get('GPCS_TEST_PANDOC'), 'Set GPCS_TEST_PANDOC for real document conversion')
    def test_document_reads_complete_source_before_a_delete_can_interleave(self):
        entered, release = threading.Event(), threading.Event()
        original = builtins.open

        def paused_read(filename, mode='r', *args, **kwargs):
            stream = original(filename, mode, *args, **kwargs)
            if mode == 'r' and str(filename).replace('\\', '/').endswith('/method/1/operation.md'):
                entered.set()
                if not release.wait(5):
                    stream.close()
                    raise AssertionError('Source read was not released')
            return stream

        with patch('builtins.open', side_effect=paused_read), ThreadPoolExecutor(2) as pool:
            download = pool.submit(self.client.get, '/method/document/1?format=md')
            try:
                self.assertTrue(entered.wait(5))
                deleting = pool.submit(self.client.post, '/method/delete', json={'itemIDs': [1]})
                with self.assertRaises(TimeoutError):
                    deleting.result(timeout=0.2)
            finally:
                release.set()
            document = download.result(timeout=10)
            self.assertEqual(document.status_code, 200, document.text)
            self.assertIn('第一步', document.text)
            self.assertEqual(deleting.result(timeout=10).json(), [True])
