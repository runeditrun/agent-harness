#!/usr/bin/env python3
"""Package a stopped, restored Oncall SQLite database for an empty hosted D1."""

import argparse
from collections import defaultdict
from graphlib import TopologicalSorter
import hashlib
import io
import os
from pathlib import Path
import re
import sqlite3

SQL_LIMIT = 95_000  # Leave room within D1's SQL statement limit.
BUFFER = "rer_restore_value_buffer"
DATA_STATEMENT = re.compile(r'(?:INSERT INTO|DELETE FROM) "?(\w+)"?')
QUOTED_LITERAL = re.compile(r"[xX]'[a-fA-F0-9]*'|'(?:''|[^'])*'")


def table_names(database):
    return [
        name for name, in database.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")
        if not name.startswith(("_cf_", "sqlite_"))
    ]


def row_hashes(database, table):
    quoted = '"' + table.replace('"', '""') + '"'
    return sorted(hashlib.sha256(repr(tuple(row)).encode()).digest()
                  for row in database.execute("SELECT * FROM " + quoted))


def compare(source, target):
    tables = table_names(source)
    if tables != table_names(target):
        raise ValueError("D1 table inventories differ")
    for table in tables:
        if row_hashes(source, table) != row_hashes(target, table):
            raise ValueError(f"D1 rows differ in {table}")
    return len(tables)


def write_replay(source, output):
    tables, writes, objects = [], defaultdict(list), []
    for statement in source.iterdump():
        if statement in {"BEGIN TRANSACTION;", "COMMIT;"}:
            continue
        if re.match(r'(?:INSERT INTO|CREATE TABLE) "?_cf_', statement):
            continue
        if statement.startswith("CREATE TABLE"):
            tables.append(statement)
        elif match := DATA_STATEMENT.match(statement):
            writes[match[1]].append(statement)
        else:
            objects.append(statement)

    # D1 checks references while loading tables. Install their definitions
    # first, then load parent rows before children. Install triggers last.
    graph = {
        name: {row[2] for row in source.execute(f'PRAGMA foreign_key_list("{name}")') if row[2] in writes}
        for name in writes if name != "sqlite_sequence"
    }
    order = list(TopologicalSorter(graph).static_order())
    if "sqlite_sequence" in writes:
        order.append("sqlite_sequence")

    staged = 0
    output.write("PRAGMA defer_foreign_keys=TRUE;\n")
    output.write(f"CREATE TABLE {BUFFER}(id INTEGER PRIMARY KEY, value NOT NULL);\n")

    def stage_literal(match):
        nonlocal staged
        literal = match[0]
        if len(literal.encode()) < 48_000:
            return literal
        staged += 1
        if literal[0] in "xX":
            value = literal[2:-1]
            pieces = [f"X'{value[i:i + 48_000]}'" for i in range(0, len(value), 48_000)]
            concat = "CAST(value||{piece} AS BLOB)"
        else:
            value = literal[1:-1].replace("''", "'")
            pieces = ["'" + value[i:i + 10_000].replace("'", "''") + "'"
                      for i in range(0, len(value), 10_000)]
            concat = "value||{piece}"
        output.write(f"INSERT INTO {BUFFER} VALUES({staged},{pieces[0]});\n")
        for piece in pieces[1:]:
            output.write(f"UPDATE {BUFFER} SET value={concat.format(piece=piece)} WHERE id={staged};\n")
        return f"(SELECT value FROM {BUFFER} WHERE id={staged})"

    for statement in (*tables, *(stmt for name in order for stmt in writes[name]), *objects):
        if len(statement.encode()) > SQL_LIMIT and statement.startswith("INSERT INTO"):
            statement = QUOTED_LITERAL.sub(stage_literal, statement)
        if len(statement.encode()) > SQL_LIMIT:
            raise ValueError("SQL statement exceeds D1's import limit")
        output.write(statement + "\n")
    output.write(f"DROP TABLE {BUFFER};\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sqlite", type=Path, help="Stopped disposable local D1 after rer import")
    command = parser.add_mutually_exclusive_group(required=True)
    command.add_argument("--output", type=Path, help="New private SQL file")
    command.add_argument("--compare", type=Path, help="Private SQL export read back from hosted D1")
    args = parser.parse_args()

    with sqlite3.connect(args.sqlite.resolve().as_uri() + "?mode=ro", uri=True) as source:
        if not {"oc_members", "ik_jobs", "d1_migrations"}.issubset(table_names(source)):
            parser.error("Expected an Oncall D1 database")
        with sqlite3.connect(":memory:") as replayed:
            if args.compare:
                replayed.executescript(args.compare.read_text())
            else:
                # Check the entire replay before leaving a file available for upload.
                sql = io.StringIO()
                write_replay(source, sql)
                script = sql.getvalue()
                replayed.executescript("PRAGMA foreign_keys=ON; BEGIN;\n" + script + "COMMIT;")
            if replayed.execute("PRAGMA foreign_key_check").fetchone():
                raise ValueError("D1 replay has invalid references")
            count = compare(source, replayed)
            if args.output:
                descriptor = os.open(args.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                try:
                    with os.fdopen(descriptor, "w", encoding="utf-8") as output:
                        output.write(script)
                except BaseException:
                    args.output.unlink()
                    raise
    print(f"D1 replay matches every row in {count} tables.")


if __name__ == "__main__":
    main()
