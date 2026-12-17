import hashlib
from inspect import iscoroutinefunction
import os
from pathlib import Path

from fastapi import Request
from infrastructure.config.Service import BaseServiceConfig


def existingDatasetReadConfig(request: Request, authorize) -> BaseServiceConfig:
    context = request.state.context
    if request.headers.get("Authorization"):
        if (not context.contextID or not callable(authorize) or iscoroutinefunction(authorize)
                or iscoroutinefunction(getattr(authorize, "__call__", None))
                or authorize(request, context.contextID) is not True):
            raise PermissionError("Dataset read access denied.")
    return context.existingReadConfig()


def datasetIdentity(config: BaseServiceConfig) -> str:
    """Identify an already authorized, canonical dataset without returning its path."""
    path = os.path.normcase(str(Path(config.staticResource.staticPath).resolve()))
    return hashlib.sha256(path.encode("utf-8")).hexdigest()
