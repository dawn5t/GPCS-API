"""Bounded conversion of authorized method content; never accepts client file paths."""
import base64
from dataclasses import dataclass
from functools import lru_cache
import io
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import tempfile
from threading import BoundedSemaphore
from time import monotonic

class DocumentError(Exception):
    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class DocumentOptions:
    pandoc: str = 'pandoc'
    chromium: str = 'chromium'
    assetRoot: str = ''
    maxInputBytes: int = 2_000_000
    maxAssetBytes: int = 2_000_000
    maxTotalAssetBytes: int = 10_000_000
    maxImagePixels: int = 4_000_000
    maxOutputBytes: int = 20_000_000
    timeoutSeconds: int = 30
    concurrency: int = 2

    def __post_init__(self):
        if any(value <= 0 for value in (self.maxInputBytes, self.maxAssetBytes,
                self.maxTotalAssetBytes, self.maxImagePixels, self.maxOutputBytes,
                self.timeoutSeconds, self.concurrency)):
            raise ValueError('Document limits must be positive.')


def plainMarkdown(value: object) -> str:
    return re.sub(r'([\\`*_{}\[\]<>#+.!|$-])', r'\\\1', str(value or '').replace('\n', ' '))


def methodMarkdown(method) -> str:
    sections = [f'# {plainMarkdown(method.name)}',
                f'ID: {method.ID}  \nDate: {plainMarkdown(method.date)}  \nAuthor: {plainMarkdown(method.author)}']
    for index, step in enumerate(method.operations, 1):
        sections.extend([f'## {index}. {plainMarkdown(step.name)}', step.description])
    if method.references:
        sections.append('## References')
        for ref in method.references:
            label = plainMarkdown(': '.join(value for value in (ref.namespace, ref.ID) if value))
            link = ref.link
            if re.match(r'^https?://[^\s<>]+$', link or ''):
                sections.append(f'- [{label}](<{link}>)')
            else:
                sections.append(f'- {label}')
    return '\n\n'.join(sections) + '\n'


class MethodDocumentConverter:
    def __init__(self, options: DocumentOptions):
        self.options = options
        self.slots = BoundedSemaphore(options.concurrency)

    def remaining(self, deadline: float) -> float:
        seconds = deadline - monotonic()
        if seconds <= 0:
            raise DocumentError('Document conversion timed out.', 504)
        return seconds

    def pandoc(self, source: bytes, *args: str, deadline: float) -> bytes:
        try:
            result = subprocess.run([self.options.pandoc, '--fail-if-warnings', *args],
                input=source, capture_output=True, timeout=self.remaining(deadline),
                creationflags=subprocess.CREATE_NO_WINDOW if hasattr(subprocess, 'CREATE_NO_WINDOW') else 0)
        except FileNotFoundError as error:
            raise DocumentError('Document converter is not configured.', 503) from error
        except subprocess.TimeoutExpired as error:
            raise DocumentError('Document conversion timed out.', 504) from error
        if result.returncode:
            raise DocumentError('Document conversion failed: ' + result.stderr.decode('utf-8', errors='replace')[:2000])
        return result.stdout

    def prepare(self, markdown: str, deadline: float):
        source = markdown.encode('utf-8')
        if len(source) > self.options.maxInputBytes:
            raise DocumentError('Method content exceeds the document size limit.', 413)
        tree = json.loads(self.pandoc(source, '-f', 'markdown+tex_math_dollars', '-t', 'json', deadline=deadline))
        totalAssets = 0
        currentSection = 'metadata'
        formulas = []

        def visit(node):
            nonlocal totalAssets
            if isinstance(node, list):
                for item in node:
                    visit(item)
                return
            if not isinstance(node, dict):
                return
            kind, content = node.get('t'), node.get('c')
            if kind == 'Math':
                formulas.append((content[1], currentSection))
            if kind in ('RawBlock', 'RawInline'):
                raise DocumentError(f'{currentSection}: raw HTML/TeX is not supported; use Markdown syntax.')
            if kind == 'Image':
                href = content[2][0]
                match = re.fullmatch(r'data:image/(png|jpeg);base64,([A-Za-z0-9+/=\s]+)', href)
                if match:
                    try:
                        data = base64.b64decode(match[2], validate=True)
                    except ValueError as error:
                        raise DocumentError(f'{currentSection}: invalid image data.') from error
                elif href.startswith('assets/') and self.options.assetRoot:
                    root = Path(self.options.assetRoot).resolve()
                    file = (root / href[7:]).resolve()
                    if not file.is_relative_to(root) or not file.is_file():
                        raise DocumentError(f'{currentSection}: image asset is unavailable: {href}')
                    if file.stat().st_size > self.options.maxAssetBytes:
                        raise DocumentError(f'{currentSection}: image exceeds size limit.', 413)
                    data = file.read_bytes()
                else:
                    raise DocumentError(f'{currentSection}: unsupported image source: {href[:200]}. Use embedded PNG/JPEG or configured assets/.')
                totalAssets += len(data)
                if len(data) > self.options.maxAssetBytes or totalAssets > self.options.maxTotalAssetBytes:
                    raise DocumentError(f'{currentSection}: image size limit exceeded.', 413)
                try:
                    from PIL import Image
                except ImportError as error:
                    raise DocumentError(f'{currentSection}: image support is not installed.', 503) from error
                try:
                    with Image.open(io.BytesIO(data)) as image:
                        if image.format not in ('PNG', 'JPEG') or image.width * image.height > self.options.maxImagePixels:
                            raise DocumentError(f'{currentSection}: unsupported image format or pixel count.', 413)
                        mime = 'png' if image.format == 'PNG' else 'jpeg'
                        image.verify()
                except (OSError, ValueError, Image.DecompressionBombError) as error:
                    raise DocumentError(f'{currentSection}: unreadable image.') from error
                content[2][0] = f'data:image/{mime};base64,' + base64.b64encode(data).decode('ascii')
            if kind == 'Link' and not re.match(r'^(https?://|#)', content[2][0]):
                raise DocumentError(f'{currentSection}: unsupported reference link.')
            visit(content)

        for block in tree['blocks']:
            if block.get('t') == 'Header' and block['c'][0] == 2:
                currentSection = 'Step ' + ''.join(item.get('c', ' ') for item in block['c'][2] if item.get('t') in ('Str', 'Space'))
            visit(block)
        return json.dumps(tree, ensure_ascii=False).encode('utf-8'), formulas

    def pdf(self, source: bytes, deadline: float) -> bytes:
        body = self.pandoc(source, '-f', 'json', '-t', 'html5', '--mathml', deadline=deadline).decode('utf-8')
        # All images are validated embedded data. No scripts or external resources are permitted.
        document = '''<!doctype html><html lang="zh"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; font-src 'none'">
<title>Method</title><style>
@page { size: A4; margin: 18mm; }
body { font-family: 'Noto Sans CJK SC','Microsoft YaHei',sans-serif; font-size: 11pt; line-height: 1.6; color: #172126; }
h1 { font-size: 20pt; } h2 { font-size: 14pt; break-after: avoid; }
p, li { orphans: 3; widows: 3; } img { max-width: 100%; max-height: 220mm; }
table { border-collapse: collapse; width: 100%; } th, td { border: 1px solid #aaa; padding: 6px; }
tr, img, .math { break-inside: avoid; } pre { white-space: pre-wrap; overflow-wrap: anywhere; }
math[display=block] { max-width: 100%; font-size: 12pt; margin: 1em 0; }
a { color: #176f60; overflow-wrap: anywhere; }
</style></head><body>''' + body + '</body></html>'
        with tempfile.TemporaryDirectory(prefix='gpcs-document-') as folder:
            root = Path(folder)
            html = root / 'method.html'
            output = root / 'method.pdf'
            html.write_text(document, encoding='utf-8')
            try:
                process = subprocess.Popen([self.options.chromium, '--headless', '--disable-gpu',
                    '--no-first-run', '--disable-background-networking', '--disable-extensions',
                    '--host-resolver-rules=MAP * ~NOTFOUND', '--no-pdf-header-footer',
                    '--run-all-compositor-stages-before-draw', f'--user-data-dir={root / "profile"}',
                    f'--print-to-pdf={output}', html.as_uri()], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0,
                    start_new_session=os.name != 'nt')
            except FileNotFoundError as error:
                raise DocumentError('PDF browser is not configured.', 503) from error
            try:
                process.wait(timeout=self.remaining(deadline))
            except (subprocess.TimeoutExpired, DocumentError) as error:
                if os.name == 'nt':
                    subprocess.run(['taskkill', '/PID', str(process.pid), '/T', '/F'],
                        capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
                else:
                    os.killpg(process.pid, signal.SIGKILL)
                process.wait()
                raise DocumentError('PDF conversion timed out.', 504) from error
            if process.returncode or not output.is_file():
                raise DocumentError('PDF browser failed to produce a document.', 503)
            if output.stat().st_size > self.options.maxOutputBytes:
                raise DocumentError('Generated document exceeds size limit.', 413)
            return output.read_bytes()

    def convert(self, method, format: str) -> bytes:
        if not self.slots.acquire(blocking=False):
            raise DocumentError('Document converters are busy. Retry shortly.', 429)
        formulas = []
        try:
            deadline = monotonic() + self.options.timeoutSeconds
            source, formulas = self.prepare(methodMarkdown(method), deadline)
            if format == 'md':
                result = self.pandoc(source, '-f', 'json', '-t', 'markdown+tex_math_dollars', '--wrap=none', deadline=deadline)
            elif format == 'docx':
                result = self.pandoc(source, '-f', 'json', '-t', 'docx', '-o', '-', deadline=deadline)
            elif format == 'pdf':
                result = self.pdf(source, deadline)
            else:
                raise DocumentError('This document format is not configured.', 503)
            if len(result) > self.options.maxOutputBytes:
                raise DocumentError('Generated document exceeds size limit.', 413)
            return result
        except DocumentError as error:
            for formula, section in formulas:
                if formula and formula in str(error):
                    raise DocumentError(f'{section}: {error}', error.status) from error
            raise
        finally:
            self.slots.release()


@lru_cache(maxsize=4)
def methodDocumentConverter(options: DocumentOptions) -> MethodDocumentConverter:
    return MethodDocumentConverter(options)
