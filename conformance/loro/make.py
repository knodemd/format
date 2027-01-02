#!/usr/bin/env python3
"""Makes the Loro updates of this folder, with Loro's own Python package and no Knode code.

    uv run --with loro==1.21.5 python conformance/loro/make.py

Each is an edit of the shared note of examples/Editing.knode, made on another device from the
version its body holds, without seeing the others. Peer ids are fixed, so the bytes are the same
each time. Run it again only if that example changes.
"""

from pathlib import Path

from loro import ExportMode, LoroDoc

HERE = Path(__file__).resolve().parent
NODE = HERE.parents[1] / "examples/Editing.knode/sync/nodes/01M6CTXZQAJ8KVDMDG30Z3FRGM"
BODY = "Release v0.3 together."


def edit(name, peer, at, text):
    doc = LoroDoc()
    doc.import_((NODE / "snapshot.loro").read_bytes())
    for file in sorted((NODE / "updates").glob("*.loro")):
        doc.import_(file.read_bytes())
    body = doc.get_text("body")
    assert body.to_string() == BODY
    before = doc.oplog_vv
    doc.peer_id = peer
    body.insert(at, text)
    doc.commit()
    (HERE / name).write_bytes(doc.export(ExportMode.Updates(before)))


edit("start.loro", 101, 0, "Draft: ")
edit("end.loro", 102, len(BODY), " Then rest.")
