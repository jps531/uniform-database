"""
Read the legacy MySQL database from its mysqldump files, without a MySQL server.

The dump is one file per schema (`dump-raleightabledata-….sql`): each table's
`CREATE TABLE` names its columns, and its `INSERT INTO … VALUES (…),(…);`
lines hold the rows. `read_schema` returns every table as a list of dicts,
keyed by column name, with SQL NULL as None, numbers as int or float and
everything else as str.

The dump stays on the Mac, outside the repo: it holds the old site's data,
not code. Pass its folder to the scripts that read it.
"""

import re
from pathlib import Path

CREATE = re.compile(r"^CREATE TABLE `([^`]+)` \((.*?)^\) ", re.S | re.M)
COLUMN = re.compile(r"^\s*`([^`]+)`", re.M)
INSERT = re.compile(r"^INSERT INTO `([^`]+)` VALUES (.*);$", re.M)
ESCAPES = {"0": "\0", "b": "\b", "n": "\n", "r": "\r", "t": "\t", "Z": "\x1a"}


def schema_file(folder: Path, schema: str) -> Path:
    """The dump file for one schema in `folder` (`dump-{schema}-{timestamp}.sql`); exits unless exactly one matches."""
    matches = sorted(folder.glob(f"dump-{schema}-*.sql"))
    if len(matches) != 1:
        raise SystemExit(f"Expected one dump-{schema}-*.sql in {folder}, found {len(matches)}.")
    return matches[0]


def columns(sql: str) -> dict:
    """{table: [column, …]} from every CREATE TABLE in `sql`, in declared order (keys and constraints skipped)."""
    return {name: COLUMN.findall(body) for name, body in CREATE.findall(sql)}


def scalar(token: str):
    """One unquoted SQL value: NULL as None, an integer as int, any other number as float."""
    if token.upper() == "NULL":
        return None
    try:
        return int(token)
    except ValueError:
        return float(token)


def tuples(values: str) -> list:
    """The rows of one INSERT's VALUES list, `(1,'a\\'b',NULL),(2,…)`, as lists of Python values."""
    rows, row, i, n = [], None, 0, len(values)
    while i < n:
        c = values[i]
        if c == "(":
            row, i = [], i + 1
        elif c == ")":
            rows.append(row)
            i += 1
        elif c in ", ":
            i += 1
        elif c == "'":
            out, i = [], i + 1
            while values[i] != "'":
                if values[i] == "\\":
                    out.append(ESCAPES.get(values[i + 1], values[i + 1]))
                    i += 2
                else:
                    out.append(values[i])
                    i += 1
            row.append("".join(out))
            i += 1
        else:
            j = i
            while values[j] not in ",)":
                j += 1
            row.append(scalar(values[i:j]))
            i = j
    return rows


def read_schema(folder: Path, schema: str) -> dict:
    """Every table of one schema's dump file as {table: [ {column: value}, … ]}; a table with no rows is []."""
    sql = schema_file(folder, schema).read_text(encoding="utf-8")
    cols = columns(sql)
    tables = {name: [] for name in cols}
    for name, values in INSERT.findall(sql):
        for row in tuples(values):
            if len(row) != len(cols[name]):
                raise SystemExit(f"{schema}.{name}: a row has {len(row)} values for {len(cols[name])} columns.")
            tables[name].append(dict(zip(cols[name], row, strict=True)))
    return tables
