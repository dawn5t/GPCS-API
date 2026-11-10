"""Private, dataset-scoped original bytes and independent upload records."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
import uuid


class OriginalFileError(RuntimeError):
    pass


class OriginalFileNotFound(OriginalFileError):
    pass


class OriginalFileStore:
    def __init__(self, staticResourcePath: str | os.PathLike, originalRoot: str | os.PathLike | None = None):
        source = Path(staticResourcePath).resolve()
        root = Path(originalRoot).resolve() if originalRoot else source.parent / '.gpcs-originals'
        if root == source or root.is_relative_to(source):
            raise OriginalFileError('Original storage must be outside the static dataset directory.')
        self.dataset = hashlib.sha256(os.path.normcase(str(source)).encode('utf-8')).hexdigest()
        self.directory = root / self.dataset
        self.objects = self.directory / 'objects'
        self.records = self.directory / 'uploads'

    def _recordPath(self, uploadID):
        if not isinstance(uploadID, str) or not re.fullmatch(r'[0-9a-f]{32}', uploadID):
            raise OriginalFileNotFound('Original file not found.')
        return self.records / (uploadID + '.json')

    def _writeRecord(self, record):
        self.records.mkdir(parents=True, exist_ok=True)
        filename = self._recordPath(record['uploadID'])
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8',
                                             dir=self.records, delete=False) as stream:
                temporary = Path(stream.name)
                json.dump(record, stream, ensure_ascii=False, allow_nan=False)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, filename)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)

    def get(self, uploadID):
        try:
            record = json.loads(self._recordPath(uploadID).read_text(encoding='utf-8'))
        except FileNotFoundError as error:
            raise OriginalFileNotFound('Original file not found.') from error
        except (OSError, ValueError) as error:
            raise OriginalFileError('Original record cannot be read.') from error
        if (not isinstance(record, dict) or record.get('uploadID') != uploadID
                or record.get('dataset') != self.dataset
                or record.get('schema') != 1
                or not re.fullmatch(r'[0-9a-f]{64}', str(record.get('sha256', '')))
                or type(record.get('size')) is not int or record['size'] < 0
                or record.get('status') not in ('pending', 'linked', 'failed')
                or not all(isinstance(record.get(key), str) for key in ('filename', 'format', 'uploadedAt'))):
            raise OriginalFileError('Original record is invalid.')
        return record

    def _readBytes(self, record):
        try:
            content = (self.objects / record['sha256']).read_bytes()
        except OSError as error:
            raise OriginalFileError('Original bytes cannot be read.') from error
        if len(content) != record['size'] or hashlib.sha256(content).hexdigest() != record['sha256']:
            raise OriginalFileError('Original file integrity check failed.')
        return content

    def archive(self, filename, originalName, fileFormat):
        """Persist exact bytes before parsing; a failed registration retains its record."""
        temporary = None
        try:
            self.objects.mkdir(parents=True, exist_ok=True)
            digest = hashlib.sha256()
            size = 0
            with open(filename, 'rb') as source, tempfile.NamedTemporaryFile(
                    dir=self.objects, delete=False) as target:
                temporary = Path(target.name)
                while chunk := source.read(1024 * 1024):
                    target.write(chunk)
                    digest.update(chunk)
                    size += len(chunk)
                target.flush()
                os.fsync(target.fileno())
            sha256 = digest.hexdigest()
            blob = self.objects / sha256
            if blob.exists():
                self._readBytes({'sha256': sha256, 'size': size})
            else:
                os.replace(temporary, blob)
            name = str(originalName or 'upload').replace('\\', '/').rsplit('/', 1)[-1]
            name = ''.join(character for character in name if ord(character) >= 32 and ord(character) != 127)
            record = {'schema': 1, 'uploadID': uuid.uuid4().hex, 'dataset': self.dataset,
                      'filename': name or 'upload', 'format': fileFormat, 'size': size,
                      'sha256': sha256, 'uploadedAt': datetime.now(timezone.utc).isoformat(),
                      'status': 'pending', 'partID': None}
            self._writeRecord(record)
            # Confirm both record and bytes are readable before any source registration.
            self._readBytes(self.get(record['uploadID']))
            return record
        except OriginalFileError:
            raise
        except (OSError, ValueError) as error:
            raise OriginalFileError('Original file could not be archived.') from error
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)

    def link(self, uploadID, partID):
        record = self.get(uploadID)
        if record['status'] != 'pending' or type(partID) is not int or partID <= 0:
            raise OriginalFileError('Original upload cannot be linked.')
        self._readBytes(record)
        record.update(status='linked', partID=partID)
        self._writeRecord(record)
        return self.get(uploadID)

    def fail(self, uploadID, reason):
        record = self.get(uploadID)
        record.update(status='failed', failureCode=reason)
        self._writeRecord(record)

    def linked(self, uploadID, partID):
        record = self.get(uploadID)
        if record.get('status') != 'linked' or record.get('partID') != partID:
            raise OriginalFileNotFound('Original file not found.')
        return record

    def download(self, uploadID, partID):
        record = self.linked(uploadID, partID)
        return record, self._readBytes(record)

    @staticmethod
    def publicRecord(record):
        return {key: record[key] for key in (
            'uploadID', 'filename', 'format', 'size', 'sha256', 'uploadedAt')}
