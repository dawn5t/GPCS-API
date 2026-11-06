"""Real multipart upload, portable private originals, and lossless annotation HTTP contracts."""
import asyncio
import hashlib
import io
import json
from pathlib import Path
import shutil
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from fastapi import FastAPI, Request, UploadFile, HTTPException
from fastapi.testclient import TestClient
from infrastructure.config.Service import BaseServiceConfig
from infrastructure.database.StaticResource import PartDB
from model.part.Part import BasePart
from model.part.PartRepository import BasePartRepository
from model.part.Functionality import RbsFunctionality
from model.part.Sequence import PartSequence
from service import part, originals, exporting
from service.file import parseUploadedFiles, getFileFormat, removeTempFiles
from storage.originals import OriginalFileStore, OriginalFileError
from annotations_fixture import make_upload_dataset
from test_infrastructure.annotations.fixtures import write_genbank, write_snapgene


class AnnotationOriginalHTTPTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.config = make_upload_dataset(self.root / 'dataset')
        self.originalRoot = self.root / 'private'
        self.allowed = True
        app = FastAPI()
        @app.middleware('http')
        async def context(request: Request, call_next):
            request.state.context = SimpleNamespace(config=lambda: self.config,
                allowCommand=lambda: self.allowed, currentLocale=lambda: 'en',
                originalFilesRoot=lambda: self.originalRoot,
                exportingNamespace=lambda: 'https://example.org/synthetic')
            return await call_next(request)
        app.include_router(part.router)
        app.include_router(originals.router)
        app.include_router(exporting.router)
        self.client = self.enterContext(TestClient(app, raise_server_exceptions=False))

    def upload(self, suffix='.gb', associated=True, content=None, **options):
        filename = self.root / ('synthetic' + suffix.lower())
        if content is None:
            (write_snapgene if suffix.lower() == '.dna' else write_genbank)(filename, **options)
            content = filename.read_bytes()
        data = {'fileType': 'Snapgene' if suffix.lower() == '.dna' else 'Genbank',
                'metadata': [{'ID': 1, 'value': 'parent'}, {'ID': 3, 'value': 'RBS'},
                             {'ID': 7, 'value': associated}]}
        response = self.client.post('/part/register', data={'data': json.dumps(data)},
            files={'files': ('目录 fixture' + suffix, content, 'application/octet-stream')})
        return response, content

    def registered(self, **options):
        response, content = self.upload(**options)
        self.assertEqual(response.status_code, 200, response.text)
        ID = response.json()['partID']
        self.assertGreater(ID, 0, response.text)
        detail = self.client.get(f'/part/detail/{ID}')
        self.assertEqual(detail.status_code, 200, detail.text)
        return ID, detail.json(), content

    def test_existing_original_uses_api_root_with_plain_core_config(self):
        ID, detail, content = self.registered()
        uploadID = detail['sourceFiles'][0]['uploadID']
        self.config = BaseServiceConfig(staticResourcePath=self.config.staticResource.staticPath)
        listing = self.client.get(f'/part/{ID}/originals')
        self.assertEqual(listing.status_code, 200, listing.text)
        self.assertEqual([item['uploadID'] for item in listing.json()['items']], [uploadID])
        response = self.client.get(f'/part/{ID}/originals/{uploadID}/download')
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.content, content)

    def test_gb_gbk_dna_case_insensitive_exact_download_and_headers(self):
        for suffix in ('.gb', '.GBK', '.DNA'):
            with self.subTest(suffix=suffix):
                ID, detail, content = self.registered(suffix=suffix)
                self.assertNotIn('featuresVersion', detail)
                self.assertEqual(detail['featureCoordinateSystem'], 'zero-based-half-open')
                self.assertNotIn('sequenceSha256', detail)
                self.assertTrue(any(feature['label'] == 'SD1' for feature in detail['features']))
                self.assertTrue(any(feature['strand'] == -1 for feature in detail['features']))
                listing = self.client.get(f'/part/{ID}/originals')
                self.assertEqual(listing.status_code, 200, listing.text)
                record = listing.json()['items'][0]
                self.assertEqual(set(record), {'uploadID', 'filename', 'format', 'size', 'sha256', 'uploadedAt'})
                self.assertEqual(record['sha256'], hashlib.sha256(content).hexdigest())
                self.assertEqual(record['size'], len(content))
                self.assertEqual(detail['sourceFiles'][0]['uploadID'], record['uploadID'])
                response = self.client.get(f"/part/{ID}/originals/{record['uploadID']}/download")
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(response.content, content)
                self.assertEqual(response.headers['content-type'], 'application/octet-stream')
                self.assertEqual(response.headers['cache-control'], 'private, no-store')
                self.assertEqual(response.headers['x-content-type-options'], 'nosniff')
                self.assertTrue(response.headers['content-disposition'].startswith('attachment;'))
                self.assertIn("filename*=UTF-8''", response.headers['content-disposition'])

    def test_partial_and_compound_annotations_remain_explicit(self):
        _, detail, _ = self.registered(compound=True, reverse=True, uncertain=True)
        self.assertTrue(any(feature['status'] == 'partial' for feature in detail['features']))
        self.assertTrue(any(len(feature['segments']) > 1 for feature in detail['features']))
        self.assertTrue(any(feature['status'] != 'imported' for feature in detail['features']))

    def test_catalog_excludes_annotations_and_history_after_sequence_edit(self):
        ID, before, _ = self.registered()
        response = self.client.post('/part/update', json={'ID': ID,
            'metadata': [{'ID': 3, 'value': before['sequence'] + 'A'}]})
        self.assertEqual(response.status_code, 200, response.text)

        response = self.client.get('/part/view?pageSize=20')
        self.assertEqual(response.status_code, 200, response.text)
        item = next(item for item in response.json()['items'] if item['ID'] == ID)
        self.assertEqual(set(item), {'ID', 'name', 'functionality', 'sequence', 'strengthSummary'})
        detail = self.client.get(f'/part/detail/{ID}').json()
        self.assertTrue(detail['features'])
        self.assertEqual(detail['sourceFiles'], before['sourceFiles'])
        self.assertNotIn('annotationHistory', detail)

    def test_unannotated_detail_preserves_empty_annotation_contract(self):
        repository = BasePartRepository(PartDB(self.config.staticResource))
        repository.deposit(BasePart(90, RbsFunctionality(), sequence=PartSequence('ATCG')))

        response = self.client.get('/part/detail/90')

        self.assertEqual(response.status_code, 200, response.text)
        detail = response.json()
        self.assertNotIn('featuresVersion', detail)
        self.assertEqual(detail['featureCoordinateSystem'], 'zero-based-half-open')
        self.assertNotIn('sequenceSha256', detail)
        self.assertEqual(detail['features'], [])
        self.assertEqual(detail['sourceFiles'], [])
        self.assertEqual(detail['regions'], [])
        self.assertNotIn('annotationHistory', detail)

    def test_core_annotation_edits_preserve_http_arrays_export_and_original(self):
        from rdflib import Graph
        from rdflib.namespace import DCTERMS
        from external.SBOL import SBOL

        for suffix in ('.gbk', '.dna'):
            with self.subTest(suffix=suffix):
                ID, before, original = self.registered(suffix=suffix, compound=True, reverse=True)
                repository = BasePartRepository(PartDB(self.config.staticResource))
                stored = repository.retrieveByID(ID)
                target = next(f for f in stored.sequence.features if len(f['segments']) == 2)
                stored.sequence.editAnnotation(stored.sequence.features.index(target), expectedFeature=target.copy(), label='edited fixture')
                stored.sequence.removeAnnotation(0, expectedFeature=before['features'][0])
                repository.deposit(stored)

                response = self.client.get(f'/part/detail/{ID}')
                self.assertEqual(response.status_code, 200, response.text)
                detail = response.json()
                self.assertIsInstance(detail['regions'], list)
                self.assertIsInstance(detail['features'], list)
                self.assertNotIn('annotationHistory', detail)
                self.assertEqual(detail['sourceFiles'], before['sourceFiles'])
                self.assertEqual([r for r in detail['regions'] if r['annotation'] == 'edited fixture'],
                                 [dict(start=55, stop=58, annotation='edited fixture'),
                                  dict(start=20, stop=25, annotation='edited fixture')])
                retained = next(f for f in detail['features'] if f['label'] == 'edited fixture')
                self.assertEqual(retained['source'], target['source'])
                self.assertEqual(retained['strand'], target['strand'])
                uploadID = detail['sourceFiles'][0]['uploadID']
                download = self.client.get(f'/part/{ID}/originals/{uploadID}/download')
                self.assertEqual(download.status_code, 200)
                self.assertEqual(download.content, original)
                response = self.client.post('/export/part', json={'IDs': [ID], 'format': 'turtle'})
                self.assertEqual(response.status_code, 200, response.text)
                graph = Graph().parse(data=response.json()['content'], format='turtle')
                labels = [str(text) for text in graph.objects(None, DCTERMS.description)]
                self.assertEqual(labels.count('edited fixture'), 2)
                self.assertNotIn(before['features'][0]['label'], labels)
                self.assertEqual(len(list(graph.triples((None, SBOL['hasLocation'], None)))),
                                 len(detail['regions']))

    def test_associated_false_still_preserves_exact_original(self):
        ID, detail, content = self.registered(associated=False)
        self.assertEqual(detail['features'], [])
        record = self.client.get(f'/part/{ID}/originals').json()['items'][0]
        self.assertEqual(self.client.get(f"/part/{ID}/originals/{record['uploadID']}/download").content, content)

    def test_metadata_edit_preserves_and_sequence_edit_stales_features(self):
        ID, before, content = self.registered()
        response = self.client.post('/part/update', json={'ID': ID,
            'metadata': [{'ID': 1, 'value': 'new name'}, {'ID': 7, 'value': 'new note'}]})
        self.assertEqual(response.status_code, 200, response.text)
        after = self.client.get(f'/part/detail/{ID}').json()
        self.assertEqual(after['name'], 'new name')
        self.assertEqual(after['note'], 'new note')
        self.assertEqual(after['functionality'], before['functionality'])
        self.assertEqual(after['features'], before['features'])
        self.assertEqual(after['sourceFiles'], before['sourceFiles'])
        response = self.client.post('/part/update', json={'ID': ID,
            'metadata': [{'ID': 3, 'value': before['sequence'] + 'A'}]})
        self.assertEqual(response.status_code, 200, response.text)
        after = self.client.get(f'/part/detail/{ID}').json()
        self.assertTrue(all(feature['status'] == 'stale' for feature in after['features']))
        self.assertNotEqual(after['sequence'], before['sequence'])
        self.assertEqual(after['sourceFiles'], before['sourceFiles'])
        record = self.client.get(f'/part/{ID}/originals').json()['items'][0]
        self.assertEqual(self.client.get(f"/part/{ID}/originals/{record['uploadID']}/download").content, content)

    def test_duplicate_uploads_have_distinct_records_and_shared_blob(self):
        first, _, content = self.registered()
        second, _, _ = self.registered(content=content)
        a = self.client.get(f'/part/{first}/originals').json()['items'][0]
        b = self.client.get(f'/part/{second}/originals').json()['items'][0]
        self.assertNotEqual(a['uploadID'], b['uploadID'])
        self.assertEqual(a['sha256'], b['sha256'])
        self.assertEqual(len(list(OriginalFileStore(self.config.staticResource.staticPath, self.originalRoot).objects.iterdir())), 1)
        self.assertEqual(self.client.get(f"/part/{first}/originals/{b['uploadID']}/download").status_code, 404)

    def test_corrupt_blob_is_never_downloaded(self):
        ID, detail, _ = self.registered()
        source = detail['sourceFiles'][0]
        (OriginalFileStore(self.config.staticResource.staticPath, self.originalRoot).objects / source['sha256']).write_bytes(b'corrupt')
        self.assertEqual(self.client.get(f"/part/{ID}/originals/{source['uploadID']}/download").status_code, 503)

    def test_unlinked_wrong_part_id_reuse_and_copied_dataset_denied(self):
        ID, detail, content = self.registered()
        uploadID = detail['sourceFiles'][0]['uploadID']
        repository = BasePartRepository(PartDB(self.config.staticResource))
        repository.deposit(BasePart(90, RbsFunctionality(), name='other', sequence=PartSequence('ACGT')))
        self.assertEqual(self.client.get(f'/part/90/originals/{uploadID}/download').status_code, 404)
        repository.discard(ID)
        repository.deposit(BasePart(ID, RbsFunctionality(), name='reused', sequence=PartSequence('ACGT')))
        self.assertEqual(self.client.get(f'/part/{ID}/originals').json(), {'items': []})
        self.assertEqual(self.client.get(f'/part/{ID}/originals/{uploadID}/download').status_code, 404)
        # Even exact sourceFiles JSON and copied private records belong to a different dataset.
        second = self.root / 'copied'
        shutil.copytree(self.config.staticResource.staticPath, second)
        oldStore = OriginalFileStore(self.config.staticResource.staticPath, self.originalRoot)
        self.config = BaseServiceConfig(staticResourcePath=str(second))
        secondRepository = BasePartRepository(PartDB(self.config.staticResource))
        item = secondRepository.retrieveByID(ID)
        item.sequence.sourceFiles = detail['sourceFiles']
        secondRepository.deposit(item)
        newStore = OriginalFileStore(self.config.staticResource.staticPath, self.originalRoot)
        shutil.copytree(oldStore.directory, newStore.directory)
        self.assertEqual(self.client.get(f'/part/{ID}/originals/{uploadID}/download').status_code, 503)

    def test_mismatched_source_hash_denies_and_path_traversal_cannot_select_blob(self):
        ID, detail, _ = self.registered()
        uploadID = detail['sourceFiles'][0]['uploadID']
        repository = BasePartRepository(PartDB(self.config.staticResource))
        item = repository.retrieveByID(ID)
        item.sequence.sourceFiles[0]['sha256'] = '0' * 64
        repository.deposit(item)
        self.assertEqual(self.client.get(f'/part/{ID}/originals/{uploadID}/download').status_code, 404)
        store = OriginalFileStore(self.config.staticResource.staticPath, self.originalRoot)
        for value in ('../secret', '../../objects/anything', 'a' * 64, 'bad', ''):
            with self.assertRaises(OriginalFileError):
                store.get(value)

    def test_denied_upload_and_invalid_suffix_number_empty_have_no_archive(self):
        self.allowed = False
        response, _ = self.upload()
        self.assertEqual(response.status_code, 401)
        self.allowed = True
        for suffix, content in (('.txt', b'data'), ('.gb', b'')):
            response, _ = self.upload(suffix=suffix, content=content)
            self.assertEqual(response.status_code, 400, response.text)
        data = {'fileType': 'Genbank', 'metadata': [{'ID': 1, 'value': 'parent'}, {'ID': 3, 'value': 'RBS'}]}
        response = self.client.post('/part/register', data={'data': json.dumps(data)})
        self.assertEqual(response.status_code, 400)
        self.assertFalse(OriginalFileStore(self.config.staticResource.staticPath, self.originalRoot).directory.exists())

    def test_parse_failure_retains_failed_record_without_part(self):
        response, _ = self.upload(content=b'not genbank')
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()['partID'], 0)
        store = OriginalFileStore(self.config.staticResource.staticPath, self.originalRoot)
        records = [json.loads(path.read_text()) for path in store.records.glob('*.json')]
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]['status'], 'failed')
        self.assertEqual(BasePartRepository(PartDB(self.config.staticResource)).count(), 0)
        self.assertEqual(self.client.get(f"/part/1/originals/{records[0]['uploadID']}/download").status_code, 404)

    def test_archive_failure_prevents_parse_and_source_persistence(self):
        with patch.object(OriginalFileStore, 'archive', side_effect=OriginalFileError('archive failed')), \
             patch.object(part.PartFileRegistration, 'registerFileCombination', side_effect=AssertionError('must not parse')):
            response, _ = self.upload()
        self.assertEqual(response.status_code, 503, response.text)
        self.assertEqual(BasePartRepository(PartDB(self.config.staticResource)).count(), 0)

    def test_link_failure_compensates_and_retains_failed_record(self):
        with patch.object(OriginalFileStore, 'link', side_effect=OriginalFileError('link failed')):
            response, _ = self.upload()
        self.assertEqual(response.status_code, 503, response.text)
        self.assertEqual(BasePartRepository(PartDB(self.config.staticResource)).count(), 0)
        store = OriginalFileStore(self.config.staticResource.staticPath, self.originalRoot)
        records = [json.loads(path.read_text()) for path in store.records.glob('*.json')]
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]['status'], 'failed')
        self.assertEqual(self.client.get(f"/part/1/originals/{records[0]['uploadID']}/download").status_code, 404)

    def test_failed_second_upload_preserves_existing_part_and_original(self):
        ID, before, original = self.registered()
        source = before['sourceFiles'][0]
        repository = BasePartRepository(PartDB(self.config.staticResource))
        saved = repository.retrieveByID(ID).sequence.toDict()
        with patch.object(OriginalFileStore, 'link', side_effect=OriginalFileError('link failed')):
            response, _ = self.upload()
        self.assertEqual(response.status_code, 503, response.text)
        self.assertEqual(repository.count(), 1)
        self.assertEqual(repository.retrieveByID(ID).sequence.toDict(), saved)
        download = self.client.get(f"/part/{ID}/originals/{source['uploadID']}/download")
        self.assertEqual(download.status_code, 200)
        self.assertEqual(download.content, original)
        store = OriginalFileStore(self.config.staticResource.staticPath, self.originalRoot)
        records = [store.get(path.stem) for path in store.records.glob('*.json')]
        self.assertEqual(sorted(record['status'] for record in records), ['failed', 'linked'])
        self.assertEqual(store.get(source['uploadID'])['partID'], ID)

    def test_partially_linked_record_failure_is_failed_and_part_rolled_back(self):
        original = OriginalFileStore.link
        def linkThenFail(store, uploadID, partID):
            original(store, uploadID, partID)
            raise OriginalFileError('failure after durable link')
        with patch.object(OriginalFileStore, 'link', new=linkThenFail):
            response, _ = self.upload()
        self.assertEqual(response.status_code, 503, response.text)
        self.assertEqual(BasePartRepository(PartDB(self.config.staticResource)).count(), 0)
        store = OriginalFileStore(self.config.staticResource.staticPath, self.originalRoot)
        records = [json.loads(path.read_text()) for path in store.records.glob('*.json')]
        self.assertEqual(records[0]['status'], 'failed')

    def test_source_save_failure_retains_trace_and_cleans_temporary_files(self):
        directory = self.root / 'failure-temp'
        directory.mkdir()
        factory = tempfile.NamedTemporaryFile
        def temporary(*args, **kwargs):
            kwargs.setdefault('dir', directory)
            return factory(*args, **kwargs)
        with patch('service.file.tempfile.NamedTemporaryFile', side_effect=temporary):
            with patch.object(BasePartRepository, 'deposit', side_effect=OSError('source persistence failed')):
                response, _ = self.upload()
        self.assertEqual(response.status_code, 500, response.text)
        self.assertEqual(list(directory.iterdir()), [])
        store = OriginalFileStore(self.config.staticResource.staticPath, self.originalRoot)
        records = [json.loads(path.read_text()) for path in store.records.glob('*.json')]
        self.assertEqual(records[0]['status'], 'failed')

    def test_pending_and_failed_records_cannot_be_downloaded_even_with_source_reference(self):
        filename = self.root / 'original.gb'
        write_genbank(filename)
        store = OriginalFileStore(self.config.staticResource.staticPath, self.originalRoot)
        record = store.archive(filename, 'original.gb', 'genbank')
        repository = BasePartRepository(PartDB(self.config.staticResource))
        sequence = PartSequence('ACGT', sourceFiles=[dict(uploadID=record['uploadID'],
            sha256=record['sha256'], format=record['format'])])
        repository.deposit(BasePart(1, RbsFunctionality(), name='synthetic', sequence=sequence))
        path = f"/part/1/originals/{record['uploadID']}/download"
        self.assertEqual(self.client.get(path).status_code, 404)
        store.fail(record['uploadID'], 'TEST_FAILED')
        self.assertEqual(self.client.get(path).status_code, 404)
        self.assertEqual(self.client.get('/part/1/originals').json(), {'items': []})

    def test_temp_files_cleaned_after_success_parse_and_archive_failure(self):
        directory = self.root / 'upload-temp'
        directory.mkdir()
        factory = tempfile.NamedTemporaryFile
        def temporary(*args, **kwargs):
            # Archive tempfiles have their own explicit directory.
            kwargs.setdefault('dir', directory)
            return factory(*args, **kwargs)
        with patch('service.file.tempfile.NamedTemporaryFile', side_effect=temporary):
            self.registered()
            self.assertEqual(list(directory.iterdir()), [])
            self.upload(content=b'invalid')
            self.assertEqual(list(directory.iterdir()), [])
            with patch.object(OriginalFileStore, 'archive', side_effect=OriginalFileError('failed')):
                self.upload()
            self.assertEqual(list(directory.iterdir()), [])

    def test_storage_root_must_be_private_outside_dataset(self):
        for root in (Path(self.config.staticResource.staticPath), Path(self.config.staticResource.staticPath) / 'public'):
            with self.assertRaises(OriginalFileError):
                OriginalFileStore(self.config.staticResource.staticPath, root)
        store = OriginalFileStore(self.config.staticResource.staticPath)
        self.assertEqual(store.directory.parent, self.root / '.gpcs-originals')

    def test_file_specs_gb_gbk_are_alternatives_in_one_slot(self):
        response = self.client.get('/part/specs/file')
        self.assertEqual(response.status_code, 200, response.text)
        spec = next(item for item in response.json()['fileFormats'] if item['name'] == 'Genbank')
        self.assertEqual(spec['defaultSuffixes'], ['.gb'])
        self.assertEqual(spec['acceptedSuffixes'], [['.gb', '.gbk']])


    def test_unsupported_annotation_document_reports_readable_error(self):
        ID, _, _ = self.registered()
        path = Path(self.config.staticResource.staticPath) / 'part' / str(ID) / 'sequence.json'
        data = json.loads(path.read_text(encoding='utf-8'))
        data['featuresVersion'] = 2
        content = json.dumps(data)
        path.write_text(content, encoding='utf-8')
        for url in (f'/part/detail/{ID}', '/part/view', '/part/view?propertyFilter=strength>0'):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 422, response.text)
            self.assertIn('Unsupported stored annotation version', response.json()['detail'])
        self.assertEqual(path.read_text(encoding='utf-8'), content)

    def test_legacy_binding_mismatch_is_reported_as_stale(self):
        ID, _, _ = self.registered()
        path = Path(self.config.staticResource.staticPath) / 'part' / str(ID) / 'sequence.json'
        data = json.loads(path.read_text(encoding='utf-8'))
        data['featuresVersion'] = 1
        data['features'][0].update(id='old-uuid', sequenceSha256='old-sequence')
        path.write_text(json.dumps(data), encoding='utf-8')
        response = self.client.get(f'/part/detail/{ID}')
        self.assertEqual(response.status_code, 200, response.text)
        feature = response.json()['features'][0]
        self.assertEqual(feature['status'], 'stale')
        self.assertNotIn('id', feature)
        self.assertNotIn('sequenceSha256', feature)


class GenericMultipartTests(unittest.TestCase):
    def service(self, suffixes, multiple=False):
        template = SimpleNamespace(multipleFiles=multiple, files=[SimpleNamespace(suffix=suffix) for suffix in suffixes])
        return SimpleNamespace(fileTemplates=lambda fileType: [template])

    def parse(self, suffixes, names, multiple=False):
        service = self.service(suffixes, multiple)
        uploads = [UploadFile(file=io.BytesIO(b'content'), filename=name) for name in names]
        return asyncio.run(parseUploadedFiles(service, 'OtherFormat', uploads))

    def test_generic_multiple_slots_repeat_only_last_slot(self):
        filenames = self.parse(['.csv', '.txt'], ['a.CSV', 'b.txt', 'c.TXT'], multiple=True)
        try:
            self.assertEqual([Path(name).suffix for name in filenames], ['.csv', '.txt', '.txt'])
            self.assertTrue(all(Path(name).read_bytes() == b'content' for name in filenames))
        finally:
            removeTempFiles(filenames)
        for names in (['a.csv'], ['a.txt', 'b.csv'], ['a.csv', 'b.txt', 'c.csv']):
            with self.assertRaises(HTTPException):
                self.parse(['.csv', '.txt'], names, multiple=True)

    def test_stream_failure_cleans_all_named_temporary_files(self):
        with tempfile.TemporaryDirectory() as directory:
            factory = tempfile.NamedTemporaryFile
            def temporary(*args, **kwargs):
                return factory(*args, dir=directory, **kwargs)
            first = UploadFile(file=io.BytesIO(b'first'), filename='first.txt')
            second = UploadFile(file=io.BytesIO(b'second'), filename='second.txt')
            async def broken(*args):
                raise OSError('stream failed')
            second.read = broken
            with patch('service.file.tempfile.NamedTemporaryFile', side_effect=temporary):
                with self.assertRaises(OSError):
                    asyncio.run(parseUploadedFiles(self.service(['.txt'], True), 'OtherFormat', [first, second]))
            self.assertEqual(list(Path(directory).iterdir()), [])


if __name__ == '__main__':
    unittest.main()
