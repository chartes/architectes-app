import re
from typing import Any, Dict, List, Union
from fastapi.responses import JSONResponse


def clean_html_field(value: str) -> str:
    if not value:
        return ""
    # drop line breaks and tabs
    value = re.sub(r'[\r\n\t]+', ' ', value)
    # collapse runs of spaces
    value = re.sub(r'\s{2,}', ' ', value)
    # trim both ends
    return value.strip()


class APIResponseFactory:
    """Small factory for standard JSON responses."""

    @classmethod
    def make_response(
        cls,
        status: int,
        data: Union[Dict[str, Any], List[Any], None] = None,
        errors: Union[Dict[str, Any], List[Any], None] = None,
        meta: Union[Dict[str, Any], None] = None,
        links: Union[Dict[str, Any], None] = None,
    ) -> JSONResponse:
        """Builds the JSON response, cleaning text content along the way."""
        r: Dict[str, Any] = {}

        if errors:
            r["errors"] = errors
        elif data is not None:
            r["data"] = cls._clean_data(data)

        if links:
            r["links"] = links
        if meta:
            r["meta"] = meta

        return JSONResponse(content=r, status_code=status, media_type="application/json")

    # ========================
    # Helpers
    # ========================
    @classmethod
    def _clean_data(cls, data):
        """Applique clean_html_field sur toutes les valeurs de type str dans data."""
        def clean_item(item):
            if isinstance(item, dict):
                return {k: clean_html_field(v) if isinstance(v, str) else v for k, v in item.items()}
            return item

        if isinstance(data, list):
            return [clean_item(d) for d in data]
        else:
            return clean_item(data)

    @classmethod
    def is_iterable(cls, res):
        return isinstance(res, (list, tuple, set))

    @classmethod
    def has_errors(cls, response):
        return "errors" in response

    @classmethod
    def has_data(cls, response):
        return "data" in response

    @classmethod
    def is_data_single(cls, response):
        if cls.has_data(response):
            return cls.is_iterable(response["data"])
        raise ValueError("There is no data in this response")

    @classmethod
    def is_errors_single(cls, response):
        if cls.has_errors(response):
            return cls.is_iterable(response["errors"])
        raise ValueError("There is no errors in this response")

    # ========================
    # Optional methods for dynamic updates
    # ========================
    @classmethod
    def add_error(cls, response, errors):
        if cls.has_data(response):
            raise ValueError("There is data in this response")
        d = response.get("errors", [])
        if not cls.is_iterable(d):
            d = [d]
        if cls.is_iterable(errors):
            d.extend(errors)
        else:
            d.append(errors)
        response["errors"] = d
        return response

    @classmethod
    def add_data(cls, response, data):
        if cls.has_errors(response):
            raise ValueError("There is errors in this response")
        d = response.get("data", [])
        if not cls.is_iterable(d):
            d = [d]
        if cls.is_iterable(data):
            d.extend(cls._clean_data(data))
        else:
            d.append(cls._clean_data(data))
        response["data"] = d
        return response


# ========================
# Convenient wrappers
# ========================
def make_200(data=None, meta=None, links=None):
    return APIResponseFactory.make_response(200, data=data, meta=meta, links=links)

def make_204(data=None):
    return APIResponseFactory.make_response(204, data=data)

def make_400(errors=None):
    return APIResponseFactory.make_response(400, errors=errors or {"message": "Bad request"})

def make_404(errors=None):
    return APIResponseFactory.make_response(404, errors=errors or {"message": "Not found"})

def make_409(errors=None):
    return APIResponseFactory.make_response(409, errors=errors or {"message": "Conflict"})
