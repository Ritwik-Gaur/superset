# Licensed to the Apache Software Foundation (ASF) under one
# or more contributor license agreements.  See the NOTICE file
# distributed with this work for additional information
# regarding copyright ownership.  The ASF licenses this file
# to you under the Apache License, Version 2.0 (the
# "License"); you may not use this file except in compliance
# with the License.  You may obtain a copy of the License at
#
#   http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing,
# software distributed under the License is distributed on an
# "AS IS" BASIS, WITHOUT WARRANTIES OR CONDITIONS OF ANY
# KIND, either express or implied.  See the License for the
# specific language governing permissions and limitations
# under the License.
import mimetypes
from io import BytesIO
from typing import Any

from flask import send_file
from flask.wrappers import Response
from flask_appbuilder.api import BaseApi, expose, protect, rison, safe
from flask_appbuilder.api.schemas import get_list_schema

from superset.extensions.utils import (
    build_extension_data,
    get_extensions,
)

# Columns of the extension payload that ``get_list`` can filter on via the FAB
# ``q`` parameter.
EXTENSION_FILTER_COLUMNS = ("publisher", "name")
# Filter operators supported by ``get_list``: ``eq`` for exact matches and
# ``ct`` for case-insensitive "contains" matches, mirroring the operator names
# Flask-AppBuilder uses for its equality and string-contains filters.
EXTENSION_FILTER_OPERATORS = ("eq", "ct")


class ExtensionFilterError(ValueError):
    """Raised when a ``q`` filter references an unsupported column or operator."""


def _matches_filter(
    extension_data: dict[str, Any], col: str, opr: str, value: Any
) -> bool:
    field = str(extension_data.get(col, ""))
    target = str(value)
    if opr == "eq":
        return field == target
    # "ct" (contains), case-insensitive substring match.
    return target.lower() in field.lower()


def filter_extensions(
    extensions_data: list[dict[str, Any]], filters: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Apply FAB-style ``q`` filters to a list of serialized extensions.

    Each filter is a ``{"col", "opr", "value"}`` mapping following the
    Flask-AppBuilder convention. Only the ``publisher`` and ``name`` columns and
    the ``eq``/``ct`` operators are supported; anything else raises
    :class:`ExtensionFilterError` so the caller can return a 400 response.
    Multiple filters are combined with logical AND.
    """
    result = extensions_data
    for filter_ in filters:
        col = filter_.get("col")
        opr = filter_.get("opr")
        value = filter_.get("value")
        if col not in EXTENSION_FILTER_COLUMNS:
            raise ExtensionFilterError(
                f"Invalid filter column '{col}'. Allowed columns: "
                f"{', '.join(EXTENSION_FILTER_COLUMNS)}."
            )
        if opr not in EXTENSION_FILTER_OPERATORS:
            raise ExtensionFilterError(
                f"Invalid filter operator '{opr}'. Allowed operators: "
                f"{', '.join(EXTENSION_FILTER_OPERATORS)}."
            )
        result = [data for data in result if _matches_filter(data, col, opr, value)]
    return result


class ExtensionsRestApi(BaseApi):
    allow_browser_login = True
    resource_name = "extensions"

    def response(self, status_code: int, **kwargs: Any) -> Response:
        """Helper method to create JSON responses."""
        from flask import jsonify

        return jsonify(kwargs), status_code

    def response_404(self) -> Response:
        """Helper method to create 404 responses."""
        from flask import jsonify

        return jsonify({"message": "Not found"}), 404

    @expose("/_info", methods=("GET",))
    @protect()
    @safe
    def info(self, **kwargs: Any) -> Response:
        """Get API info including permissions.
        ---
        get:
          summary: Get API info
          responses:
            200:
              description: API info
              content:
                application/json:
                  schema:
                    type: object
                    properties:
                      permissions:
                        type: array
                        items:
                          type: string
        """
        return self.response(200, permissions=["can_read"])

    @protect()
    @safe
    @expose("/", methods=("GET",))
    @rison(get_list_schema)
    def get_list(self, **kwargs: Any) -> Response:
        """List all enabled extensions.

        Supports the Flask-AppBuilder ``q`` query parameter for filtering. The
        ``filters`` entry accepts ``{"col", "opr", "value"}`` mappings where
        ``col`` is ``publisher`` or ``name`` and ``opr`` is ``eq`` (exact) or
        ``ct`` (case-insensitive contains), e.g.
        ``?q=(filters:!((col:publisher,opr:eq,value:acme)))``.
        ---
        get_list:
          summary: List all enabled extensions.
          parameters:
          - in: query
            name: q
            content:
              application/json:
                schema:
                  $ref: '#/components/schemas/get_list_schema'
          responses:
            200:
              description: List of all enabled extensions
              content:
                application/json:
                  schema:
                    type: object
                    properties:
                        result:
                            type: array
                            items:
                              type: object
                              properties:
                                remoteEntry:
                                  type: string
                                remoteEntry:
                                  type: string
            400:
              $ref: '#/components/responses/400'
            401:
              $ref: '#/components/responses/401'
            422:
              $ref: '#/components/responses/422'
            500:
              $ref: '#/components/responses/500'
        """
        result = [
            build_extension_data(extension) for extension in get_extensions().values()
        ]

        filters = kwargs.get("rison", {}).get("filters", [])
        try:
            result = filter_extensions(result, filters)
        except ExtensionFilterError as ex:
            return self.response(400, message=str(ex))

        response = {
            "result": result,
            "count": len(result),
        }

        return self.response(200, **response)

    @protect()
    @safe
    @expose("/<publisher>/<name>", methods=("GET",))
    def get(self, publisher: str, name: str, **kwargs: Any) -> Response:
        """Get an extension by its publisher and name.
        ---
        get:
          summary: Get an extension by its publisher and name.
          parameters:
          - in: path
            schema:
              type: string
            name: publisher
          - in: path
            schema:
              type: string
            name: name
          responses:
            200:
              description: Extension details
              content:
                application/json:
                  schema:
                    type: object
                    properties:
                        result:
                            type: array
                            items:
                              type: object
                              properties:
                                remoteEntry:
                                  type: string
                                remoteEntry:
                                  type: string
            400:
              $ref: '#/components/responses/400'
            401:
              $ref: '#/components/responses/401'
            422:
              $ref: '#/components/responses/422'
            500:
              $ref: '#/components/responses/500'
        """
        # Reconstruct composite ID from publisher and name
        composite_id = f"{publisher}.{name}"
        extensions = get_extensions()
        extension = extensions.get(composite_id)
        if not extension:
            return self.response_404()
        extension_data = build_extension_data(extension)
        return self.response(200, result=extension_data)

    @protect()
    @safe
    @expose("/<publisher>/<name>/<file>", methods=("GET",))
    def content(self, publisher: str, name: str, file: str) -> Response:
        """Get a frontend chunk of an extension.
        ---
        get:
          summary: Get a frontend chunk of an extension.
          parameters:
          - in: path
            schema:
              type: string
            name: publisher
            description: publisher of the extension
          - in: path
            schema:
              type: string
            name: name
            description: technical name of the extension
          - in: path
            schema:
              type: string
            name: file
            description: name of the requested chunk
          responses:
            200:
              description: Extension import result
              content:
                application/json:
                  schema:
                    type: object
                    properties:
                      message:
                        type: string
            400:
              $ref: '#/components/responses/400'
            401:
              $ref: '#/components/responses/401'
            422:
              $ref: '#/components/responses/422'
            500:
              $ref: '#/components/responses/500'
        """
        # Reconstruct composite ID from publisher and name
        composite_id = f"{publisher}.{name}"
        extensions = get_extensions()
        extension = extensions.get(composite_id)
        if not extension:
            return self.response_404()

        chunk = extension.frontend.get(file)
        if not chunk:
            return self.response_404()

        mimetype, _ = mimetypes.guess_type(file)
        if not mimetype:
            mimetype = "application/octet-stream"

        response = send_file(BytesIO(chunk), mimetype=mimetype)
        # Chunk filenames include a content hash, so they are immutable.
        response.cache_control.max_age = 31536000
        response.cache_control.public = True
        response.cache_control.immutable = True
        return response
