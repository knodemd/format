# Specification

| Version | Status | Document |
|---|---|---|
| 0 | Draft | [knode-0.md](knode-0.md) |
| Sync 0 | Draft | [sync-0.md](sync-0.md) |

[knode-0.md](knode-0.md) covers the package layout, `manifest.json`, the full `knode.db` schema
(nodes, properties, links, provenance, history, full-text search), identifiers and timestamps,
the Markdown dialect and `[[links]]`, space settings and the folders that feed a space, agents
and their grants, change history and undo, typed links and saved views, semantic and hybrid
search, attachments, concurrent editing with Loro, and how a space migrates from one version to
the next.

[sync-0.md](sync-0.md) covers how devices keep a space the same through something they do not trust:
the state that merges, updates and snapshots, keys and encryption, the log of who is in a space,
invitations, links, and what a carrier sees and can do.

[freeze-1.0.md](freeze-1.0.md) is a proposal: the compatibility rules of version 1.0, how every
earlier version gets there, and the questions still open.

The reference implementation is
[knode-format](https://github.com/knodemd/knode/tree/main/core/crates/knode-format) in Rust.
