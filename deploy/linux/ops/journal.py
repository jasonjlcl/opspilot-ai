"""Copy and verify the OpsPilot SQLite journal with the online backup API."""

import argparse
from contextlib import closing
from hashlib import sha256
from pathlib import Path
import sqlite3


def read_only(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)


def signature(path: Path) -> str:
    with closing(read_only(path)) as connection:
        if connection.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise ValueError("journal integrity check failed")
        if connection.execute("PRAGMA foreign_key_check").fetchone() is not None:
            raise ValueError("journal foreign key check failed")
        digest = sha256()
        for line in connection.iterdump():
            digest.update(line.encode() + b"\n")
        return digest.hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("backup", "verify"))
    parser.add_argument("source", type=Path)
    parser.add_argument("target", type=Path)
    args = parser.parse_args()

    try:
        if args.operation == "verify":
            expected = signature(args.source)
        with args.target.open("xb"):
            pass
        with closing(read_only(args.source)) as source:
            with closing(sqlite3.connect(args.target)) as target:
                source.backup(target, sleep=0.1)
        restored = signature(args.target)
        if args.operation == "verify" and restored != expected:
            raise ValueError("the restored journal differs from the backup")
    except (OSError, sqlite3.Error, ValueError) as error:
        parser.exit(1, f"Journal check failed: {error}\n")
    print("SQLite journal integrity and foreign keys verified.")


if __name__ == "__main__":
    main()
