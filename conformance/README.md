# Conformance suite

Spaces, and what an implementation of the [.knode format](../spec/knode-0.md) must do with them:
read them, write to them, search them and bring them up to date from earlier versions. Everything
is JSON, SQL and SQLite files, so it works from any language. It covers format 0 at schema
version 7.

| Path | What |
|---|---|
| [`cases/`](cases) | The cases: what to ask an implementation, and what must come out |
| [`spaces/`](spaces) | The spaces the cases start from, valid and `invalid-*` |
| [`schema.json`](schema.json) | The tables, columns, indexes and triggers a database must have |
| [`migrations/`](migrations) | The SQL of each migration, one file each, for implementations to use |
| [`loro/`](loro) | Edits made on another device, as Loro updates, and the script that makes them with Loro's own package |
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
- `in` names one of several spaces, such as `"in": "team"`, in any operation on a space. Without it, it is
  the space called `first`. An adapter that opens one space at a time answers `unsupported` to an
  `open` or `create` with `in`.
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
| `record-path` | `path` on a machine, `home`: the home folder there | `path` as recorded (15.3). No space is open |
| `matches` | `pattern` (15.4), `paths` relative to the folder | `matches`: those that match, in the order given. No space is open |
| `route` | `home`; `path`, the folder a conversation was held in; `file`, where its session was read from; `default`, the name of the default space. The last two may be absent | `spaces`: the names of those it is written to (15.5), among all that are open, by name |
| `level` | `agent`: its id; `fingerprint` | `level` by what the space says (16.6, steps 1 and 2) |
| `export` | `path`: a folder to make and write Markdown files in | |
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
| `discard` | `id`, `name`; `copy`, with the `name` and `text` of a smaller one, or absent | |
| `purge-blobs` | | |
| `add-model`, `use-model` | `name`, `dimensions`; `model` | `id` of the model |
| `embed` | `model`, `node`, `vector`, for its only chunk | |
| `edit-body` | `id`, `body`: written through its Loro document | |
| `sync-body` | `id`: brings its body and its Loro document in step (21.5), with no edit | |
| `compact` | `id`: compacts its Loro document (21.6), however few updates it has | |
| `file-conversations` | `home`: makes the `part-of` links of conversations held in project folders (15.5) | |
| `move-project` | `id`, `to`: the name of the other space (17.8) | |
| `undo-move` | `change`: the `project.move` of this space; `other`: the name of the other one | |

A field that is absent has the default of the specification.

### Errors

| Error | When |
|---|---|
| `not-a-space` | The manifest or the database is missing |
| `invalid-manifest`, `invalid-database` | They cannot be read |
| `unsupported-format`, `unsupported-schema` | Written by a newer version |
| `id-mismatch` | The database is of another space |
| `not-found` | No such node or file |
| `invalid` | A value, or a write, the format does not allow |
| `person-only` | An agent asked for what only a person may do |
| `already-undone`, `conflict`, `cannot-undo` | Section 17.4 |
| `in-use` | A kind of link that links have |

`message` may say more; the runner shows it.

## The cases

Each case has an `id`, the sections of the specification it checks (`spec`), what it is `about`,
the `space` it starts from (none for a new one) and its `steps`:

| Step | What the runner does |
|---|---|
| `op` | Asks the adapter. An `open` with `in` and `space` is on a copy of that space of the suite. `want` is in the answer, or `error` is its error. Objects may have more fields; lists are complete and in order |
| `sql`, `rows` | Runs a query on `knode.db` and compares its rows |
| `refused` | Each statement must break a constraint of the database |
| `schema` | The database has everything in `schema.json`; a later schema version may have more |
| `manifest` | `manifest.json` has these fields |
| `file`, `exists` | A file is in the package, or is not |
| `put`, `from` | Copies a file of the suite into the package, as another device would |
| `remove` | Removes a file of the package |
| `exported` | A file is in the folder `export` wrote, or is not (`exists`), with this `text`, or with each text of `has` and none of `lacks` |
| `unchanged` | The manifest and the database have the same bytes as before |

A step on the package or the database may have `in` too. `as` keeps the `id` of an answer, or the first
value of a query, for `${name}` in later steps.
`{"repeat": [["x", 3]]}` is the text `xxx`.

## What it does not cover

A space that passes is not proven right in these.

**What a program does, and no file shows:**

- What Knode Service does with a connection (16.6): refusing an unknown key, checking on every call,
  answering for a space an agent may not see as for one that does not exist, and which calls each
  level allows. They are methods of a socket, which the format does not define. The suite checks the
  level a space gives a key, and what an agent may never do.
- The access log (16.8). It is outside every space, and its file is not defined.
- That a conversation that is not stored leaves nothing behind, and that one is read at all (15.5).
  The suite checks where each one goes.
- Which files of a `notes` folder are imported (15.4). The suite checks the patterns.
- Moments inside a write: that an update file is flushed before the database (21.4), that compacting
  leaves an update written meanwhile (21.6), and that a move that fails in the source is taken back
  from the target (17.8). The suite checks the next move after a crash, not the next undo.

**What the specification leaves to each implementation:**

- When a discarded file is freed (20.6), which is a MAY, and how it is put back, which has no rules.
- When a document is compacted (21.6), which is a SHOULD.
- Where two edits at the same place of a text end up (21.4). That is Loro's order, not the format's.
- The name of an exported file whose node has no `markdown.path` that fits, and the frontmatter of
  one Knode writes. The specification does not define them.

**What needs something else:**

- A target that syncs: a moved node that was purged there and gets a new id, and a deletion that
  another device hears of as a move (17.8). They need [sync-0.md](../spec/sync-0.md), which is not
  part of the promise of 1.0. Nor are `capture.others`, `capture.folder.<id>` and `capture.since`.
- Paths of Windows (15.3): an adapter on another system cannot read `C:\Users` as a path.

## Where the reference implementation differs

- `route-new-space`: it writes no conversation to a new space with nothing in it until the person has
  set it up, though `capture.enabled` is absent, which means `on` (15.1, 15.5). See
  [#56](https://github.com/knodemd/format/issues/56).

The Rust core runs the suite in its CI and passes every other case. It refuses to attach files larger
than 100 MB, which a writer may do (20.1).

## Change the suite

Edit `cases/` by hand, from the specification and not from what an implementation answers. Spaces
are made by `generate.py`, with fixed ids and times; run it after changing it or the appendix of the
specification. CI runs `generate.py --check`, and the example reader. A new schema version comes with
its cases, and with the space of the version before it in `spaces/`.
