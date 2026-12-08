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
"""Read a single ordinary table from a standalone SQLite database."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path
from shutil import copyfileobj
from tempfile import TemporaryDirectory
from typing import BinaryIO

from pandas import DataFrame, read_sql_query
from pandas.errors import DatabaseError
from superset_core.extensions.file_importers import (
    ExtensionFileImporter,
    FileImportError,
    FileImportSource,
)

_SQLITE_HEADER = b"SQLite format 3\x00"
_TABLES_QUERY = """
    SELECT name
    FROM pragma_table_list
    WHERE schema = 'main'
      AND type = 'table'
      AND lower(substr(name, 1, 7)) <> 'sqlite_'
    ORDER BY name
"""


@contextmanager
def _open_database(file: BinaryIO) -> Iterator[sqlite3.Connection]:
    """Stage the upload on disk and open the private copy read-only."""
    try:
        header = file.read(len(_SQLITE_HEADER))
        if header != _SQLITE_HEADER:
            raise FileImportError("The upload is not a SQLite 3 database file.")

        with TemporaryDirectory(prefix="superset-sqlite-") as directory:
            path = Path(directory) / "upload.sqlite"
            with path.open("wb") as copy:
                copy.write(header)
                copyfileobj(file, copy)

            with closing(
                sqlite3.connect(f"{path.as_uri()}?mode=ro&immutable=1", uri=True)
            ) as connection:
                connection.execute("PRAGMA trusted_schema = OFF")
                yield connection
    except (OSError, sqlite3.Error, DatabaseError) as error:
        raise FileImportError("Unable to read the SQLite database file.") from error


def _table_names(connection: sqlite3.Connection) -> list[str]:
    """List ordinary user tables, excluding views and virtual or shadow tables."""
    return [name for (name,) in connection.execute(_TABLES_QUERY)]


class SQLiteFileImporter(ExtensionFileImporter):
    """Expose SQLite tables through Superset's file importer contract."""

    id = "cscd01.sqlite-importer"
    name = "SQLite"
    extensions = frozenset({"db", "sqlite", "sqlite3"})

    def list_sources(self, file: BinaryIO) -> list[FileImportSource]:
        """Use each table's exact name as its source ID and label."""
        with _open_database(file) as connection:
            return [{"id": name, "name": name} for name in _table_names(connection)]

    def read_source(self, file: BinaryIO, source_id: str) -> DataFrame:
        """Read all rows from the selected user table."""
        with _open_database(file) as connection:
            if source_id not in _table_names(connection):
                raise FileImportError("The selected SQLite table does not exist.")

            # Parameters bind values. SQLite identifiers use double quotes,
            # and embedded double quotes are escaped by doubling them.
            identifier = '"' + source_id.replace('"', '""') + '"'
            # Preserve 64-bit integers in columns that also contain NULL.
            return read_sql_query(
                f"SELECT * FROM main.{identifier}",
                connection,
                dtype_backend="numpy_nullable",
            )
