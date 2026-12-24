# Conformance suite

Spaces, and what an implementation of the [.knode format](../spec/knode-0.md) must do with them:
read them, write to them, search them and bring them up to date from earlier versions. Everything
is JSON, SQL and SQLite files, so it works from any language. It covers format 0 at schema
version 5.

| Path | What |
|---|---|
| [`cases/`](cases) | The cases: what to ask an implementation, and what must come out |
| [`spaces/`](spaces) | The spaces the cases start from, valid and `invalid-*` |
| [`schema.json`](schema.json) | The tables, columns, indexes and triggers a database must have |
| [`migrations/`](migrations) | The SQL of each migration, one file each, for implementations to use |
| [`run.py`](run.py) | The runner. Python 3.9 or newer, nothing to install |
| [`reader.py`](reader.py) | An example adapter: a reader in Python, written from the specification |
| [`generate.py`](generate.py) | Makes `spaces/`, `schema.json` and `migrations/` from the specification |

The specification says what the format is; the suite checks it. Where they disagree, the
specification is right and the suite has a bug.

## Use it from your language

Write an **adapter**: a small program that reads one JSON request on each line of its standard
input, does it with your implementation, and answers with one line of JSON. Then:

```sh
python3 conformance/run.py -- ./your-adapter
```

```text
{"op": "open", "path": "/tmp/x/schema-5.knode", "by": {...}}
{"id": "01M5TZQ9000000000000000000", "name": "Garden"}
{"op": "node", "id": "01M5TZQ9000000000000000098", "by": {...}}
{"error": "not-found"}
```

- The runner starts the adapter once for each case, on a copy of the space, and closes its input at
  the end.
- `by` is who does it: `kind`, `actor`, `session` and `source` as in
  [5.2](../spec/knode-0.md#52-provenance), with `""` for none. Operations that only read ignore it.
- An answer may have more fields than a case asks for. A write with nothing to say answers `{}`.
- An operation your implementation does not have answers `{"error": "unsupported"}`, and the case is
  skipped. A reader that does not write still proves that it reads. `--all` fails when a case is
  skipped.
- After a write, the runner looks at the files and tables itself, so the answer of an adapter is not
  taken for true. Commit before answering.

Start from [`reader.py`](reader.py). `--only TEXT` runs the cases whose id has that text, `-v`
names every case, and `--known ID` expects a case to fail, until it passes.

### Operations

| Operation | Fields | Answer |
|---|---|---|
| `open`, `create` | `path`; `name` to create | `id`, `name` |
| `node` | `id` | `id`, `kind`, `title`, `body`, `tags`, `created_at`, `updated_at`, `created_by`, `updated_by`, `properties`, `attachments` (each `name`, `hash`, `size`, `media_type`) |
| `links` | `id` | `links`: each `kind`, `node` (the other one), `outgoing`, `label` as read from the node; by kind, node, then backlinks first |
| `unresolved` | `id` | `targets` |
| `history` | `id` | `versions`, oldest first: `seq`, `op`, `changed_at`, `by`, `kind`, `title`, `body`, `tags`, `change`, `restored_from` |
| `changes` | `subject` | `changes`, oldest first: `id`, `changed_at`, `by`, `action`, `subject`, `undoes`, `detail` |
| `settings` | | `settings`: values by key |
| `folders`, `agents`, `link-kinds`, `views` | | A list of that name (`kinds` for link kinds), by id or name; `agents` have `level` and `keys` (`fingerprint`, `valid`); only the kinds of link the space defines; only the views and positions a reader shows |
| `blob` | `hash` | `text` |
| `document` | `id` | `text` of the Loro document |
| `search` | `query`, `mode` (`words` when absent, `meaning`, `hybrid`), `vector` of the query, `limit` (20 when absent) | `nodes`: ids, best first |
| `markdown` | `text` | `plain`, `links`: each `destination`, `label` or null, `embed`. No space is open |
| `chunks` | `text`, in Markdown | `chunks`: each `start`, `end`, `heading`. No space is open |
| `rename-space` | `name` | |
| `create-node`, `import-node` | `title`, `body`, `kind`, `tags`, `properties`; an import also `id`, dates and authors | `id` |
| `update-node` | `id`, and what changes; `run: true` when it may join a run of session updates (section 11) | |
| `delete-node`, `purge-node` | `id` | |
| `restore` | `id`, `version`: the `seq` of a row of `history` | |
| `undo` | `change`, never over later changes | |
| `link`, `unlink` | `from`, `kind`, `to` | |
| `set-properties`, `remove-property` | `id`, and `properties` or `key` | |
| `set-setting` | `key`, `value` or null to remove it | |
| `set-folder`, `remove-folder` | `id`, `kind`, `path` as recorded, `capture`, `rules` | `id` |
| `add-agent`, `add-key`, `revoke-key`, `set-grant` | `name` and `kind`; `agent`, `fingerprint`, `level` | `id` of the agent |
| `set-link-kind`, `remove-link-kind` | the columns of `link_kinds` | |
| `set-view`, `remove-view` | `id`, `name`, `filter`: a graph view | `id` |
| `create-canvas` | as `create-node` | `id` of the view |
| `place` | `view`, `positions` | |
| `set-group`, `remove-group` | `view`, `id`, `label`, `x`, `y`, `width`, `height` | `id` |
| `attach`, `detach` | `id`, `name`, `text`: the content of the file | `name` it was given |
| `purge-blobs` | | |
| `add-model`, `use-model` | `name`, `dimensions`; `model` | `id` of the model |
| `embed` | `model`, `node`, `vector`, for its only chunk | |
| `edit-body` | `id`, `body`: written through its Loro document | |

A field that is absent has the default of the specification.

### Errors

| Error | When |
|---|---|
| `not-a-space` | The manifest or the database is missing |
| `invalid-manifest`, `invalid-database` | They cannot be read |
| `unsupported-format`, `unsupported-schema` | Written by a newer version |
| `id-mismatch` | The database is of another space |
| `not-found` | No such node or file |
| `invalid` | A value the format does not allow |
| `person-only` | An agent asked for what only a person may do |
| `already-undone`, `conflict`, `cannot-undo` | Section 17.4 |
| `in-use` | A kind of link that links have |

`message` may say more; the runner shows it.

## The cases

Each case has an `id`, the sections of the specification it checks (`spec`), what it is `about`,
the `space` it starts from (none for a new one) and its `steps`:

| Step | What the runner does |
|---|---|
| `op` | Asks the adapter. `want` is in the answer, or `error` is its error. Objects may have more fields; lists are complete and in order |
| `sql`, `rows` | Runs a query on `knode.db` and compares its rows |
| `refused` | Each statement must break a constraint of the database |
| `schema` | The database has everything in `schema.json`; a later schema version may have more |
| `manifest` | `manifest.json` has these fields |
| `file`, `exists` | A file is in the package, or is not |
| `unchanged` | The manifest and the database have the same bytes as before |

`as` keeps the `id` of an answer, or the first value of a query, for `${name}` in later steps.
`{"repeat": [["x", 3]]}` is the text `xxx`.

## What it does not cover

Capture routing and folder patterns (15.3 to 15.5), what Knode Service checks on each call and logs
(16.6, 16.8), moving a project between spaces (17.8), discarding files (20.6, beyond keeping them
from a purge), compaction and merging of concurrent Loro edits (21.4, 21.6), and Markdown files of
an export. A space that passes is not proven right in those.

## Where the reference implementation differs

The Rust core runs the suite in its CI, with these cases as known failures. Each is an open
question of [version 1.0](../spec/freeze-1.0.md):

| Case | The specification | Knode |
|---|---|---|
| `open-lower-case-id` | Ids are accepted in lower case and compared in upper case (3) | Refuses a space whose manifest has its id in lower case |
| `attach-same-again` | A file whose name is taken in the node gets a free name (20.3) | When the content is the same too, keeps the attachment there is |

Found while writing the suite, and not checked by a case:

- Knode writes settings the specification does not define: `recordings.summaries`,
  `photos.location` and `storage.warn_at`, and properties under `recording.` and `photo.`. A reader
  keeps them, as any key it does not know.
- `chat` and `email` nodes are written, and weighed in hybrid search (19.6), but the table of node
  kinds (5.3) does not list them.
- Knode refuses attachments larger than 100 MB. The specification gives no limit.

## Change the suite

Edit `cases/` by hand, from the specification and not from what an implementation answers. Spaces
are made by `generate.py`, with fixed ids and times; run it after changing it or the appendix of the
specification. CI runs `generate.py --check`, and the example reader. A new schema version comes with
its cases, and with the space of the version before it in `spaces/`.
