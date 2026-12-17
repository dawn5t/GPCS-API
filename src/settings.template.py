"""
Settings for GPCS.
"""

import sys
from pathlib import Path


# Build paths inside the project like this: BASE_DIR / 'subdir'.
APP_DIR = Path(__file__).resolve().parent
BASE_DIR = APP_DIR.parent
BACKEND_DIR = BASE_DIR / 'backend'
sys.path.append(str(BACKEND_DIR))

# SECURITY WARNING: don't run with debug turned on in production!
DEBUG = True

LOCALE_DIR = BASE_DIR / 'locale'

# Local (static) resources (datasets, species, etc.)
LOCAL_RESOURCE_ROOT = BASE_DIR / 'local'

# Private original uploads; None uses a .gpcs-originals sibling of each dataset.
# Keep this outside static datasets and include it in private backups.
ORIGINAL_FILES_ROOT = None

# Method Markdown downloads need no external converter.
METHOD_DOCUMENTS = {'maxInputBytes': 2_000_000, 'maxOutputBytes': 20_000_000}

# Enable anonymous sample statistics only for a dataset with public read access.
PART_SAMPLE_STATISTICS_PUBLIC_DEFAULT = False
# A private deployment may provide a synchronous callback granting whole-dataset reads.
PART_SAMPLE_STATISTICS_READ_AUTHORIZER = None
# Deprecated: sample statistics now rely on self-describing data contracts and built-in profiles.
# None or dict values are ignored for backward compatibility; non-dict values fail closed with 503.
PART_SAMPLE_STATISTICS_RULES = {}

EXTERNAL_DATABASE_BASEURL = {
    'igem': 'https://api.registry.igem.org/v1'
}

EXTERNAL_DATABASE_REFERENCEURL = {
    'igem': 'https://registry.igem.org'
}

# Namespace URI prefix used for SBOL exports (replace with site origin, trailing slash required).
REFERENCE_EXPORTING_NAMESPACE = 'http://127.0.0.1/'

REFERENCE_DATABASE_BASEURL = {
    'self': 'http://127.0.0.1/',
    'database': 'http://localhost/',
    'NCBI': 'https://www.ncbi.nlm.nih.gov',
    'NCBI-Datasets': 'https://www.ncbi.nlm.nih.gov/datasets'
}

FILE_EXTERNAL_ENCODINGS = ['UTF-8', 'GB18030']

CONTEXT_DEFAULT_ALLOW_COMMAND = True
CONTEXT_AUTHENTICATION_URL = ''
