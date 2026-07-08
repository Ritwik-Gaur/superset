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

from typing import Any

import pytest
from pytest_mock import MockerFixture

from superset.extensions.api import (
    ExtensionFilterError,
    filter_extensions,
)

EXTENSIONS: list[dict[str, Any]] = [
    {"id": "acme.widget", "publisher": "acme", "name": "widget"},
    {"id": "acme.gadget", "publisher": "acme", "name": "gadget"},
    {"id": "globex.widget", "publisher": "globex", "name": "widget-pro"},
]


def _names(result: list[dict[str, Any]]) -> set[str]:
    return {data["id"] for data in result}


def test_filter_extensions_unfiltered() -> None:
    # No filters returns every extension unchanged.
    assert filter_extensions(EXTENSIONS, []) == EXTENSIONS


def test_filter_extensions_by_publisher_eq() -> None:
    result = filter_extensions(
        EXTENSIONS, [{"col": "publisher", "opr": "eq", "value": "acme"}]
    )
    assert _names(result) == {"acme.widget", "acme.gadget"}


def test_filter_extensions_by_name_eq() -> None:
    result = filter_extensions(
        EXTENSIONS, [{"col": "name", "opr": "eq", "value": "widget"}]
    )
    assert _names(result) == {"acme.widget"}


def test_filter_extensions_by_name_contains_is_case_insensitive() -> None:
    result = filter_extensions(
        EXTENSIONS, [{"col": "name", "opr": "ct", "value": "WIDGET"}]
    )
    assert _names(result) == {"acme.widget", "globex.widget"}


def test_filter_extensions_multiple_filters_are_anded() -> None:
    result = filter_extensions(
        EXTENSIONS,
        [
            {"col": "publisher", "opr": "eq", "value": "globex"},
            {"col": "name", "opr": "ct", "value": "widget"},
        ],
    )
    assert _names(result) == {"globex.widget"}


def test_filter_extensions_no_match_returns_empty() -> None:
    result = filter_extensions(
        EXTENSIONS, [{"col": "publisher", "opr": "eq", "value": "missing"}]
    )
    assert result == []


def test_filter_extensions_invalid_column_raises() -> None:
    with pytest.raises(ExtensionFilterError):
        filter_extensions(
            EXTENSIONS, [{"col": "version", "opr": "eq", "value": "1.0.0"}]
        )


def test_filter_extensions_invalid_operator_raises() -> None:
    with pytest.raises(ExtensionFilterError):
        filter_extensions(
            EXTENSIONS, [{"col": "publisher", "opr": "gt", "value": "acme"}]
        )


# ``ExtensionsRestApi`` is only registered when the ``ENABLE_EXTENSIONS`` feature
# flag is on, so the endpoint tests below build the app with it enabled.
with_extensions_enabled = pytest.mark.parametrize(
    "app",
    [{"FEATURE_FLAGS": {"ENABLE_EXTENSIONS": True}}],
    indirect=True,
)


def _patch_extensions(mocker: MockerFixture) -> None:
    """Make the endpoint serve the ``EXTENSIONS`` fixtures."""
    mocker.patch(
        "superset.extensions.api.get_extensions",
        return_value={data["id"]: data for data in EXTENSIONS},
    )
    mocker.patch(
        "superset.extensions.api.build_extension_data",
        side_effect=lambda extension: extension,
    )


@with_extensions_enabled
def test_get_list_unfiltered(
    client: Any, full_api_access: None, mocker: MockerFixture
) -> None:
    _patch_extensions(mocker)
    response = client.get("/api/v1/extensions/")
    assert response.status_code == 200
    payload = response.json
    assert payload["count"] == 3
    assert {data["id"] for data in payload["result"]} == {
        "acme.widget",
        "acme.gadget",
        "globex.widget",
    }


@with_extensions_enabled
def test_get_list_filtered_by_publisher(
    client: Any, full_api_access: None, mocker: MockerFixture
) -> None:
    _patch_extensions(mocker)
    response = client.get(
        "/api/v1/extensions/?q=(filters:!((col:publisher,opr:eq,value:acme)))"
    )
    assert response.status_code == 200
    payload = response.json
    assert payload["count"] == 2
    assert {data["id"] for data in payload["result"]} == {
        "acme.widget",
        "acme.gadget",
    }


@with_extensions_enabled
def test_get_list_filtered_by_name_contains(
    client: Any, full_api_access: None, mocker: MockerFixture
) -> None:
    _patch_extensions(mocker)
    response = client.get(
        "/api/v1/extensions/?q=(filters:!((col:name,opr:ct,value:widget)))"
    )
    assert response.status_code == 200
    payload = response.json
    assert {data["id"] for data in payload["result"]} == {
        "acme.widget",
        "globex.widget",
    }


@with_extensions_enabled
def test_get_list_invalid_filter_column_returns_400(
    client: Any, full_api_access: None, mocker: MockerFixture
) -> None:
    _patch_extensions(mocker)
    response = client.get(
        "/api/v1/extensions/?q=(filters:!((col:version,opr:eq,value:'1.0.0')))"
    )
    assert response.status_code == 400
    assert "Invalid filter column" in response.json["message"]


@with_extensions_enabled
def test_get_list_malformed_q_returns_400(
    client: Any, full_api_access: None, mocker: MockerFixture
) -> None:
    _patch_extensions(mocker)
    response = client.get("/api/v1/extensions/?q=(filters:!((col:name")
    assert response.status_code == 400
