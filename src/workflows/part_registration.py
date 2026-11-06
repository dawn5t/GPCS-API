"""Register prepared part files while preserving original bytes and provenance."""
import logging
from application.maintenance.RelationshipBatch import relationshipBatch
from application.registration.Part import PartFileRegistration
from application.registration.Result import SingleRegistrationResult
from storage.originals import OriginalFileStore


def registerPartFiles(service: PartFileRegistration, fileType: str,
                      filenames: list[str], metadata: dict, originalName: str | None = None,
                      *, originalRoot=None
                      ) -> SingleRegistrationResult:
    """Borrow validated paths; the caller retains ownership of their cleanup.

    Sequence uploads have one file. Archive before parsing, then hold a single
    synchronous write batch through registration, linking and compensation.
    Other formats keep ordinary registration behavior. Exceptions propagate to
    the transport adapter; this workflow neither maps HTTP status nor awaits.
    """
    if fileType in ('Genbank', 'Snapgene'):
        store = OriginalFileStore(service.config.staticResource.staticPath, originalRoot)
        record = store.archive(filenames[0], originalName,
                               'genbank' if fileType == 'Genbank' else 'snapgene')
        try:
            with relationshipBatch(service.config, eager=True):
                existing = set(service.repository.database.idList())
                result = service.registerFileCombination(
                    fileType, filenames, metadata,
                    sourceUploadID=record['uploadID'])
                if not result.successful:
                    store.fail(record['uploadID'], 'REGISTRATION_FAILED')
                else:
                    try:
                        store.link(record['uploadID'], result.ID)
                    except Exception:
                        # Registration creates a new Part; never remove a preexisting one.
                        if result.ID not in existing:
                            service.repository.discard(result.ID)
                        raise
        except Exception:
            try:
                store.fail(record['uploadID'], 'REGISTRATION_OR_LINK_FAILED')
            except Exception:
                logging.getLogger('service.part').exception('Could not record failed original upload')
            raise
    else:
        with relationshipBatch(service.config, eager=True):
            result = service.registerFileCombination(fileType, filenames, metadata)
    return result
