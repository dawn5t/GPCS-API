"""Disposable file templates for real annotation upload tests and browser previews."""
from pathlib import Path
from infrastructure.config.Service import BaseServiceConfig
from infrastructure.database.StaticResource import TemplateDB
from infrastructure.localization.Lookup import LookupTranslation
from model.template.FileTemplate import FileTemplate, TemplateFile
from model.template.TemplateRepository import FileTemplateRepository


def make_upload_dataset(path, originals=None):
    """Create only synthetic templates; caller owns and removes the directory."""
    Path(path).mkdir(parents=True, exist_ok=True)
    config = BaseServiceConfig(staticResourcePath=str(path), temporaryResourcePath=str(path),
                               originalResourcePath=str(originals) if originals else None)
    repository = FileTemplateRepository(TemplateDB(config.staticResource))
    for ID, fileType, suffix in [(1, 'Genbank', '.gb'), (2, 'Snapgene', '.dna')]:
        template = TemplateFile('synthetic', suffix, staticPath=str(Path(path) / 'nonexistent-template'),
                                translation=LookupTranslation({}))
        repository.deposit(FileTemplate(ID, fileType, 'part', [template], subtype=fileType))
    return config
