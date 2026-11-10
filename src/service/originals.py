"""Original uploads are private attachments scoped to dataset and current Part links."""
from urllib.parse import quote
from fastapi import APIRouter, HTTPException, Request, Response
from application.query.Part import PartQuery
from storage.originals import OriginalFileStore, OriginalFileError, OriginalFileNotFound

router = APIRouter(prefix='/part', tags=['part'])


def _partSources(config, ID):
    service = PartQuery(config)
    if not service.exists(ID):
        raise OriginalFileNotFound('Original file not found.')
    return service.viewDetail(ID).sequence.sourceFiles


def _linked(store, sources, ID, uploadID):
    source = next((entry for entry in sources if isinstance(entry, dict)
                   and entry.get('uploadID') == uploadID), None)
    if source is None:
        raise OriginalFileNotFound('Original file not found.')
    record = store.linked(uploadID, ID)
    if source.get('sha256') != record['sha256'] or source.get('format') != record['format']:
        raise OriginalFileNotFound('Original file not found.')
    return record


def _error(error):
    if isinstance(error, OriginalFileNotFound):
        return HTTPException(status_code=404, detail='Original file not found.')
    return HTTPException(status_code=503, detail='Original file is unavailable.')


@router.get('/{ID}/originals')
async def originals(request: Request, response: Response, ID: int):
    response.headers['Cache-Control'] = 'private, no-store'
    config = request.state.context.config()
    try:
        sources = _partSources(config, ID)
        store = OriginalFileStore(config.staticResource.staticPath, request.state.context.originalFilesRoot())
        items = []
        seen = set()
        for source in sources:
            if not isinstance(source, dict):
                continue
            uploadID = source.get('uploadID')
            if not isinstance(uploadID, str) or uploadID in seen:
                continue
            seen.add(uploadID)
            try:
                record = _linked(store, sources, ID, uploadID)
            except OriginalFileNotFound:
                continue
            items.append(store.publicRecord(record))
        return {'items': items}
    except OriginalFileError as error:
        raise _error(error) from error


@router.get('/{ID}/originals/{uploadID}/download')
async def download(request: Request, ID: int, uploadID: str):
    config = request.state.context.config()
    try:
        sources = _partSources(config, ID)
        store = OriginalFileStore(config.staticResource.staticPath, request.state.context.originalFilesRoot())
        record = _linked(store, sources, ID, uploadID)
        _, content = store.download(uploadID, ID)
    except OriginalFileError as error:
        raise _error(error) from error
    return Response(content=content, media_type='application/octet-stream', headers={
        'Content-Disposition': "attachment; filename=\"original\"; filename*=UTF-8''" + quote(record['filename'], safe=''),
        'X-Content-Type-Options': 'nosniff',
        'Cache-Control': 'private, no-store',
    })
