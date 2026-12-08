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
"""Exercise the importer against SQLite files generated for each test."""

import sqlite3
from contextlib import closing
from io import BytesIO
from pathlib import Path

import pytest
from superset_core.extensions.file_importers import FileImportError

from cscd01.sqlite_importer.entrypoint import file_importers

importer = file_importers[0]


@pytest.fixture
def sqlite_file(tmp_path: Path) -> bytes:
    """Provide two tables and a view, with a quoted name on the second table."""
    path = tmp_path / "sample.sqlite"
    with closing(sqlite3.connect(path)) as connection:
        fixture = Path(__file__).resolve().parents[1] / "examples" / "demo.sql"
        connection.executescript(fixture.read_text(encoding="utf-8"))
    return path.read_bytes()


def test_lists_only_user_tables(sqlite_file: bytes) -> None:
    """Views and the SQLite sequence table are excluded from source discovery."""
    with BytesIO(sqlite_file) as upload:
        assert importer.list_sources(upload) == [
            {"id": "customers", "name": "customers"},
            {"id": 'order "details"', "name": 'order "details"'},
        ]
        assert not upload.closed


def test_reads_the_selected_quoted_table(sqlite_file: bytes) -> None:
    """The selection is by exact source ID, even with spaces or quotes."""
    with BytesIO(sqlite_file) as upload:
        result = importer.read_source(upload, 'order "details"')
        assert result.to_dict("records") == [{"id": 2, "description": "second table"}]
        assert not upload.closed


@pytest.mark.parametrize(
    "source_id", ["missing", "CUSTOMERS", "customer_names", "sqlite_sequence"]
)
def test_rejects_unknown_or_non_table_sources(
    sqlite_file: bytes, source_id: str
) -> None:
    """Only sources presented by discovery are eligible for import."""
    with pytest.raises(FileImportError, match="selected SQLite table"):
        importer.read_source(BytesIO(sqlite_file), source_id)


@pytest.mark.parametrize(
    "payload", [b"", b"not SQLite", b"SQLite format 3\x00" + b"x" * 100]
)
def test_reports_invalid_sqlite_files(payload: bytes) -> None:
    """Expose invalid uploads as the extension contract's file error."""
    with pytest.raises(FileImportError):
        importer.list_sources(BytesIO(payload))


def test_empty_table_retains_columns(tmp_path: Path) -> None:
    """An empty user table remains selectable and preserves its schema."""
    path = tmp_path / "empty.sqlite"
    with closing(sqlite3.connect(path)) as connection:
        connection.execute("CREATE TABLE empty_table (id INTEGER, value TEXT)")
    with path.open("rb") as upload:
        frame = importer.read_source(upload, "empty_table")
    assert frame.empty
    assert list(frame.columns) == ["id", "value"]


def test_preserves_large_integers_in_nullable_column(tmp_path: Path) -> None:
    """Import an exact 64-bit integer alongside a SQL NULL."""
    path = tmp_path / "nullable.sqlite"
    large_id = 2**53 + 1
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.execute("CREATE TABLE records (id INTEGER)")
        connection.executemany("INSERT INTO records VALUES (?)", [(large_id,), (None,)])

    with path.open("rb") as upload:
        frame = importer.read_source(upload, "records")

    with closing(sqlite3.connect(":memory:")) as destination:
        frame.to_sql("imported", destination, index=False)
        assert destination.execute("SELECT id FROM imported").fetchall() == [
            (large_id,),
            (None,),
        ]
