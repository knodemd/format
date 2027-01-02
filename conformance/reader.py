#!/usr/bin/env python3
"""An example adapter: a reader of .knode spaces in Python, written from the specification.

    python3 conformance/run.py -- python3 conformance/reader.py

It opens spaces, brings them up to date, reads them and searches them by words. It does not write
notes, read Markdown or search by meaning: the runner skips the cases that need it. Start from it
to make an adapter for another implementation.
"""

import hashlib
import json
import posixpath
import re
import sqlite3
import sys
import unicodedata
from pathlib import Path

MIGRATIONS = sorted(
    (Path(__file__).resolve().parent / "migrations").glob("*.sql"), key=lambda f: int(f.stem)
)
BUILT_IN = {
    "mentions": ("mentions", "mentioned in"),
    "related": ("related to", "related to"),
    "part-of": ("part of", "has part"),
    "derived-from": ("derived from", "source of"),
    "answers": ("answers", "answered by"),
    "contradicts": ("contradicts", "contradicted by"),
}


def title_key(title):
    """How links compare a title (7.2)."""
    return unicodedata.normalize("NFC", " ".join(title.split()).lower())


def path_keys(path):
    """What a link that waits for a file may say (7.3)."""
    parts = title_key(path).lstrip("./").removesuffix(".md").split("/")
    ends = ["/".join(parts[n:]) for n in range(len(parts) - 1)]
    return [start + end + md for end in ends for start in ("", "/", "./") for md in ("", ".md")]


def pattern_regex(pattern):
    """A pattern of a folder's rules (15.4)."""
    found = ""
    parts = pattern.split("/")
    for n, part in enumerate(parts):
        last = n == len(parts) - 1
        if part == "**":
            # Any number of folders, none included: at the end, the slash before them goes too.
            found = found.removesuffix("/") + "(/.*)?" if last and n else found + "(.*/)?"
        else:
            found += "".join({"*": "[^/]*", "?": "[^/]"}.get(c, re.escape(c)) for c in part)
            found += "" if last else "/"
    return re.compile(found, re.S)


class Refused(Exception):
    """Its text is the code of the error."""


class Reader:
    db = None

    def record_path(self, home, path, **_):
        """How a path is recorded (15.3). No space is open."""
        path = unicodedata.normalize("NFC", posixpath.normpath(path))
        if path == home:
            return {"path": "~"}
        return {"path": "~" + path[len(home) :] if path.startswith(home + "/") else path}

    def matches(self, pattern, paths, **_):
        regex = pattern_regex(pattern)
        return {"matches": [path for path in paths if regex.fullmatch(path)]}

    def open(self, path, **more):
        if "in" in more:
            raise Refused("unsupported")  # One space at a time.
        package = Path(path)
        if not (package / "manifest.json").is_file() or not (package / "knode.db").is_file():
            raise Refused("not-a-space")
        try:
            manifest = json.loads((package / "manifest.json").read_text(encoding="utf-8"))
        except ValueError:
            raise Refused("invalid-manifest") from None
        if not isinstance(manifest, dict) or not isinstance(manifest.get("format"), int):
            raise Refused("invalid-manifest")
        if manifest["format"] != 0:
            raise Refused("unsupported-format")
        if not all(isinstance(manifest.get(key), str) for key in ("id", "name", "created_at")):
            raise Refused("invalid-manifest")
        self.package = package
        self.db = sqlite3.connect(package / "knode.db", isolation_level=None)
        self.db.row_factory = sqlite3.Row
        try:
            version = self.value("PRAGMA user_version")
        except sqlite3.DatabaseError:
            raise Refused("invalid-database") from None
        if version > len(MIGRATIONS):
            raise Refused("unsupported-schema")
        # A database without tables is no space. Nothing was written until here (section 13).
        id = version and self.value("SELECT value FROM settings WHERE key = 'space.id'")
        if not id or id.upper() != manifest["id"].upper():
            raise Refused("id-mismatch")
        self.db.execute("PRAGMA journal_mode = WAL")
        self.db.execute("PRAGMA foreign_keys = ON")
        for number, file in enumerate(MIGRATIONS[version:], version + 1):
            sql = file.read_text(encoding="utf-8")
            self.db.executescript(f"BEGIN;\n{sql}")
            if number == 7:
                self.title_keys()
            self.db.execute(f"PRAGMA user_version = {number}")
            self.db.execute("COMMIT")
        return {"id": manifest["id"], "name": manifest["name"]}

    def title_keys(self):
        """Migration 7. This reader does not read Markdown, so it leaves out what is a SHOULD."""
        for row in self.rows("SELECT seq, title FROM nodes"):
            self.db.execute(
                "UPDATE nodes SET title_key = ? WHERE seq = ?", [title_key(row["title"]), row["seq"]]
            )
        answers = {}
        sql = "SELECT n.id, p.value FROM nodes n JOIN properties p ON p.node_id = n.id"
        for row in self.rows(f"{sql} WHERE p.key = 'markdown.path' ORDER BY n.seq DESC"):
            answers |= {key: row["id"] for key in path_keys(row["value"])}
        # By title before by path, a project before a note, and then the oldest (7.2).
        order = "ORDER BY kind = 'project', seq DESC"
        answers |= {row["title_key"]: row["id"] for row in self.rows(f"SELECT * FROM nodes {order}")}
        waiting = self.rows("SELECT source_id, target FROM unresolved_links")
        self.db.execute("DELETE FROM unresolved_links")
        for row in waiting:
            source, key = row["source_id"], title_key(row["target"])
            if key in answers:
                self.db.execute(
                    "INSERT OR IGNORE INTO links (source_id, kind, target_id, created_at, created_by)"
                    " SELECT id, 'mentions', ?, updated_at, updated_by FROM nodes WHERE id = ?",
                    [answers[key], source],
                )
            else:
                self.db.execute(
                    "INSERT OR IGNORE INTO unresolved_links (source_id, target_key, target)"
                    " VALUES (?, ?, ?)",
                    [source, key, row["target"]],
                )

    def rows(self, sql, *values):
        return [dict(row) for row in self.db.execute(sql, values)]

    def value(self, sql, *values):
        row = self.db.execute(sql, values).fetchone()
        return row[0] if row else None

    def who(self, id):
        return self.rows("SELECT actor_kind AS kind, actor, session, source FROM provenance WHERE id = ?", id)[0]

    def node(self, id, **_):
        found = self.rows(
            "SELECT id, kind, title, body, created_at, updated_at, created_by, updated_by"
            " FROM nodes WHERE id = ?",
            id.upper(),
        )
        if not found:
            raise Refused("not-found")
        node = found[0]
        id = node["id"]
        node["created_by"] = self.who(node["created_by"])
        node["updated_by"] = self.who(node["updated_by"])
        node["tags"] = [
            row["tag"] for row in self.rows("SELECT tag FROM tags WHERE node_id = ? ORDER BY tag", id)
        ]
        properties = self.rows("SELECT key, value FROM properties WHERE node_id = ?", id)
        node["properties"] = {row["key"]: row["value"] for row in properties}
        node["attachments"] = self.rows(
            "SELECT a.name, a.hash, b.size, b.media_type FROM attachments a"
            " JOIN blobs b ON b.hash = a.hash WHERE a.node_id = ? ORDER BY a.name",
            id,
        )
        return node

    def links(self, id, **_):
        labels = dict(BUILT_IN)
        for row in self.rows("SELECT * FROM link_kinds"):
            inverse = row["label"] if row["direction"] == "symmetric" else row["inverse_label"]
            labels.setdefault(row["kind"], (row["label"], inverse))
        found = []
        for column, other, outgoing in (("target_id", "source_id", 0), ("source_id", "target_id", 1)):
            for row in self.rows(f"SELECT kind, {other} AS node FROM links WHERE {column} = ?", id):
                if row["node"] == id and not outgoing:
                    continue
                label = labels.get(row["kind"], (row["kind"], row["kind"]))[1 - outgoing]
                found.append(row | {"outgoing": bool(outgoing), "label": label})
        found.sort(key=lambda link: (link["kind"], link["node"], link["outgoing"]))
        return {"links": found}

    def unresolved(self, id, **_):
        rows = self.rows(
            "SELECT target FROM unresolved_links WHERE source_id = ? ORDER BY target_key", id
        )
        return {"targets": [row["target"] for row in rows]}

    def history(self, id, **_):
        versions = self.rows("SELECT * FROM history WHERE node_id = ? ORDER BY seq", id)
        for version in versions:
            version["by"] = self.who(version.pop("changed_by"))
            version["change"] = version.pop("change_id")
            version["tags"] = json.loads(version["tags"])
        return {"versions": versions}

    def changes(self, subject, **_):
        changes = self.rows("SELECT * FROM changes WHERE subject = ? ORDER BY id", subject)
        for change in changes:
            change["by"] = self.who(change.pop("changed_by"))
            change["detail"] = json.loads(change["detail"])
        return {"changes": changes}

    def settings(self, **_):
        rows = self.rows("SELECT key, value FROM settings")
        return {"settings": {row["key"]: row["value"] for row in rows}}

    def folders(self, **_):
        folders = self.rows("SELECT id, kind, path, capture, rules FROM folders ORDER BY id")
        return {"folders": [row | {"rules": json.loads(row["rules"])} for row in folders]}

    def agents(self, **_):
        agents = self.rows(
            "SELECT id, name, kind, coalesce(level, 'none') AS level"
            " FROM agents LEFT JOIN grants ON agent_id = id ORDER BY id"
        )
        for agent in agents:
            keys = self.rows(
                "SELECT fingerprint, revoked_at IS NULL AS valid FROM agent_keys"
                " WHERE agent_id = ? ORDER BY fingerprint",
                agent["id"],
            )
            agent["keys"] = [key | {"valid": bool(key["valid"])} for key in keys]
        return {"agents": agents}

    def link_kinds(self, **_):
        return {"kinds": self.rows("SELECT * FROM link_kinds ORDER BY kind")}

    def views(self, **_):
        views = self.rows(
            "SELECT id, kind, name, node_id AS node, settings FROM views"
            " WHERE kind IN ('graph', 'canvas') ORDER BY id"
        )
        for view in views:
            view["settings"] = json.loads(view["settings"])
            view["positions"] = self.rows(
                "SELECT node_id AS node, x, y, width, height, z, display, group_id AS \"group\""
                " FROM positions WHERE view_id = ? AND node_id IN (SELECT id FROM nodes)"
                " ORDER BY node_id",
                view["id"],
            )
            view["groups"] = self.rows(
                "SELECT id, label, x, y, width, height, display FROM view_groups"
                " WHERE view_id = ? ORDER BY id",
                view["id"],
            )
        return {"views": views}

    def blob(self, hash, **_):
        file = self.package / "blobs" / hash[:2] / hash[2:]
        if not file.is_file():
            raise Refused("not-found")
        data = file.read_bytes()
        if hashlib.sha256(data).hexdigest() != hash:
            raise Refused("invalid")
        return {"text": data.decode()}

    def search(self, query, mode="words", limit=20, **_):
        if mode != "words":
            raise Refused("unsupported")
        words = [word.replace('"', "") for word in query.split()]
        words = [f'"{word}"' for word in words if re.search(r"\w", word)]
        if not words:
            return {"nodes": []}
        if not query[-1:].isspace():
            words[-1] += "*"
        rows = self.rows(
            "SELECT id FROM (SELECT rowid AS seq, rank AS place FROM nodes_fts"
            " WHERE nodes_fts MATCH ? ORDER BY rank LIMIT ?) JOIN nodes USING (seq) ORDER BY place",
            " ".join(words),
            limit,
        )
        return {"nodes": [row["id"] for row in rows]}


def main():
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    reader = Reader()
    for line in sys.stdin:
        request = json.loads(line)
        operation = request.pop("op").replace("-", "_")
        try:
            supported = operation in vars(Reader) and operation not in ("rows", "value", "who")
            answer = getattr(reader, operation)(**request) if supported else {"error": "unsupported"}
        except Refused as error:
            answer = {"error": str(error)}
        print(json.dumps(answer, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
