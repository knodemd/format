#!/usr/bin/env python3
"""Makes the spaces of the conformance suite, from the specification alone.

    python3 conformance/generate.py           write migrations/, schema.json and spaces/
    python3 conformance/generate.py --check   fail if they are not what this script makes

The SQL comes from the appendix of spec/knode-0.md, and no Knode code runs here (only the two
spaces copied from examples/, with vectors and Loro documents, were written by Knode), so the suite
checks the reference implementation as it checks any other. Ids and times are fixed: running it
again makes the same spaces. The bytes of a database depend on the version of SQLite, so --check
compares what is in them.
"""

import hashlib
import json
import re
import shutil
import sqlite3
import sys
import tempfile
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
SPEC = HERE.parent / "spec" / "knode-0.md"
T0 = 1793000000000  # 2026-10-26T07:33:20.000Z
SPACE_ID = "01M5TZQ9000000000000000000"
CREATED_AT = "2026-10-26T07:33:20.000Z"


def ulid(n):
    """A fixed, readable id: `01M5TZQ900` and the number."""
    return f"01M5TZQ900{n:016d}"


PLAN, ROADMAP, TALK, GARDEN, BOARD, GUIDE, OLD = (ulid(n) for n in range(1, 8))
F_PROJECT, F_NOTES, F_AGENT = ulid(21), ulid(22), ulid(23)
CLAUDE, CODEX = ulid(31), ulid(32)
V_GRAPH, V_CANVAS, GROUP = ulid(41), ulid(42), ulid(43)
BEDS = b'<svg xmlns="http://www.w3.org/2000/svg" width="8" height="8"/>\n'
ORIGINAL = b"The original of a file the person chose not to keep.\n"

ADA = ("person", "Ada", "", "")
AGENT = ("agent", "claude-code", "session-1", "~/Developer/garden")
KNODE = ("system", "knode", "", "")


def migrations():
    """The SQL of each migration, from the appendix of the specification."""
    appendix = SPEC.read_text(encoding="utf-8").split("## Appendix: the schema", 1)[1]
    found = re.findall(r"Migration (\d+):\s*```sql\n(.*?)```", appendix, re.S)
    if [int(n) for n, _ in found] != list(range(1, len(found) + 1)):
        raise SystemExit("the migrations of the appendix are not numbered from 1")
    return [sql.strip() + "\n" for _, sql in found]


MIGRATIONS = migrations()
SCHEMA = len(MIGRATIONS)


def title_key(title, schema=SCHEMA):
    """How links compare a title (7.2): in NFC from schema version 7."""
    key = " ".join(title.split()).lower()
    return unicodedata.normalize("NFC", key) if schema >= 7 else key


def json_text(value, indent=None):
    return json.dumps(value, ensure_ascii=False, indent=indent)


def sha(data):
    return hashlib.sha256(data).hexdigest()


class Space:
    """Writes one package at a schema version, row by row, as the specification says."""

    def __init__(self, root, name, schema=SCHEMA, manifest=None):
        self.path = root / f"{name}.knode"
        self.path.mkdir(parents=True)
        self.schema = schema
        self.now = T0
        self.manifest(manifest or {})
        self.db = sqlite3.connect(self.path / "knode.db", isolation_level=None)
        self.db.execute("PRAGMA page_size = 1024")
        self.db.execute("PRAGMA journal_mode = WAL")
        self.db.execute("PRAGMA foreign_keys = ON")
        for number, sql in enumerate(MIGRATIONS[:schema], 1):
            self.db.executescript(sql)
            self.db.execute(f"PRAGMA user_version = {number}")
        self.insert("settings", key="space.id", value=SPACE_ID)

    def manifest(self, changes):
        fields = {
            "format": 0,
            "id": SPACE_ID,
            "name": "Garden",
            "created_at": CREATED_AT,
            "generator": "conformance 1",
        } | changes
        fields = {key: value for key, value in fields.items() if value is not None}
        (self.path / "manifest.json").write_text(json_text(fields, 2) + "\n", encoding="utf-8")

    def insert(self, table, **row):
        marks = ", ".join("?" * len(row))
        sql = f"INSERT INTO {table} ({', '.join(row)}) VALUES ({marks})"
        return self.db.execute(sql, list(row.values())).lastrowid

    def by(self, who):
        where = "actor_kind = ? AND actor = ? AND session = ? AND source = ?"
        row = self.db.execute(f"SELECT id FROM provenance WHERE {where}", who).fetchone()
        if row:
            return row[0]
        return self.insert(
            "provenance", actor_kind=who[0], actor=who[1], session=who[2], source=who[3]
        )

    def change(self, who, action, subject="", detail=None):
        """Time moves one second with every change. Before schema version 3 none is written."""
        self.now += 1000
        if self.schema < 3:
            return None
        return self.insert(
            "changes",
            changed_at=self.now,
            changed_by=self.by(who),
            action=action,
            subject=subject,
            detail=json_text(detail or {}),
        )

    def record(self, node, op, who, change):
        kind, title, body = self.db.execute(
            "SELECT kind, title, body FROM nodes WHERE id = ?", [node]
        ).fetchone()
        tags = self.db.execute("SELECT tag FROM tags WHERE node_id = ? ORDER BY tag", [node])
        row = dict(
            node_id=node,
            op=op,
            changed_at=self.now,
            changed_by=self.by(who),
            kind=kind,
            title=title,
            body=body,
            tags=json_text([tag for (tag,) in tags]),
        )
        if change:
            row["change_id"] = change
        self.insert("history", **row)

    def node(self, id, title, body, plain, who=ADA, kind="note", tags=(), properties=None):
        change = self.change(who, "node.create", id)
        by = self.by(who)
        self.insert(
            "nodes",
            id=id,
            kind=kind,
            title=title,
            title_key=title_key(title, self.schema),
            body=body,
            plain=plain,
            created_at=self.now,
            updated_at=self.now,
            created_by=by,
            updated_by=by,
        )
        for tag in tags:
            self.insert("tags", node_id=id, tag=tag)
        if self.schema >= 2:
            for key, value in (properties or {}).items():
                self.insert(
                    "properties",
                    node_id=id,
                    key=key,
                    value=value,
                    updated_at=self.now,
                    updated_by=by,
                )
        self.record(id, "create", who, change)

    def mentions(self, source, target, who=ADA):
        self.insert(
            "links",
            source_id=source,
            kind="mentions",
            target_id=target,
            created_at=self.now,
            created_by=self.by(who),
        )

    def link(self, source, kind, target, who=ADA):
        change = self.change(who, "link.create", source)
        self.insert(
            "links",
            source_id=source,
            kind=kind,
            target_id=target,
            created_at=self.now,
            created_by=self.by(who),
        )
        if change:
            self.insert(
                "link_history",
                change_id=change,
                op="create",
                source_id=source,
                kind=kind,
                target_id=target,
            )

    def setting(self, key, value):
        self.change(ADA, "settings.set", key, {"value": value})
        self.insert("settings", key=key, value=value)

    def stamps(self, updated=True):
        row = dict(created_at=self.now, created_by=self.by(ADA))
        if updated:
            row |= dict(updated_at=self.now, updated_by=self.by(ADA))
        return row

    def folder(self, id, kind, path, capture="on", rules=None):
        self.change(ADA, "folder.set", id)
        self.insert(
            "folders",
            id=id,
            kind=kind,
            path=path,
            capture=capture,
            rules=json_text(rules or {}),
            **self.stamps(),
        )

    def blob(self, data, media_type):
        hash = sha(data)
        file = self.path / "blobs" / hash[:2] / hash[2:]
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(data)
        self.insert(
            "blobs", hash=hash, size=len(data), media_type=media_type, **self.stamps(updated=False)
        )
        return hash

    def close(self):
        problems = self.db.execute("PRAGMA foreign_key_check").fetchall()
        if problems:
            raise SystemExit(f"{self.path.name}: broken references {problems}")
        self.db.execute("VACUUM")
        self.db.close()


def fill(space):
    """The same small garden at every schema version, with what that version can hold."""
    v = space.schema
    space.node(
        PLAN,
        "Plan",
        "# Plan\n\nShip **v0.1**, see [[Roadmap|the roadmap]] and [[Frost dates]].\n\n"
        "- [x] Café order\n",
        "Plan\nShip v0.1, see the roadmap and Frost dates.\nCafé order",
        tags=["garden", "spring"],
    )
    space.insert(
        "unresolved_links", source_id=PLAN, target_key="frost dates", target="Frost dates"
    )
    space.insert("unresolved_links", source_id=PLAN, target_key="roadmap", target="Roadmap")
    space.node(ROADMAP, "Roadmap", "Dig the beds.", "Dig the beds.", who=AGENT, kind="decision")
    space.db.execute("DELETE FROM unresolved_links WHERE target_key = 'roadmap'")
    space.mentions(PLAN, ROADMAP, AGENT)
    change = space.change(ADA, "node.update", ROADMAP)
    space.db.execute(
        "UPDATE nodes SET body = ?, plain = ?, updated_at = ?, updated_by = ? WHERE id = ?",
        ["Water the beds. See [[Plan]].", "Water the beds. See Plan.", space.now, space.by(ADA)]
        + [ROADMAP],
    )
    space.mentions(ROADMAP, PLAN)
    space.record(ROADMAP, "update", ADA, change)
    space.node(
        TALK,
        "Choosing a database",
        "**Ada:** Which database?\n\n**Claude:** SQLite.",
        "Ada: Which database?\nClaude: SQLite.",
        who=AGENT,
        kind="conversation",
        properties={
            "conversation.agent": "claude-code",
            "conversation.session": "session-1",
            "conversation.started_at": "2026-10-26T07:33:20.000Z",
        },
    )
    space.node(GARDEN, "Garden", "", "", kind="project")
    space.node(
        GUIDE,
        "How we ship",
        "Steps, in order.",
        "Steps, in order.",
        kind="source",
        properties={"markdown.path": "Projects/DEPLOY.md"},
    )
    space.link(PLAN, "part-of", GARDEN)
    space.link(ROADMAP, "derived-from", TALK, AGENT)
    space.node(
        OLD,
        "Old idea",
        "Grow bananas.",
        "Grow bananas.",
        kind="idea",
        tags=["fruit"],
        properties={"mood": "hopeful"},
    )
    change = space.change(ADA, "node.delete", OLD, {"properties": {OLD: {"mood": "hopeful"}}})
    space.record(OLD, "delete", ADA, change)
    space.db.execute("DELETE FROM nodes WHERE id = ?", [OLD])
    if v >= 3:
        fill_3(space)
    if v >= 4:
        fill_4(space)
    if v >= 6:
        fill_6(space)


def fill_3(space):
    space.setting("space.icon", "🌱")
    space.setting(
        "source.whatsapp-mac",
        json_text({"on": True, "history": "from-today", "connected_at": T0, "since": T0}),
    )
    space.folder(F_PROJECT, "project", "~/Developer/garden", rules={"project": GARDEN})
    space.folder(F_NOTES, "notes", "/Volumes/Work/notes", "off", {"exclude": ["drafts/**"]})
    space.folder(F_AGENT, "agent", "~/.codex/sessions", rules={"agent": "codex"})
    for id, name, level, keys in (
        (CLAUDE, "claude-code", "write", ("1", "2")),
        (CODEX, "codex", "none", ("3",)),
    ):
        space.change(ADA, "agent.add", id)
        space.insert("agents", id=id, name=name, kind=name, **space.stamps(updated=False))
        for digit in keys:
            fingerprint = "sha256:" + digit * 64
            space.change(ADA, "agent.key.add", fingerprint)
            space.insert(
                "agent_keys", fingerprint=fingerprint, agent_id=id, **space.stamps(updated=False)
            )
        space.change(ADA, "grant.set", id, {"level": level})
        space.insert(
            "grants", agent_id=id, level=level, updated_at=space.now, updated_by=space.by(ADA)
        )
    revoked = "sha256:" + "2" * 64
    space.change(ADA, "agent.key.revoke", revoked)
    space.db.execute(
        "UPDATE agent_keys SET revoked_at = ?, revoked_by = ? WHERE fingerprint = ?",
        [space.now, space.by(ADA), revoked],
    )


def fill_4(space):
    kind = dict(
        label="depends on",
        inverse_label="needed by",
        direction="directed",
        description="The source needs the target first.",
    )
    space.change(ADA, "link_kind.set", "depends-on", kind)
    space.insert("link_kinds", kind="depends-on", **kind, **space.stamps())
    space.link(ROADMAP, "depends-on", GUIDE)

    space.change(ADA, "view.set", V_GRAPH, {"name": "Decisions", "filter": {"tags": ["garden"]}})
    settings = {"viewport": {"x": 0, "y": 10, "zoom": 1.5}, "filter": {"tags": ["garden"]}}
    space.insert(
        "views",
        id=V_GRAPH,
        kind="graph",
        name="Decisions",
        settings=json_text(settings),
        **space.stamps(),
    )
    space.node(BOARD, "Board", "![[beds.svg]]", "beds.svg", kind="canvas")
    space.insert("views", id=V_CANVAS, kind="canvas", node_id=BOARD, **space.stamps())
    placed = dict(updated_at=space.now, updated_by=space.by(ADA))
    space.insert(
        "view_groups",
        id=GROUP,
        view_id=V_CANVAS,
        label="Spring",
        x=0.0,
        y=0.0,
        width=400.0,
        height=300.0,
        **placed,
    )
    space.insert("positions", view_id=V_GRAPH, node_id=PLAN, x=1.5, y=-2.0, **placed)
    boxed = dict(width=200.0, height=120.0, z=2, display="collapsed", group_id=GROUP)
    space.insert("positions", view_id=V_CANVAS, node_id=PLAN, x=10.0, y=20.0, **boxed, **placed)
    space.insert("positions", view_id=V_CANVAS, node_id=OLD, x=90.0, y=20.0, **placed)

    hash = sha(BEDS)
    space.change(ADA, "attachment.add", BOARD, {"name": "beds.svg", "hash": hash})
    space.blob(BEDS, "image/svg+xml")
    space.insert(
        "attachments", node_id=BOARD, name="beds.svg", hash=hash, **space.stamps(updated=False)
    )
    original = space.blob(ORIGINAL, "text/plain")
    waiting = dict(name="beds.txt", hash=original, size=len(ORIGINAL), at=space.now)
    space.insert("settings", key=f"media.discarded.{BOARD}", value=json_text([waiting]))


def fill_6(space):
    """What stopping sync leaves of a node, and something of another one that has to stay."""
    space.insert("sync_devices", id=1, device="ada/mac", applied=2)
    named = dict(clock=1, device=1)
    for id, title in ((ROADMAP, "Roadmap"), (GUIDE, "How we ship")):
        space.insert(
            "sync_fields",
            entity="node",
            id=id,
            field="title",
            value=json_text({"v": title, "at": T0}),
            **named,
        )
        space.insert(
            "sync_members", entity="node", id=id, member="tag:beds", device=1, added=1, removed=0
        )
        for table in ("sync_docs", "sync_left"):
            space.insert(table, node_id=id, edited=1, doc=b"not a document", **named)
        space.insert(
            "sync_unnamed",
            node_id=id,
            clock=1,
            device="ada/mac",
            ends=b"not an end",
            doc=b"not a document",
        )
        space.insert(
            "sync_held",
            signer="ada/mac",
            node_id=id,
            clock=1,
            device="ada/mac",
            edited=1,
            data=b"not a change",
            at=T0,
        )


def unknown(space):
    """Everything a reader has to keep although it does not know it."""
    space.node(PLAN, "Recipe", "Bread.", "Bread.", kind="recipe", properties={"x.y": "z"})
    space.node(ROADMAP, "Flour", "White.", "White.")
    space.insert(
        "links",
        source_id=PLAN,
        kind="made-with",
        target_id=ROADMAP,
        created_at=space.now,
        created_by=space.by(ADA),
    )
    space.change(ADA, "recipe.bake", PLAN, {"minutes": 40})
    space.insert("settings", key="later.key", value="kept")
    space.insert("settings", key="capture.enabled", value="perhaps")
    space.folder(F_PROJECT, "music", "~/Music", rules={"later": 1})
    space.insert("views", id=V_GRAPH, kind="timeline", name="Weeks", **space.stamps())
    (space.path / "notes.txt").write_text("Not part of the format.\n", encoding="utf-8")


def accents(space):
    """Titles and links whose `é` and `í` are written in the two ways, which were not the same."""
    space.node(PLAN, "Cafe\u0301", "One.", "One.")
    for id, title, target in (
        (ROADMAP, "Typed", "Caf\u00e9"),
        (TALK, "By path", "Jardi\u0301n/Plan"),
        (GARDEN, "Nobody", "Te\u0301"),
    ):
        space.node(id, title, f"See [[{target}]].", f"See {target}.")
        space.insert("unresolved_links", source_id=id, target_key=target.lower(), target=target)
    path = {"markdown.path": "Jard\u00edn/Plan.md"}
    space.node(GUIDE, "The plan", "Two.", "Two.", properties=path)


def build(root):
    """Writes everything this script owns under `root`."""
    (root / "migrations").mkdir(parents=True)
    for number, sql in enumerate(MIGRATIONS, 1):
        (root / "migrations" / f"{number}.sql").write_text(sql, encoding="utf-8")

    spaces = root / "spaces"
    for version in range(1, SCHEMA + 1):
        space = Space(spaces, f"schema-{version}", version)
        fill(space)
        space.close()
    space = Space(spaces, "unknown", manifest={"later": {"kept": True}})
    unknown(space)
    space.close()
    space = Space(spaces, "accents-6", 6)
    accents(space)
    space.close()
    space = Space(spaces, "lower-case-id", manifest={"id": SPACE_ID.lower()})
    space.close()
    space = Space(spaces, "damaged-blobs")
    space.node(PLAN, "Plan", "Two files.", "Two files.")
    for name, data in (("changed.txt", b"test"), ("missing.txt", b"used")):
        hash = space.blob(data, "text/plain")
        stamps = space.stamps(updated=False)
        space.insert("attachments", node_id=PLAN, name=name, hash=hash, **stamps)
        file = space.path / "blobs" / hash[:2] / hash[2:]
        if name == "changed.txt":
            file.write_bytes(b"best")
        else:
            file.unlink()
            file.parent.rmdir()
    space.close()
    # Vectors and Loro documents need sqlite-vec and Loro: these two come from the examples.
    for name in ("Map", "Editing"):
        made = spaces / f"example-{name.lower()}.knode"
        shutil.copytree(HERE.parent / "examples" / f"{name}.knode", made)

    db = sqlite3.connect(spaces / f"schema-{SCHEMA}.knode" / "knode.db")
    (root / "schema.json").write_text(json_text(describe(db), 1) + "\n", encoding="utf-8")
    db.close()

    invalid = {
        "format-1": {"format": 1},
        "format-missing": {"format": None},
        "id-missing": {"id": None},
        "id-differs": {"id": ulid(99)},
    }
    for name, manifest in invalid.items():
        Space(spaces, f"invalid-{name}", manifest=manifest).close()
    # Of an older schema version: refusing it after migrating it would change it.
    Space(spaces, "invalid-id-differs-old", 5, manifest=invalid["id-differs"]).close()
    space = Space(spaces, "invalid-schema-newer")
    space.db.execute("PRAGMA user_version = 1000000")
    space.close()
    space = Space(spaces, "invalid-manifest-broken")
    space.close()
    (space.path / "manifest.json").write_text('{"format": 0,\n', encoding="utf-8")
    space = Space(spaces, "invalid-manifest-missing")
    space.close()
    (space.path / "manifest.json").unlink()
    space = Space(spaces, "invalid-database-missing")
    space.close()
    (space.path / "knode.db").unlink()
    space = Space(spaces, "invalid-database-broken")
    space.close()
    (space.path / "knode.db").write_text("This is not a database.\n" * 50, encoding="utf-8")


def describe(db):
    """The schema of a database: its version, and the columns of every table and view."""
    names = db.execute(
        "SELECT type, name FROM sqlite_schema WHERE name NOT LIKE 'sqlite_%'"
        " AND name NOT LIKE 'nodes_fts\\__%' ESCAPE '\\' ORDER BY type, name"
    ).fetchall()
    names += [("view", "nodes_fts_content")]
    columns = {}
    for type, name in sorted(set(names)):
        if type in ("table", "view"):
            rows = db.execute(f'SELECT name, type, "notnull", pk FROM pragma_table_info(?)', [name])
            columns[name] = [list(row) for row in rows]
    return {
        "schema": db.execute("PRAGMA user_version").fetchone()[0],
        "columns": columns,
        "indexes": [name for type, name in names if type == "index"],
        "triggers": [name for type, name in names if type == "trigger"],
    }


def contents(root):
    """What a folder holds, with databases as their schema and rows."""
    found = {}
    for file in sorted(root.rglob("*")):
        if not file.is_file() or file.name.endswith(("-wal", "-shm")):
            continue
        data = file.read_bytes()
        copied = any(part.startswith("example-") for part in file.parts)
        if data.startswith(b"SQLite format 3\0") and not copied:
            db = sqlite3.connect(f"file:{file}?immutable=1", uri=True)
            data = "\n".join([str(db.execute("PRAGMA user_version").fetchone()), *db.iterdump()])
            db.close()
        found[str(file.relative_to(root))] = data
    return found


def main():
    with tempfile.TemporaryDirectory() as tmp:
        made = Path(tmp) / "conformance"
        build(made)
        parts = ["migrations", "schema.json", "spaces"]
        if "--check" in sys.argv[1:]:
            new = contents(made)
            old = {
                name: data
                for name, data in contents(HERE).items()
                if Path(name).parts[0] in parts
            }
            wrong = sorted(name for name in new.keys() | old.keys() if new.get(name) != old.get(name))
            if wrong:
                raise SystemExit("run conformance/generate.py; these differ:\n" + "\n".join(wrong))
            print(f"{len(new)} files are up to date")
            return
        for part in parts:
            old = HERE / part
            if old.is_dir():
                shutil.rmtree(old)
            elif old.exists():
                old.unlink()
            shutil.move(made / part, old)
        print(f"written: schema versions 1 to {SCHEMA}")


if __name__ == "__main__":
    main()
