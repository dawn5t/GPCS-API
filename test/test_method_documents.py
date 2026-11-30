import builtins
import threading
from concurrent.futures import ThreadPoolExecutor, TimeoutError
import tempfile
import unittest
from unittest.mock import patch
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
        self.folder = folder
        config = BaseServiceConfig(staticResourcePath=folder, temporaryResourcePath=folder)
        MethodQuery(config).repository.deposit(BaseMethod(1, '中文方法', BaseOperation([
            BaseOperatingStep('第一步', r'Measure $x_i^2$.'),
            BaseOperatingStep('第二步', 'Keep the sample at 37 C.')]), date=Date.fromString('2025-01-01'), author='张'))
        self.config = config
        self.options = {}
        self.activeConfig = config
        app = FastAPI()

        @app.middleware('http')
        async def context(request: Request, call_next):
            request.state.context = SimpleNamespace(config=lambda: self.activeConfig,
                allowCommand=lambda: True,
                methodDocumentOptions=lambda: self.options)
            return await call_next(request)
        app.include_router(method.router)
        self.client = self.enterContext(TestClient(app))

    def test_markdown_requires_no_converters_and_preserves_metadata_and_steps(self):
        with patch.dict('os.environ', {'PATH': ''}), patch.dict('sys.modules', {'PIL': None}), \
                patch('subprocess.run', side_effect=AssertionError('No external converter')):
            response = self.client.get('/method/document/1')
        self.assertEqual(response.status_code, 200, response.text)
        for value in ['中文方法', '2025-01-01', '张', '$x_i^2$']:
            self.assertIn(value, response.text)
        self.assertLess(response.text.index('第一步'), response.text.index('第二步'))
        self.assertIn('method-1.md', response.headers['content-disposition'])
        self.assertIn('text/markdown', response.headers['content-type'])
        self.assertEqual(response.headers['cache-control'], 'no-store')
        self.assertEqual(response.headers['x-content-type-options'], 'nosniff')

    def test_missing_methods_and_removed_formats_are_explicit(self):
        self.assertEqual(self.client.get('/method/document/99').status_code, 404)
        for format in ['pdf', 'docx', 'exe']:
            self.assertEqual(self.client.get('/method/document/1', params={'format': format}).status_code, 422)

    def test_markdown_preserves_formula_and_image_source_without_fetching_assets(self):
        body = r"""中文 $\nu$ 与 $\unsupportedCommand{x}$。

$$\begin{pmatrix}1 & 2 \\ 3 & 4\end{pmatrix}$$

![local](assets/sample.png)
![remote](https://example.invalid/image.png)
![embedded](data:image/png;base64,aGVsbG8=)

| A | B |
|---|---|
| 1 | 2 |
"""
        MethodQuery(self.config).repository.deposit(BaseMethod(2, 'Name [x] *bold*',
            BaseOperation([BaseOperatingStep('Step.with.dot', body)]), date=Date.fromString('2025-01-01')))
        with patch('subprocess.run', side_effect=AssertionError('No conversion')), \
                patch('socket.create_connection', side_effect=AssertionError('No asset fetch')):
            response = self.client.get('/method/document/2?format=md')
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIn(body, response.text)
        self.assertIn(r'Name \[x\] \*bold\*', response.text)
        self.assertIn(r'Step\.with\.dot', response.text)

    def test_input_and_output_limits_return_413(self):
        for field in ['maxInputBytes', 'maxOutputBytes']:
            with self.subTest(field=field):
                self.options = {field: 1}
                self.assertEqual(self.client.get('/method/document/1').status_code, 413)

    def test_download_uses_current_dataset(self):
        other = self.enterContext(tempfile.TemporaryDirectory())
        self.activeConfig = BaseServiceConfig(staticResourcePath=other, temporaryResourcePath=other)
        self.assertEqual(self.client.get('/method/document/1').status_code, 404)
        MethodQuery(self.activeConfig).repository.deposit(BaseMethod(1, 'Other dataset',
            BaseOperation([BaseOperatingStep('Step', 'Different body')]), date=Date.fromString('2025-01-01')))
        response = self.client.get('/method/document/1')
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIn('Other dataset', response.text)
        self.assertNotIn('中文方法', response.text)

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
