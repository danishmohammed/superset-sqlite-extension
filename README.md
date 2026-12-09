# SQLite File Importer for Apache Superset

Upload a standalone SQLite 3 database (`.db`, `.sqlite`, or `.sqlite3`),
select one table, and import its rows into an existing Superset destination.
The importer lists ordinary user tables. Views, virtual tables, and SQLite
internal tables are excluded.

This backend-only extension requires the `@file_importer` SDK decorator on
Superset's `feature/extensible-file-import` branch (`a3f27fe43a` or later),
Python 3.11+, and SQLite 3.37+ in Superset's Python runtime. It uses pandas
from Superset's environment.

## Build and load

Install the extension CLI from the same Superset checkout for development.
From the extension repository root:

```bash
python -m pip install -e "$SUPERSET_CHECKOUT/superset-core" \
  -e "$SUPERSET_CHECKOUT/superset-extensions-cli"
superset-extensions bundle
```

Set `SUPERSET_CHECKOUT` to the path of your Superset clone before running
these commands. The build produces `sqlite-importer-0.1.0.supx`. Copy it
into Superset's `EXTENSIONS_PATH`. To iterate on an unpackaged project, run
`superset-extensions build` and add the project root to `LOCAL_EXTENSIONS`.
The configured paths must be visible from the Superset runtime.

For the development Compose setup, the default bundle directory is
`docker/extensions/` inside the Superset checkout. In
`docker/pythonpath_dev/superset_config_docker.py`, merge these settings into
your existing local configuration:

```python
from superset.config import ALLOWED_EXTENSIONS as DEFAULT_ALLOWED_EXTENSIONS

ALLOWED_EXTENSIONS = DEFAULT_ALLOWED_EXTENSIONS | {"db", "sqlite", "sqlite3"}
```

Enable `ENABLE_EXTENSIONS` if it is off. Restart Superset so it discovers
the extension. In the development Compose setup, use
`docker compose restart superset` from the Superset checkout.

## Try an import

Generate the demo database from the extension repository:

```bash
sqlite3 demo.sqlite < examples/demo.sql
```

Pick **Upload SQLite** from the Databases page or **+ → Data**. Choose a
file, select one **Source** table, then choose an upload-enabled destination
and enter a destination table name. Superset uses format ID
`extensions.cscd01.sqlite-importer.sqlite` and sends the original SQLite table name
as the source ID.

Export a standalone snapshot when the source database is active or uses
write-ahead logging. For example, run
`sqlite3 source.sqlite ".backup snapshot.sqlite"` and upload
`snapshot.sqlite`. The extension only receives the uploaded file.

## Tests

With the matching SDK installed in a Python environment with pandas and
pytest installed, run:

```bash
PYTHONPATH=backend/src python -m pytest -q
```

The tests generate a two-table SQLite file, verify that discovery omits
internal objects, and check that selecting a table reads its own rows.
