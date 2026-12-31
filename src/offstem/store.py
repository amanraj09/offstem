"""The only code that touches the database."""

import os
import re
import sqlite3
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import fields
from datetime import UTC, datetime
from pathlib import Path
from typing import get_args

from .models import Branch, Note, Session, Status, OffstemError

ROOT_ID = "b0"
MAP_SESSION = "map"
BUSY_TIMEOUT_MS = 5000
EDITABLE = ("title", "short_summary", "summary", "conclusion", "status")

MAX_OPTIONS = 8
BRANCHES_TABLE = """CREATE TABLE {name} (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        parent_id INTEGER REFERENCES branches(id) ON DELETE CASCADE,
        title TEXT NOT NULL,
        short_summary TEXT NOT NULL DEFAULT '',
        summary TEXT NOT NULL DEFAULT '',
        conclusion TEXT NOT NULL DEFAULT '',
        status TEXT NOT NULL DEFAULT 'open'
            CHECK (status IN ('open', 'concluded', 'parked', 'untried')),
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        created_by_agent TEXT NOT NULL,
        created_in_session TEXT NOT NULL,
        kind TEXT NOT NULL DEFAULT 'topic' CHECK (kind IN ('topic', 'question'))
    )"""
OLD_COLUMNS = (
    "id, parent_id, title, short_summary, summary, conclusion, status,"
    " created_at, updated_at, created_by_agent, created_in_session"
)
BRANCH_FIELDS = tuple(f.name for f in fields(Branch))

SCHEMA = (
    BRANCHES_TABLE.format(name="IF NOT EXISTS branches"),
    "CREATE INDEX IF NOT EXISTS branches_parent ON branches(parent_id)",
    """CREATE TABLE IF NOT EXISTS notes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        branch_id INTEGER NOT NULL REFERENCES branches(id) ON DELETE CASCADE,
        text TEXT NOT NULL,
        created_at TEXT NOT NULL,
        agent TEXT NOT NULL,
        session TEXT NOT NULL
    )""",
    "CREATE INDEX IF NOT EXISTS notes_branch ON notes(branch_id)",
    """CREATE TABLE IF NOT EXISTS sessions (
        id TEXT PRIMARY KEY,
        agent TEXT NOT NULL,
        started_at TEXT NOT NULL,
        last_seen_at TEXT NOT NULL,
        current_branch_id INTEGER NOT NULL REFERENCES branches(id),
        -- the branch this session was in when someone deleted it on the map
        deleted_branch TEXT
    )""",
)


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="microseconds")


def _one_line(text: str) -> str:
    return " ".join(text.split())


def _title(text: str) -> str:
    title = _one_line(text)
    if not title:
        raise OffstemError("A branch needs a title.")
    return title


def _check_status(status: str) -> str:
    if status not in get_args(Status):
        raise OffstemError(
            f"Unknown status '{status}'. Use open, concluded, parked or untried."
        )
    return status


def _same(a: str, b: str) -> bool:
    return _one_line(a).casefold() == _one_line(b).casefold()


def _key(branch_id: str) -> int:
    match = re.fullmatch(r"[bB]?([0-9]{1,18})", branch_id.strip())
    if not match:
        raise OffstemError(f"'{branch_id}' is not a branch id. Ids look like b7.")
    return int(match[1])


def _branch(row: sqlite3.Row | dict) -> Branch:
    # By name, so a column added by a later version (or not yet added) is fine.
    values = {name: row[name] for name in BRANCH_FIELDS if name in row.keys()}
    parent = values["parent_id"]
    values["id"] = f"b{values['id']}"
    values["parent_id"] = None if parent is None else f"b{parent}"
    return Branch(**values)


def _note(row: sqlite3.Row) -> Note:
    return Note(**{**dict(row), "branch_id": f"b{row['branch_id']}"})


def _session(row: sqlite3.Row) -> Session:
    return Session(
        id=row["id"],
        agent=row["agent"],
        started_at=row["started_at"],
        last_seen_at=row["last_seen_at"],
        current_branch_id=f"b{row['current_branch_id']}",
    )


class Store:
    _read_only = False

    def __init__(self, db_path: Path, project_name: str):
        self._path = db_path
        self._use_wal()
        self._migrate()
        with self._write() as db:
            for statement in SCHEMA:
                db.execute(statement)
            now = _now()
            db.execute(
                "INSERT OR IGNORE INTO branches"
                " (id, title, created_at, updated_at, created_by_agent, created_in_session)"
                " VALUES (0, ?, ?, ?, 'offstem', '')",
                (_one_line(project_name) or "project", now, now),
            )

    def _migrate(self) -> None:
        """Rebuild an older `branches` table, whose status check predates `untried`.
        SQLite can't change a CHECK in place. Foreign keys are off so that dropping the
        old table doesn't cascade into notes."""
        def outdated(db: sqlite3.Connection) -> bool:
            row = db.execute(
                "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'branches'"
            ).fetchone()
            return row is not None and "'untried'" not in row[0]

        with self._read() as db:
            if not outdated(db):
                return
            db.execute("PRAGMA foreign_keys = OFF")
            db.execute("BEGIN IMMEDIATE")
            try:
                if outdated(db):  # another process may have just done it
                    sequence = db.execute(
                        "SELECT seq FROM sqlite_sequence WHERE name = 'branches'"
                    ).fetchone()
                    db.execute(BRANCHES_TABLE.format(name="branches_new"))
                    db.execute(
                        f"INSERT INTO branches_new ({OLD_COLUMNS})"
                        f" SELECT {OLD_COLUMNS} FROM branches"
                    )
                    db.execute("DROP TABLE branches")
                    db.execute("ALTER TABLE branches_new RENAME TO branches")
                    db.execute("CREATE INDEX IF NOT EXISTS branches_parent ON branches(parent_id)")
                    if sequence:
                        db.execute(
                            "UPDATE sqlite_sequence SET seq = MAX(seq, ?) WHERE name = 'branches'",
                            (sequence[0],),
                        )
                    if db.execute("PRAGMA foreign_key_check").fetchone():
                        raise OffstemError("The database's links are broken; nothing was changed.")
            except BaseException:
                db.execute("ROLLBACK")
                raise
            db.execute("COMMIT")

    @classmethod
    def peek(cls, db_path: Path) -> "Store":
        """A store that only reads: no schema step, no locks, nothing written."""
        store = cls.__new__(cls)
        store._path, store._read_only = db_path, True
        return store

    # Connections are short-lived: tools and the map both call in from
    # different threads, and sqlite3 connections belong to one thread.
    @contextmanager
    def _read(self) -> Iterator[sqlite3.Connection]:
        if self._read_only:
            # In a folder nobody can write to, SQLite can't make its WAL index, but
            # nothing can change the file either, so it may read it as immutable.
            frozen = "&immutable=1" if not os.access(self._path.parent, os.W_OK) else ""
            uri = f"{self._path.as_uri()}?mode=ro{frozen}"
            db = sqlite3.connect(uri, uri=True, isolation_level=None)
        else:
            db = sqlite3.connect(self._path, isolation_level=None)
        try:
            db.row_factory = sqlite3.Row
            db.execute(f"PRAGMA busy_timeout = {BUSY_TIMEOUT_MS}")
            db.execute("PRAGMA foreign_keys = ON")
            yield db
        finally:
            db.close()

    @contextmanager
    def _write(self) -> Iterator[sqlite3.Connection]:
        with self._read() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                yield db
            except BaseException:
                db.execute("ROLLBACK")
                raise
            db.execute("COMMIT")

    def _use_wal(self) -> None:
        # SQLite doesn't apply the busy timeout to the switch into WAL mode, so
        # two agents opening a new project together need a retry here.
        deadline = time.monotonic() + BUSY_TIMEOUT_MS / 1000
        while True:
            try:
                with self._read() as db:
                    db.execute("PRAGMA journal_mode = WAL")
                return
            except sqlite3.OperationalError as e:
                if "locked" not in str(e) or time.monotonic() > deadline:
                    raise
                time.sleep(0.02)

    # --- lookups inside an open connection ---

    @staticmethod
    def _get(db: sqlite3.Connection, key: int) -> Branch:
        row = db.execute("SELECT * FROM branches WHERE id = ?", (key,)).fetchone()
        if row is None:
            raise OffstemError(f"There is no branch b{key}.")
        return _branch(row)

    @staticmethod
    def _children(db: sqlite3.Connection, key: int) -> list[Branch]:
        return [_branch(r) for r in db.execute(
            "SELECT * FROM branches WHERE parent_id = ? ORDER BY id", (key,)
        )]

    @staticmethod
    def _open(db: sqlite3.Connection, key: int) -> None:
        db.execute("UPDATE branches SET status = 'open', updated_at = ? WHERE id = ?",
                   (_now(), key))

    @staticmethod
    def _get_session(db: sqlite3.Connection, session_id: str) -> Session:
        row = db.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()
        if row is None:
            raise OffstemError("Unknown session.")
        return _session(row)

    def _seen(self, db: sqlite3.Connection, session_id: str) -> Session:
        db.execute(
            "UPDATE sessions SET last_seen_at = ? WHERE id = ?", (_now(), session_id)
        )
        return self._get_session(db, session_id)

    @staticmethod
    def _move(db: sqlite3.Connection, session_id: str, key: int) -> None:
        db.execute(
            "UPDATE sessions SET current_branch_id = ?, deleted_branch = NULL WHERE id = ?",
            (key, session_id),
        )

    def _check_still_there(self, session_id: str) -> None:
        """Before writing to "the current branch", make sure it's the one the agent
        means: if its branch was deleted, it now sits on the parent. Say so once."""
        with self._write() as db:
            row = db.execute(
                "SELECT deleted_branch, current_branch_id FROM sessions WHERE id = ?",
                (session_id,),
            ).fetchone()
            deleted = row and row["deleted_branch"]
            if deleted:
                db.execute(
                    "UPDATE sessions SET deleted_branch = NULL WHERE id = ?", (session_id,)
                )
        if deleted:
            raise OffstemError(
                f'Your branch "{deleted}" was deleted on the map. Nothing was saved.'
                f" You are now on b{row['current_branch_id']}."
            )

    # --- what agents do ---

    def ensure_session(self, session_id: str, agent: str) -> Session:
        with self._write() as db:
            now = _now()
            db.execute(
                "INSERT INTO sessions (id, agent, started_at, last_seen_at, current_branch_id)"
                " VALUES (?, ?, ?, ?, 0)"
                " ON CONFLICT(id) DO UPDATE SET last_seen_at = excluded.last_seen_at",
                (session_id, agent, now, now),
            )
            return self._get_session(db, session_id)

    def start_branch(
        self,
        session_id: str,
        title: str,
        short_summary: str,
        parent_id: str | None = None,
    ) -> Branch:
        with self._write() as db:
            session = self._seen(db, session_id)
            parent = _key(parent_id or session.current_branch_id)
            above = self._get(db, parent)
            now = _now()
            if above.kind == "question":
                for child in self._children(db, parent):
                    if _same(child.title, title):  # it's one of the options: explore it
                        self._open(db, _key(child.id))
                        self._move(db, session_id, _key(child.id))
                        return self._get(db, _key(child.id))
            if above.status == "untried":
                self._open(db, parent)
            key = db.execute(
                "INSERT INTO branches (parent_id, title, short_summary, created_at,"
                " updated_at, created_by_agent, created_in_session)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (parent, _title(title), _one_line(short_summary), now, now,
                 session.agent, session_id),
            ).lastrowid
            self._move(db, session_id, key)
            return self._get(db, key)

    def switch_branch(self, session_id: str, branch_id: str) -> Branch:
        key = _key(branch_id)
        with self._write() as db:
            self._seen(db, session_id)
            self._get(db, key)
            self._open(db, key)
            self._move(db, session_id, key)
            return self._get(db, key)

    def offer_options(
        self,
        session_id: str,
        question: str,
        options: list[str],
        parent_id: str | None = None,
    ) -> tuple[Branch, list[Branch]]:
        """Record a question and the options offered for it, as untried children.
        The same question under the same parent is reused; options it has are skipped."""
        title = _title(question)
        names = [_one_line(o) for o in options]
        if not 2 <= len(names) <= MAX_OPTIONS or not all(names):
            raise OffstemError(f"Offer between 2 and {MAX_OPTIONS} options, each with a name.")
        with self._write() as db:
            session = self._seen(db, session_id)
            parent = _key(parent_id or session.current_branch_id)
            above = self._get(db, parent)
            if parent_id is None and above.kind == "question" and above.parent_id:
                # Sitting at a question, before any option was chosen: a new question
                # is a follow-up beside it, not one of its options.
                parent, above = _key(above.parent_id), self._get(db, _key(above.parent_id))
            if above.status == "untried":
                self._open(db, parent)  # offering options inside it means exploring it
            now = _now()
            existing = next(
                (b for b in self._children(db, parent)
                 if b.kind == "question" and b.status in ("open", "parked")
                 and _same(b.title, title)),
                None,
            )
            if existing:
                key = _key(existing.id)
                self._open(db, key)
            else:
                key = db.execute(
                    "INSERT INTO branches (parent_id, title, kind, created_at, updated_at,"
                    " created_by_agent, created_in_session) VALUES (?, ?, 'question', ?, ?, ?, ?)",
                    (parent, title, now, now, session.agent, session_id),
                ).lastrowid
            have = [b.title for b in self._children(db, key)]
            for name in names:
                if not any(_same(name, h) for h in have):
                    have.append(name)
                    db.execute(
                        "INSERT INTO branches (parent_id, title, status, created_at,"
                        " updated_at, created_by_agent, created_in_session)"
                        " VALUES (?, ?, 'untried', ?, ?, ?, ?)",
                        (key, name, now, now, session.agent, session_id),
                    )
            self._move(db, session_id, key)
            return self._get(db, key), self._children(db, key)

    def close_branch(
        self,
        session_id: str,
        summary: str,
        conclusion: str,
        status: Status,
        branch_id: str | None = None,
    ) -> Branch:
        if _check_status(status) not in ("concluded", "parked"):
            raise OffstemError("Close a branch as concluded or parked.")
        if branch_id is None:
            self._check_still_there(session_id)
        with self._write() as db:
            session = self._seen(db, session_id)
            branch = self._get(db, _key(branch_id or session.current_branch_id))
            if branch.parent_id is None:
                raise OffstemError("The project's root branch can't be closed.")
            db.execute(
                "UPDATE branches SET summary = ?, conclusion = ?, status = ?,"
                " updated_at = ? WHERE id = ?",
                (summary.strip(), conclusion.strip(), status, _now(), _key(branch.id)),
            )
            if session.current_branch_id == branch.id:
                self._move(db, session_id, _key(branch.parent_id))
            return self._get(db, _key(branch.id))

    def add_note(
        self, session_id: str, text: str, branch_id: str | None = None
    ) -> Note:
        if not text.strip():
            raise OffstemError("A note can't be empty.")
        if branch_id is None:
            self._check_still_there(session_id)
        with self._write() as db:
            if session_id == MAP_SESSION:
                if branch_id is None:
                    raise OffstemError("Choose a branch for the note.")
                agent = "you"
            else:
                session = self._seen(db, session_id)
                agent, branch_id = session.agent, branch_id or session.current_branch_id
            key = _key(branch_id)
            self._get(db, key)
            now = _now()
            note_id = db.execute(
                "INSERT INTO notes (branch_id, text, created_at, agent, session)"
                " VALUES (?, ?, ?, ?, ?)",
                (key, text.strip(), now, agent, session_id),
            ).lastrowid
            db.execute("UPDATE branches SET updated_at = ? WHERE id = ?", (now, key))
            return _note(
                db.execute("SELECT * FROM notes WHERE id = ?", (note_id,)).fetchone()
            )

    # --- reading ---

    def _branches(self, where: str = "", args: tuple = ()) -> list[Branch]:
        with self._read() as db:
            return [_branch(r) for r in db.execute(f"SELECT * FROM branches {where}", args)]

    def current_branch(self, session_id: str) -> Branch:
        with self._read() as db:
            return self._get(db, _key(self._get_session(db, session_id).current_branch_id))

    def get_branch(self, branch_id: str) -> Branch:
        key = _key(branch_id)
        with self._read() as db:
            return self._get(db, key)

    def children(self, branch_id: str) -> list[Branch]:
        return self._branches("WHERE parent_id = ? ORDER BY id", (_key(branch_id),))

    def notes(self, branch_id: str) -> list[Note]:
        with self._read() as db:
            rows = db.execute(
                "SELECT * FROM notes WHERE branch_id = ? ORDER BY id DESC",
                (_key(branch_id),),
            )
            return [_note(r) for r in rows]

    def unfinished(self) -> list[Branch]:
        return self._branches(
            "WHERE id != 0 AND status IN ('open', 'parked') ORDER BY updated_at DESC, id DESC"
        )

    def path(self, branch_id: str) -> list[Branch]:
        """The branches between the project root and this one, top first."""
        with self._read() as db:
            branch, above = self._get(db, _key(branch_id)), []
            while branch.parent_id is not None:
                branch = self._get(db, _key(branch.parent_id))
                above.append(branch)
        return [b for b in reversed(above) if b.parent_id is not None]

    def unfinished_questions(self, limit: int = 10) -> list[tuple[Branch, list[Branch]]]:
        """Open or parked questions that still have untried options, newest first."""
        if not self._has_kind():  # an older database, only peeked at
            return []
        questions = self._branches(
            "WHERE kind = 'question' AND status IN ('open', 'parked')"
            " AND id IN (SELECT parent_id FROM branches WHERE status = 'untried')"
            " ORDER BY updated_at DESC, id DESC LIMIT ?",
            (limit,),
        )
        return [
            (q, [b for b in self.children(q.id) if b.status == "untried"]) for q in questions
        ]

    def _has_kind(self) -> bool:
        with self._read() as db:
            return any(row[1] == "kind" for row in db.execute("PRAGMA table_info(branches)"))

    def all_branches(self) -> list[Branch]:
        return self._branches("ORDER BY id")

    def find(self, query: str, limit: int = 10) -> list[Branch]:
        words = set(query.casefold().split())
        with self._read() as db:
            rows = db.execute(
                "SELECT b.*, (SELECT group_concat(text, ' ') FROM notes"
                " WHERE branch_id = b.id) AS note_text FROM branches b"
                " WHERE b.id != 0 ORDER BY updated_at DESC, id DESC"
            ).fetchall()
        scored = []
        for row in rows:
            fields = dict(row)
            note_text = fields.pop("note_text") or ""
            text = " ".join(
                [*(fields[f] for f in EDITABLE if f != "status"), note_text]
            ).casefold()
            score = sum(word in text for word in words)
            if score:
                scored.append((score, _branch(fields)))
        scored.sort(key=lambda pair: pair[0], reverse=True)  # stable: keeps recency
        return [branch for _, branch in scored[:limit]]

    def last_activity(self) -> str:
        """When an agent last did anything here. The map only looking doesn't count."""
        with self._read() as db:
            row = db.execute(
                "SELECT MAX(t) FROM ("
                " SELECT MAX(updated_at) AS t FROM branches"
                " UNION ALL SELECT MAX(created_at) FROM notes"
                " UNION ALL SELECT MAX(last_seen_at) FROM sessions WHERE id != ?)",
                (MAP_SESSION,),
            ).fetchone()
        return row[0] or ""

    def active_branch_id(self) -> str:
        with self._read() as db:
            row = db.execute(
                "SELECT current_branch_id FROM sessions"
                " ORDER BY last_seen_at DESC, rowid DESC LIMIT 1"
            ).fetchone()
        return ROOT_ID if row is None else f"b{row[0]}"

    # --- what the map edits ---

    def update_branch(self, branch_id: str, **changes: str) -> Branch:
        key = _key(branch_id)
        unknown = set(changes) - set(EDITABLE)
        if unknown:
            raise OffstemError(f"Can't change {', '.join(sorted(unknown))}.")
        clean = {
            "title": _title,
            "short_summary": _one_line,
            "status": _check_status,
            "summary": str.strip,
            "conclusion": str.strip,
        }
        values = {name: clean[name](value) for name, value in changes.items()}
        if key == 0 and values.get("status", "open") != "open":
            raise OffstemError("The project's root branch always stays open.")
        with self._write() as db:
            branch = self._get(db, key)
            if values.get("status") == "untried" and branch.status != "untried":
                parent = branch.parent_id and self._get(db, _key(branch.parent_id))
                if not parent or parent.kind != "question":
                    raise OffstemError("Only an option offered for a question can be untried.")
                if self._children(db, key):
                    raise OffstemError("It has branches under it, so it has been tried.")
            if values:
                assignments = ", ".join(f"{name} = ?" for name in values)
                db.execute(
                    f"UPDATE branches SET {assignments}, updated_at = ? WHERE id = ?",
                    (*values.values(), _now(), key),
                )
            return self._get(db, key)

    def delete_note(self, note_id: int) -> None:
        with self._write() as db:
            row = db.execute(
                "DELETE FROM notes WHERE id = ? RETURNING branch_id", (note_id,)
            ).fetchone()
            if row:
                db.execute(
                    "UPDATE branches SET updated_at = ? WHERE id = ?", (_now(), row[0])
                )

    def delete_branch(self, branch_id: str) -> None:
        key = _key(branch_id)
        with self._write() as db:
            branch = self._get(db, key)
            if branch.parent_id is None:
                raise OffstemError("The project's root branch can't be deleted.")
            db.execute(
                "WITH RECURSIVE gone(id) AS (SELECT ? UNION ALL"
                " SELECT b.id FROM branches b JOIN gone ON b.parent_id = gone.id)"
                " UPDATE sessions SET deleted_branch ="
                " (SELECT title FROM branches WHERE id = current_branch_id),"
                " current_branch_id = ? WHERE current_branch_id IN gone",
                (key, _key(branch.parent_id)),
            )
            db.execute("DELETE FROM branches WHERE id = ?", (key,))
