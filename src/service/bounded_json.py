import json

from pydantic import BaseModel


_JSON = json.JSONEncoder(ensure_ascii=False, allow_nan=False, separators=(",", ":"))


class ResponseBodyTooLarge(Exception):
    pass


def encodeBoundedJSON(model: BaseModel, maximum: int) -> bytes:
    body = bytearray()
    for value in _JSON.iterencode(model.model_dump(mode="json")):
        encoded = value.encode("utf-8")
        if len(body) + len(encoded) > maximum:
            raise ResponseBodyTooLarge
        body.extend(encoded)
    return bytes(body)
