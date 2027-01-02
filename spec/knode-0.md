# The .knode format - version 0

**Status:** draft. Version 0 can still change; it is frozen as 1.0 before Knode's public beta.
The reference implementation is
[knode-format](https://github.com/knodemd/knode/tree/main/core/crates/knode-format), with
[knode-md](https://github.com/knodemd/knode/tree/main/core/crates/knode-md) for the Markdown rules.

A `.knode` file is one **space**: a local memory shared by a person and their AI agents. It holds
**nodes** (notes, ideas, decisions, captured conversations), the **links** between them, who wrote
each one and from where (**provenance**), structured metadata such as the agent and session of a
conversation (**properties**), every earlier version and who made it (**history**), a full-text
index to search them, and, from schema version 3, its settings, the folders that feed it, and
what each agent may do in it (**grants**). From schema version 4 it also keeps kinds of link of
its own, the layout of its graph and canvases (**views**), vectors for searching by meaning
(**embeddings**), files (**attachments**), and the Loro documents that merge edits made at once.

The key words MUST, MUST NOT, SHOULD, SHOULD NOT and MAY are to be read as in
[RFC 2119](https://www.rfc-editor.org/rfc/rfc2119).

## Contents

1. [The package](#1-the-package)
2. [manifest.json](#2-manifestjson)
3. [Identifiers and timestamps](#3-identifiers-and-timestamps)
4. [knode.db](#4-knodedb)
5. [Tables](#5-tables)
6. [Markdown](#6-markdown)
7. [Links](#7-links)
8. [Plain text](#8-plain-text)
9. [Full-text search](#9-full-text-search)
10. [Provenance](#10-provenance)
11. [History](#11-history)
12. [Writing a node, step by step](#12-writing-a-node-step-by-step)
13. [Versions and migrations](#13-versions-and-migrations)
14. [Reserved for later versions](#14-reserved-for-later-versions)
15. [Space settings and folders](#15-space-settings-and-folders)
16. [Agents, keys and grants](#16-agents-keys-and-grants)
17. [Change history and undo](#17-change-history-and-undo)
18. [Typed links and views](#18-typed-links-and-views)
19. [Semantic search](#19-semantic-search)
20. [Attachments](#20-attachments)
21. [Concurrent editing with Loro](#21-concurrent-editing-with-loro)
22. [Appendix: the schema](#appendix-the-schema)

## 1. The package

A space is a folder whose name ends in `.knode`. On macOS the Knode app declares it as a package,
so the Finder shows it as one file.

```text
Example.knode/
  manifest.json   format version, id and name of the space
  knode.db        SQLite database: nodes, links, provenance, history, search
  blobs/          attachments, by hash (section 20)
  sync/           Loro documents of node bodies (section 21)
```

- A writer MUST create all four entries when it creates a space.
- A reader MUST NOT fail when `blobs/` or `sync/` is missing (git, for example, drops empty
  folders); a writer that opens such a space SHOULD create them.
- While a space is open, SQLite also keeps `knode.db-wal` and `knode.db-shm` next to the
  database. They are part of the database: copying a space while it is open MUST include them, or
  be done with SQLite's backup API. When the last connection closes they are folded back into
  `knode.db` and removed.
- Readers MUST ignore any other file in the package. Names starting with `.` are reserved for
  temporary files.
- Only one process SHOULD write to a space at a time. In Knode that process is Knode Service;
  everything else talks to it. SQLite's locking keeps a space consistent even when this is not
  followed, but concurrent writers may wait on each other.

## 2. manifest.json

A UTF-8 JSON object that identifies the space. It is read before the database is opened.

```json
{
  "format": 0,
  "id": "01M5B425TGSX5KHPW5TZNBNP9B",
  "name": "Example",
  "created_at": "2026-10-19T22:21:08.816Z",
  "generator": "knode-format 0.1.0"
}
```

| Field | Type | Required | Meaning |
|---|---|---|---|
| `format` | integer | yes | The format version: `0` for this specification |
| `id` | string | yes | The id of the space, a ULID (section 3). It never changes, even when the package is renamed or moved |
| `name` | string | yes | The name people see. Not empty |
| `created_at` | string | yes | When the space was created, RFC 3339 in UTC with a `Z` suffix and milliseconds |
| `generator` | string | no | The program that last wrote the manifest, such as `knode-format 0.1.0` |

- A reader MUST check `format` first, and MUST refuse a space whose `format` it does not
  support, without changing anything.
- A reader MUST ignore fields it does not know, and a writer MUST keep them when it rewrites the
  manifest.
- A writer SHOULD replace the manifest atomically: write a temporary file in the package (such
  as `.manifest.json.tmp`) and rename it over `manifest.json`.
- The `id` is also stored in `knode.db` (section 5.1). A reader MUST refuse a space whose two
  ids differ, before it changes anything in it: the database does not belong to that manifest.

## 3. Identifiers and timestamps

**Ids are ULIDs.** The space and every node have a [ULID](https://github.com/ulid/spec): 26
characters of Crockford base32, the first 10 encoding the creation time in milliseconds. Ids are
written in upper case. Sorting ids as text sorts them by creation time.

- A writer SHOULD generate ids monotonically within one process, so two ids made in the same
  millisecond still sort in the order they were made.
- Readers MUST accept lower-case ids as input and compare them in upper case.

**Timestamps are UTC.** In `knode.db` every timestamp is an INTEGER: milliseconds since
1970-01-01T00:00:00Z. In JSON (`manifest.json`) timestamps are RFC 3339 strings in UTC, such as
`2026-10-20T09:30:00.000Z`. Local time zones are only for display.

## 4. knode.db

`knode.db` is a [SQLite](https://sqlite.org) 3 database. It needs SQLite 3.37 or newer
(`STRICT` tables) with the FTS5 extension.

**Connection settings.** Every connection that writes MUST use:

```sql
PRAGMA journal_mode = WAL;   -- stored in the file; readers and a writer work at once
PRAGMA foreign_keys = ON;    -- deleting a node removes its links and tags
```

and SHOULD use `PRAGMA synchronous = NORMAL` and a busy timeout of a few seconds.

**Schema version.** SQLite's `PRAGMA user_version` holds the schema version of the database:
`6` for the schema in this document. See section 13.

**Text** is UTF-8. **Booleans** are not used. All tables except the virtual tables (the
full-text index, and from schema version 4 the vector tables of 19.4 and the tables sqlite-vec
makes for them) are `STRICT`.

## 5. Tables

| Table | What it holds |
|---|---|
| `settings` | Key-value settings of the space |
| `provenance` | Who made a change and from where; shared by nodes, links and history |
| `nodes` | Every node: kind, title, Markdown body, extracted plain text, timestamps |
| `tags` | Tags of each node |
| `links` | Typed links between nodes, by id |
| `unresolved_links` | `[[links]]` whose target does not exist yet |
| `history` | Every version of every node, including deleted ones |
| `nodes_fts` | The FTS5 full-text index of titles, plain text and imported Markdown paths |
| `nodes_fts_content` | The external-content view joining nodes to `markdown.path` (schema version 5) |
| `properties` | Structured metadata of each node, by key (schema version 2) |
| `folders` | The folders that feed the space (schema version 3, 15.2) |
| `agents` | The agents that may have access to the space (schema version 3, 16.3) |
| `agent_keys` | Fingerprints of the agents' keys, never the keys (schema version 3, 16.4) |
| `grants` | What each agent may do in the space: nothing, read or write (schema version 3, 16.5) |
| `changes` | One row per change, with who made it; what undo works on (schema version 3, 17.1) |
| `link_history` | Every link made or removed by hand (schema version 3, 17.3) |
| `link_kinds` | The kinds of link the space defines (schema version 4, 18.1) |
| `views` | Graph views and canvases (schema version 4, 18.3) |
| `positions` | Where each node is in a view (schema version 4, 18.4) |
| `view_groups` | Groups of nodes on a canvas (schema version 4, 18.5) |
| `embedding_models` | The embedding models whose vectors the space holds (schema version 4, 19.2) |
| `embedding_chunks` | The chunks of each node that were embedded (schema version 4, 19.4) |
| `embedding_vectors_<n>` | The vectors of model *n*, a sqlite-vec table made only where sqlite-vec is loaded (schema version 4, 19.4) |
| `blobs` | The files in `blobs/` (schema version 4, 20.2) |
| `attachments` | Which node uses which file, under which name (schema version 4, 20.3) |
| `loro_docs` | The version of each Loro document that a body holds (schema version 4, 21.3) |
| `loro_peers` | Who each Loro peer is (schema version 4, 21.3) |
| `sync_*` | What this copy of the space keeps to sync with others (schema version 6, 5.10) |

The full SQL is in the [appendix](#appendix-the-schema). A writer MUST create that schema
for the schema version it writes: the same tables, columns, constraints, indexes, views and triggers,
with the same names. The text of its SQL and its comments may differ. The vector tables of schema
version 4 are added later, as 19.4 says. A reader MUST NOT depend on the order of columns; it reads them by name.

### 5.1 settings

| Column | Type | Meaning |
|---|---|---|
| `key` | TEXT, primary key | A dotted name |
| `value` | TEXT | The value |

Defined keys:

| Key | Value |
|---|---|
| `space.id` | The `id` from `manifest.json`. Written when the space is created; never changes |
| `space.icon` | The icon of the space (schema version 3, 15.1) |
| `capture.enabled` | Whether captured conversations are written to the space (schema version 3, 15.1) |
| `embedding.model` | The embedding model searches by meaning use (schema version 4, 19.2) |
| `source.<id>` | A connector that feeds the space, and what the person chose for it (schema version 3, 15.1) |
| `media.discarded.<node id>` | Files a person chose not to keep from that node, until they are freed (schema version 4, 20.6) |

Keys a reader does not know MUST be kept. Later versions add settings here (section 14).

### 5.2 provenance

One row per distinct author and origin. Rows are shared: a hundred changes from the same agent
session point at the same row. Rows are never updated or deleted.

| Column | Type | Meaning |
|---|---|---|
| `id` | INTEGER, primary key | Row id, referenced by `nodes`, `links` and `history` |
| `actor_kind` | TEXT | `person`, `agent` or `system` (Knode itself) |
| `actor` | TEXT | The name of the person or agent: `Ada`, `claude-code`, `codex` |
| `session` | TEXT, `''` for none | The conversation or session the change came from, such as an agent session id |
| `source` | TEXT, `''` for none | Where the content came from: a file path, a URL, a project folder |

`(actor_kind, actor, session, source)` is unique. Absent values are stored as the empty string,
not NULL, so the uniqueness holds. See section 10.

### 5.3 nodes

| Column | Type | Meaning |
|---|---|---|
| `seq` | INTEGER, primary key | Internal row number; the rowid of the full-text index. Never shown, never used to refer to a node |
| `id` | TEXT, unique | The node id, a ULID (26 characters) |
| `kind` | TEXT | What the node is (below). Default `note` |
| `title` | TEXT | The title, not empty |
| `title_key` | TEXT | The title as compared by links (section 7.2) |
| `body` | TEXT | The text, in Markdown (section 6) |
| `plain` | TEXT | The plain text of the body, for search (section 8) |
| `created_at` | INTEGER | When the node was created, ms UTC |
| `updated_at` | INTEGER | When the node last changed, ms UTC |
| `created_by` | INTEGER | The provenance of the change that created it |
| `updated_by` | INTEGER | The provenance of the last change |

Indexes: `title_key`, `updated_at`, and `(kind, updated_at)`.

**Titles** are trimmed and runs of whitespace become one space. A title MUST NOT be empty and
MUST NOT contain `[`, `]` or `|`, which `[[links]]` use. Titles need not be unique.

**Kinds** are names: lower-case ASCII letters, digits and `-`, starting with a letter, at most 32
characters. This version defines:

| Kind | Meaning |
|---|---|
| `note` | A note written by a person or an agent. The default |
| `conversation` | A conversation with an agent, captured as it happened |
| `decision` | A decision and the reasons for it |
| `idea` | An idea, not yet worked out |
| `source` | Something read: a web page, a document, a book |
| `canvas` | A canvas: its title names it and its body says what it is for (schema version 4, 18.3) |
| `chat` | A chat with other people: its messages, in order (5.11) |
| `email` | A mail thread: its messages, in order (5.11) |
| `person` | Someone: who wrote a chat or a mail, or was invited to an event (5.11) |
| `event` | An event of a calendar (5.11) |
| `meeting`, `voice-memo`, `recording` | A meeting recorded by the app, a voice memo, and an audio file added by hand (5.11) |
| `transcript` | The transcript of one of those three, which links to it with `derived-from` (5.11) |
| `photo` | A photo and what was read in it (5.11) |
| `project` | A project, an area or anything else other nodes belong to. They link to it with `part-of` (section 7); a project inside another links to it with `part-of` too |

A reader MUST keep and show kinds it does not know.

`project` needs no schema version: it is a kind like any other, and a reader that does not know
it keeps and shows project nodes as it does any kind it does not know. A reader that lists
projects shows each under one parent: the project its oldest `part-of` link to a project points to
(by `created_at`, then target id), so a tree of projects reads the same everywhere. A project
folder (15.2) is where a project's files live; a writer that adds one MAY create, or link to, a
`project` node named after the folder, and then records it in the folder's `project` rule (15.4).

**Metadata is never in the body.** Dates, authors, sources, tags, properties (5.9) and
permissions live in columns and tables. A body MUST NOT be given YAML frontmatter by a writer; frontmatter is only produced
when a space is exported to Markdown files, and removed on import.

### 5.4 tags

| Column | Type | Meaning |
|---|---|---|
| `node_id` | TEXT | The node, deleted with it |
| `tag` | TEXT | One tag |

Primary key `(node_id, tag)`; indexed by `tag`. A tag is stored trimmed, in lower case, without
a leading `#`, and contains no whitespace (at most 64 characters).

### 5.5 links

| Column | Type | Meaning |
|---|---|---|
| `source_id` | TEXT | The node the link starts from |
| `kind` | TEXT | The type of link (below) |
| `target_id` | TEXT | The node the link points at |
| `created_at` | INTEGER | When the link was made, ms UTC |
| `created_by` | INTEGER | The provenance of the change that made it |

Primary key `(source_id, kind, target_id)`: two nodes have at most one link of each kind in each
direction. Indexed by `(target_id, kind)` for backlinks. Deleting either node deletes the link.

**Link kinds** follow the same naming rule as node kinds. This version defines:

| Kind | Meaning |
|---|---|
| `mentions` | The source's body has a `[[link]]` to the target. Written only from the body (section 7) |
| `related` | The nodes are related. The default for links made by hand |
| `part-of` | The source is part of the target, such as a note of a project |
| `derived-from` | The source was made from the target, such as a decision from a conversation |
| `answers` | The source answers a question the target asks (schema version 4) |
| `contradicts` | The source says the opposite of the target (schema version 4) |

A writer MUST NOT create or delete `mentions` links except by reading a body. Every other kind is
made and removed by hand, and is never touched when a body changes. From schema version 4 a space
also defines kinds of its own, and every kind has labels for showing it (18.1).

### 5.6 unresolved_links

A `[[link]]` whose target does not exist yet waits here until a node with that title appears.

| Column | Type | Meaning |
|---|---|---|
| `source_id` | TEXT | The node whose body has the link, deleted with it |
| `target_key` | TEXT | The title key it waits for (section 7.2) |
| `target` | TEXT | The target as written, for display |

Primary key `(source_id, target_key)`; indexed by `target_key`.

### 5.7 history

One row per change to a node, with the whole node as it was after the change; a run of updates
by the same agent session may share one row (section 11). For a delete, the
row holds the node as it was just before it was deleted.

| Column | Type | Meaning |
|---|---|---|
| `seq` | INTEGER, primary key, autoincrement | Order of the change in the space; it only grows |
| `node_id` | TEXT | The node. Not a foreign key: history outlives the node |
| `op` | TEXT | `create`, `update` or `delete` |
| `changed_at` | INTEGER | When, ms UTC |
| `changed_by` | INTEGER | The provenance of the change |
| `kind` | TEXT | The node's kind |
| `title` | TEXT | The node's title |
| `body` | TEXT | The node's Markdown body |
| `tags` | TEXT | The node's tags, a JSON array of strings, sorted |
| `change_id` | INTEGER | The change the row belongs to (schema version 3, 17.2) |
| `restored_from` | INTEGER, or NULL | The row whose content this one puts back (schema version 3, 17.2) |

Indexed by `(node_id, seq)` and, from schema version 3, `change_id`. See sections 11 and 17.

### 5.8 nodes_fts

An FTS5 table indexing `nodes.title`, `nodes.plain` and, from schema version 5, the
`markdown.path` property. Its external content is the `nodes_fts_content` view (rowid
`nodes.seq`), joining each node to its path or an empty string. Text and paths are not stored
twice. Triggers on nodes and path properties keep it in step. See section 9.
Schema versions 1–4 use `nodes` directly and index only title and plain text.

### 5.9 properties

Added in schema version 2. Structured metadata of a node, one value per key, such as the agent
and session of a captured conversation.

| Column | Type | Meaning |
|---|---|---|
| `node_id` | TEXT | The node, deleted with it |
| `key` | TEXT | The property name (below) |
| `value` | TEXT | The value |
| `updated_at` | INTEGER | When the value was last set, ms UTC |
| `updated_by` | INTEGER | The provenance of the change that last set it |

Primary key `(node_id, key)`: a node has at most one value for each key. Indexed by
`(key, value)`, so finding the nodes with a given value, such as the conversation of one agent
session, is fast in any space.

**Keys** are lower-case ASCII letters, digits, `_`, `.` and `-`, starting with a letter, at most
64 characters. Dotted prefixes group keys by what they describe. **Values** are text; a
timestamp is written as RFC 3339 in UTC with milliseconds, such as `2026-10-20T09:30:00.000Z`,
so values of one key sort by time, unless 5.11 gives the key another form.

**Keys of other programs.** A program that keeps data of its own in a space names its keys
`x.<program>.<name>`, such as `x.gardener.water-every`, both here and in `settings` (15.1). This
format never defines a key that starts with `x.`, and a program MUST NOT use any other key this
document does not define. `<program>` is lower-case letters, digits and `-`, starting with a letter.
A program MUST NOT add tables, columns or triggers of its own to `knode.db`.

Setting a property does not change the node's `updated_at` and adds nothing to `history`;
properties carry their own provenance, like links. A reader MUST keep keys it does not know.
This version defines the keys of a `conversation` node:

| Key | Value |
|---|---|
| `conversation.agent` | The agent, as in provenance: `claude-code`, `codex` |
| `conversation.session` | The agent's id for the session |
| `conversation.project` | The folder the conversation was held in |
| `conversation.branch` | The git branch at the start |
| `conversation.model` | The last model that answered |
| `conversation.started_at` | When the conversation started |
| `conversation.ended_at` | When the conversation last had a message |

A conversation captured from an agent session is identified by `conversation.agent` and
`conversation.session` together: a writer that captures the same session again updates that
node instead of creating another one.

A `project` node (5.3) that a project folder (15.2) holds may have this key (15.4):

| Key | Value |
|---|---|
| `project.folder` | The project folder, as recorded (15.3), that last held the files of the project. A project without it was made without a folder, such as by an import |

Knode's Markdown import and export (folders of `.md` files, such as an Obsidian vault) keep these
keys, under `markdown.`, for what a file has that the node does not:

| Key | Value |
|---|---|
| `markdown.path` | The file the node was last imported from, relative to the folder, with `/` between folders, such as `Projects/Plan.md`. An export writes the node to the same path while its title still fits the file name |
| `markdown.style` | `vault` for a node imported from a file whose frontmatter Knode did not write. Such a node is exported with that frontmatter, as it was. An exporter MAY add one `id` line with the id of the node, when it has none, so that the file finds its node again |
| `markdown.frontmatter` | The frontmatter entries of the file Knode does not read, exactly as written, to be written back on export |

Earlier versions of Knode could not keep the ids of imported nodes (12) and kept the file's
instead in `markdown.id`, with its dates in `markdown.created` and `markdown.updated` and the time
the node was written from it in `markdown.written`. A writer SHOULD NOT write these keys any more;
a reader MAY use `markdown.id` to match the files of such a copy to its nodes. The values of
`markdown.*` keys are not written to the `properties` of an exported file.

### 5.10 The tables of sync

From schema version 6, the tables whose name starts with `sync_` are what this copy of the space
needs to sync with others: which device it is, what it has merged, and what it has still to send.
They are the working state of the program that syncs, not content of the space:

- A reader ignores them. Everything a person wrote is in the other tables.
- They are empty in a space that never synced, but for one row of `sync_state` that a migration may
  leave (section 13).
- A writer that does not sync MUST NOT change their rows or the triggers whose name starts with
  `sync_`. A program that syncs makes those triggers when sync is set up and drops them when it
  stops; they note in `sync_dirty` what any writer changes, so the next round sends it.
- A copy of the package has another life from then on: a program that syncs MUST tell a copy from the
  one it was copied from before it sends anything as that device.
- Purging a node (17.7) is the one exception, for any writer. It also deletes the node's rows of
  `sync_docs`, `sync_left`, `sync_unnamed`, `sync_held` and `sync_aside`, and those of `sync_members` and
  `sync_fields` whose `entity` is `node` or `link` and whose `id` is the node, but for the one of
  `sync_fields` whose `field` is `purged`. They have its text, title, properties and file names.
- In a space that syncs, where `sync_state` has the row `device`, a program that does not sync SHOULD
  refuse to purge a node: it can neither tell the other devices nor take the node out of
  `sync_inbox`, where updates of theirs may have it too.

`sync_aside` says which deleted nodes are the copy this device had of one that was erased for good on
another device. They are read and restored as any deleted node, and a restored one leaves the table.
Nothing sends them. A program that syncs purges each one 30 days after the news came, which it counts
in `waited` and `counted` (ms) with its own clock.

How devices exchange changes, and with what keys, is in [sync-0.md](sync-0.md).

### 5.11 What sources write

Keys that Knode's importers, recorder and connectors set on the nodes they write. A program that
writes the same thing SHOULD use them, so one does not repeat what the other brought. Every key is
optional unless it says otherwise. Times are RFC 3339 in UTC, except where it says Unix milliseconds.

**Chats** (`chat`), found again by `chat.app` and `chat.id`:

| Key | Value |
|---|---|
| `chat.app` | `whatsapp`, `telegram`, `slack` or `imessage`. Required |
| `chat.id` | The id of the chat in the app, or one made from its name when the app gives none. Required |
| `chat.jid` | The id of a WhatsApp chat in the app itself, which an export does not have. Tried before `chat.id` |
| `chat.type` | `personal`, `group`, `channel`, `private-channel` or `thread` |
| `chat.participants` | Who wrote in it, separated by `, ` |
| `chat.started_at`, `chat.ended_at` | The times of its first and last message, `YYYY-MM-DDTHH:MM:SS` in the time zone of the export |
| `chat.messages` | How many messages it has |

**Mail** (`email`), found again by `mail.thread`:

| Key | Value |
|---|---|
| `mail.thread` | The `Message-ID` that starts the thread, without `<` and `>`. Required |
| `mail.subject` | The subject without `Re:` and `Fwd:`, in lower case |
| `mail.source` | Where it was read from, such as `mbox` or `apple-mail` |
| `mail.folders` | The folders or labels its messages are in, separated by `, ` |
| `mail.messages` | How many messages it has |
| `mail.started_at`, `mail.ended_at` | When its first and last message were sent |

A `person` has its address, in lower case, in `person.email`.

**Events** (`event`), found again by `event.key`:

| Key | Value |
|---|---|
| `event.key` | The external id, and `@` with the start its series gives it, Unix milliseconds, for one occurrence of a recurring event. Required |
| `event.external_id` | The id the calendar gives the event, shared by its occurrences |
| `event.title`, `event.location`, `event.call_link` | Its title, where it is and the link to its call |
| `event.calendar`, `event.calendar_id` | The name of its calendar, and its id on the device that read it |
| `event.start`, `event.end` | When it starts and ends, Unix milliseconds. Required |
| `event.day` | The local day it starts, `YYYY-MM-DD` |
| `event.all_day`, `event.recurring` | `true` or `false` |
| `event.status` | `confirmed`, `tentative`, `cancelled` or `removed` |
| `event.attendees` | The names of who was invited, a JSON list |
| `event.attendee_emails` | Their addresses, a JSON list. Written only when the person asked for it |

**Recordings** (`meeting`, `voice-memo`, `recording`), found again by `recording.key`:

| Key | Value |
|---|---|
| `recording.key` | What finds it again, such as the id of a voice memo |
| `recording.source` | `recorder`, `voice-memos`, `file` or `granola` |
| `recording.started_at`, `recording.ended_at` | Unix milliseconds |
| `recording.duration_ms` | How long it is, in milliseconds |
| `recording.language` | The language of its transcript, BCP 47, such as `es-ES` |
| `recording.transcript` | `pending`, `done`, `failed` or `unavailable` |
| `recording.summary` | `pending`, `done`, `off`, `failed` or `unavailable` |
| `recording.error` | Why one of the two failed or is unavailable |
| `recording.app` | The app of the meeting, such as `zoom.us` |
| `recording.tracks` | Which attachment is which track: JSON, `[{"name": ..., "track": ...}]` |
| `recording.original` | The file the audio was taken from, when it is not attached |

**Photos** (`photo`), found again by `photo.key`:

| Key | Value |
|---|---|
| `photo.key` | `sha256:` and the hash of its file. Required |
| `photo.file` | The name of its attachment |
| `photo.taken_at` | Unix milliseconds |
| `photo.latitude`, `photo.longitude` | Degrees, positive to the north and to the east. Like `photo.place`, not written when `photos.location` is `off` (15.1) |
| `photo.place` | The name of the place |
| `photo.camera` | Such as `Apple iPhone 16 Pro` |
| `photo.width`, `photo.height` | Pixels |
| `photo.reading` | Whether its text was read: `pending`, `done` or `failed` |
| `photo.error` | Why it failed |

**Readings** (`source`), found again by `reading.key`:

| Key | Value |
|---|---|
| `reading.key` | `pdf:` and the SHA-256 of the file, `url:` and the canonical URL, `html:` and the SHA-256 of the page, or `book:` and the SHA-256 of title and author. Required |
| `reading.source` | `pdf`, `web`, `kindle` or `readwise` |
| `reading.author`, `reading.site`, `reading.category` | As the source writes them |
| `reading.url`, `reading.file` | Where it was, and the name of the file |
| `reading.published`, `reading.fetched` | When it was published, as the source says, and when it was fetched |
| `reading.pages` | The pages of a PDF |

**Notes of other apps**, found again by `import.app` and `import.id`:

| Key | Value |
|---|---|
| `import.app` | `apple-notes`, `bear`, `notion` or `evernote` |
| `import.id` | The id of the note in the app |
| `import.folder` | The folder, notebook or parent pages it was in, with `/` between names |
| `import.url`, `import.author` | Where it was clipped from, and its author |
| `import.archived` | `true` for a note archived in the app |
| `notion.<column>` | The value of a column of the Notion database it is a row of |
| `claude-ai.project` | The id of the claude.ai project it holds |
| `claude-code.type`, `claude-code.description` | The `type` and `description` of a memory of Claude Code |

**What only its writer needs.** Every other key that starts with `chat.`, `mail.`, `person.`,
`event.`, `recording.`, `photo.`, `photos_library.`, `reading.`, `import.`, `notion.`, `slack.`,
`claude-ai.`, `claude-code.`, `markdown.` or `onboarding.` belongs to the importer that writes it: where it stopped, or what it wrote last time.
Another program MUST keep it, and MUST NOT write it or rely on what it means. Its meaning may change
in any version.

## 6. Markdown

The body of every node is Markdown, stored as text in `nodes.body`. The dialect is:

- [CommonMark](https://spec.commonmark.org) 0.31;
- with the [GitHub Flavored Markdown](https://github.github.com/gfm/) extensions for tables,
  strikethrough (`~~text~~`), task lists (`- [ ]`, `- [x]`) and footnotes (`[^1]`);
- with `[[links]]`, below.

GFM autolinks of bare URLs and raw HTML are allowed in a body, but carry no meaning for the
format: HTML is ignored by plain-text extraction, and a bare URL is plain text.

**`[[links]]` syntax.** A link is `[[destination]]` or `[[destination|label]]`:

| Written | Points at | Shows |
|---|---|---|
| `[[Roadmap]]` | the node titled Roadmap | Roadmap |
| `[[Roadmap\|the plan]]` | the node titled Roadmap | the plan |
| `[[Roadmap#Q4]]` | the node titled Roadmap, at its heading Q4 | Roadmap#Q4 |
| `[[01M5B425TNF334HAF0FXPS05AZ]]` | the node with that id | its current title |
| `![[Diagram]]` | the node titled Diagram, embedded | the node's content |

- The destination is everything between `[[` and the first `|` (or `]]`), trimmed. The
  label is the rest. An empty destination is not a link.
- `[[links]]` inside code spans and code blocks are text, not links.
- From schema version 4, `[[name]]` and `![[name]]` whose destination is the name of one of the
  node's attachments point at that file, and `knode:blob/<hash>` URLs name a file by its hash
  (20.4).
- `[[` and `]]` are read after the blocks of the page are known, and code spans before them, as
  CommonMark does with links. So a link never crosses from one block to another.
- A link ends at the first `]]` after its `[[`. Everything of the destination is text: in `[[a **b**]]`
  it is `a **b**`, and `[[a]b]]` is a link to `a]b`. But a Markdown link goes first: `[[a [b](c) d]]`
  is none, and nor is `[[a\]]`, whose bracket is escaped. When there is another `[[` before the `]]`, the
  innermost is the link: `[[ [[a]] ]]` links only to `a`.
- A label may have Markdown, which is shown as such and is not part of the text of the label. A
  second `|` belongs to the label. A writer MUST NOT leave the label empty, as in `[[a|]]`, which
  readers may take in different ways. A label equal to the destination is as if there were none.
- `\[[a]]` and `[\[a]]` are text. A `\` right before the `|`, which a cell of a table needs, is not
  part of the destination: `[[Plan\|the plan]]` links to `Plan`.
- `[[a]](b)` is a link to `a` and the text `(b)`. A link inside the text of a Markdown link makes the
  outer one text.

This text and the cases of the [conformance suite](../conformance) are the rules. Where neither says
anything, an implementation SHOULD do what
[pulldown-cmark](https://github.com/pulldown-cmark/pulldown-cmark) 0.13 does with its wiki-links
option, which is what Knode uses.

## 7. Links

Links are stored by id; the text keeps showing the current title. Markdown is read when a node is
written, never when searching or browsing: search and the graph only read tables.

### 7.1 From body to links

Whenever a node's body is written (created or changed), in the same transaction:

1. Read every `[[link]]` of the body (section 6).
2. Resolve each one (7.2). The set of resolved targets is the node's new set of `mentions`
   links. From schema version 4, a destination that is the name of one of the node's attachments
   resolves to it first, and makes neither a link nor an unresolved link (20.4).
3. Delete the node's `mentions` links whose target is not in the set; insert the new ones.
   Links that stay keep their `created_at` and `created_by`.
4. Replace the node's rows in `unresolved_links` with the links that did not resolve.

A link from a node to itself is allowed.

### 7.2 Resolving a target

The **title key** of a title is the title trimmed, with runs of whitespace as one space, in
lower case by Unicode's default case mapping, and then in
[Unicode Normalization Form C](https://unicode.org/reports/tr15/): `"  Café  de IDEAS"` has the key
`"café de ideas"`, whether its `é` is one character or an `e` and an accent, as some file systems
write it. It is stored in `nodes.title_key`. Before schema version 7 it was not normalised.

A destination resolves to:

1. the node whose id it is, if it is a ULID of an existing node; else
2. the oldest node (lowest `seq`; in a space that syncs, lowest `created_at` and then `id`, which
   every device agrees on: [sync-0.md](sync-0.md)) whose `title_key` equals the destination's key; else
3. when the destination has a `#`, the oldest node whose `title_key` equals the key of the
   part before the first `#` (titles may themselves contain `#`, so the whole destination is
   tried first);
4. when the part before the first `#` has a `/`, it is a **path**, as Obsidian writes links
   between notes of the same name: the oldest node whose `markdown.path` property (section 5)
   is that path, or ends with `/` and that path. Both are compared by their **path key**: the
   title key without a leading `./` or `/` and without a trailing `.md`, so `[[Projects/Plan]]`
   and `[[projects/plan.md]]` both resolve to a node imported from `Work/Projects/Plan.md`.
   Titles are tried first, so a node titled `Projects/Plan` still wins;
5. otherwise it does not resolve. It is stored in `unresolved_links` with the key of the part
   before the first `#`, or of the whole destination when there is none.

When several nodes qualify in step 2 or 3 and any of them is a `project` node (5.3), only the
`project` nodes among them count: a project's name is what people and agents mean by it.
`[[Marketing]]` resolves to the project `Marketing` rather than to an older note of that title.

When several nodes still qualify in step 2, 3 or 4, as notes of the same name in different folders
do, and the linking node has a `markdown.path`, the destination resolves to the **nearest** of
them, as Obsidian does: the one whose `markdown.path` folder takes the fewest folders to go up
and down from the linking node's folder (folders compared by title key; a node without a path is
farthest). Ties, and a linking node without a path, keep the oldest. From
`Beta/Sprint/Plan.md`, `[[Status]]` resolves to `Beta/Status.md` rather than an older
`Alpha/Status.md`, and `[[app/README]]` to `Beta/Sprint/app/README.md` rather than
`Other/app/README.md`.

### 7.3 When a title appears

When a node is created, or its title changes, every row of `unresolved_links` whose
`target_key` is the node's title key becomes a `mentions` link from its `source_id` to the
node, and the row is deleted. The link's `created_by` is the provenance of the change that made
the title appear.

In the same way, when a node's `markdown.path` is set, every row whose `target_key` is the path
key of that path, or of any ending of it that still has a `/`, each with or without `.md` and with
or without a leading `/` or `./`, becomes a `mentions` link to the node: setting `Work/Projects/Plan.md` resolves rows waiting for
`work/projects/plan`, `projects/plan` and `projects/plan.md`.

Since which node is nearest depends on paths (7.2), setting a node's `markdown.path` also
resolves its own body's links again (7.1), and those of every node with a `mentions` link to
another node of the same title key, when this node is nearer to it than the node it points at.
An import that writes a note before the note nearest to its links ends as if it had written them
in the other order.

### 7.4 Renaming

When a node's title changes from *old* to *new*, every node with a `mentions` link to it
(other than itself) has each `[[old]]` in its body rewritten to `[[new]]`, keeping any
`#heading`, `|label` and `!`: `[[Old#Q4|see]]` becomes `[[New#Q4|see]]`. Destinations are
compared by title key. Links written by id are left as they are. Each rewritten node gets a new
`plain`, `updated_at`, `updated_by` (the provenance of the rename) and a history row; its links
do not change. This keeps every body readable as Markdown with the current titles.

### 7.5 Deleting

When a node is deleted, each node with a `mentions` link to it (other than itself) gets a row in
`unresolved_links` for the deleted title, so the link comes back if a node with that title is
created. The links, tags and properties of the deleted node go with it (foreign keys). From
schema version 3, the change that deletes it keeps its properties in its `detail` (17.1), so an
undo or a restore puts them back.

### 7.6 References to other spaces

Links do not cross spaces: every row of `links` is between two nodes of this `knode.db`. A body may
still point at a node of another space, with a **reference**:

```
[[knode:<space id>/<node id>|text]]
```

- `<space id>` is the `id` of the other space's `manifest.json` and `<node id>` the id of the node
  there, both ULIDs. A reader accepts them in lower case; a writer uses upper case. In a table the
  bar is escaped, `\|`, as in any `[[link]]`.
- `text` is what the author wrote. A writer never puts there the title of the target or the name of
  its space unless the author wrote them: the body of a shared space is read by people who may not
  read the other one. A reference without text is shown as `…`.
- The kind of a reference is `refers-to`. The name is reserved: a space does not define it (18.1),
  and it is not a row of `link_kinds`.

**It is only text.** A reference makes no row in `links` or in `unresolved_links`, and steps 2 to 4 of
7.1 skip it. Its target may be on no device of the reader, so a missing one is not an error. It
travels, merges and has history as the body does. Renaming or deleting the target changes nothing in
the body, and nothing is written in the other space: it has no backlink. Its plain text (section 8)
is `text`, without the ids, inside code too.

**Writing.** People and agents write `[[Space name:Title]]`, or `[[Space name:<node id>|text]]`. When a
writer adds one to a body, it is stored as a reference if

1. the destination resolves to nothing in this space (7.2) and is not the name of an attachment of the
   node: a title with a colon wins; and
2. reading it as a space name and a title, at each of its colons, it names exactly one node in all the
   other spaces that the one who writes may read on this device. Names and titles are compared by
   title key; a title with a `#` that names no node is tried again without what follows it.

The text is what follows the bar, or else the title as it was typed. When the destination names no
node or several, it stays as typed, a `[[link]]` as any other. So does one that the body had before
the change: another writer, who may read other spaces, left it so.

**Reading.** A reference is resolved each time it is read, for one reader, against the spaces that
reader may read on this device: a person, every space there; an agent, those where its level is `read`
or `write` (section 16). It resolves when the space with that id is one of them and has the node.
Then the reader may be shown the current title, the space, and a way to go there.

When it does not resolve, the reader is shown `text` alone, unlinked, and nothing tells why: no access,
a deleted node, an unknown id and a space that is not on the device look the same. For an agent this
holds for everything Knode answers, such as bodies, history, search results, exports and errors, and
the ids are left out as well. A Loro document (section 21) has them, so agents are not given its updates.

An agent that writes back a body in which references were hidden from it does not remove them. Where
their text is still in the new body, between the same text as before, the writer that stores the body
puts the references back.

**Exporting** to Markdown writes the references the one who exports can follow as they are stored, and
only the text of the others. A live Markdown folder (`markdown.folder`, 15.1), which may be read back,
has all of them as they are stored.

## 8. Plain text

`nodes.plain` is the text of the body as a person reads it, without Markdown syntax. It is
extracted when the body is written, and is what the full-text index searches.

- Kept: the text of headings, paragraphs, list items, block quotes, table cells, footnote
  definitions, inline code and code blocks; the text of links (the label of a `[[link]]`, or its
  destination when it has none; of a reference to another space (7.6), its text, or `…` when it has
  none, never its ids); the description of images.
- Dropped: Markdown markup, raw HTML, link and image URLs, task list markers, thematic breaks.
- Each block (paragraph, heading, list item, code block, table row, footnote definition) is one
  line; lines are joined with `\n`. Inside a block, runs of whitespace (including soft and hard
  line breaks) become one space. Table cells of a row are joined with a space. Empty lines are
  dropped.

For example:

```markdown
# Plan

Ship **v0.1**, see [[Roadmap|the roadmap]].

- [x] Spec
- [ ] Code
```

has the plain text:

```text
Plan
Ship v0.1, see the roadmap.
Spec
Code
```

## 9. Full-text search

From schema version 5, `nodes_fts` is created as:

```sql
CREATE VIRTUAL TABLE nodes_fts USING fts5 (
    title, plain, markdown_path,
    content = 'nodes_fts_content', content_rowid = 'seq',
    tokenize = 'unicode61 remove_diacritics 2',
    prefix = '2 3'
);
INSERT INTO nodes_fts (nodes_fts, rank) VALUES ('rank', 'bm25(5.0, 1.0, 2.0)');
```

- **Tokens** are Unicode words, compared without case or diacritics: `cafe` finds `Café`.
  Path separators and dots delimit tokens: `DEPLOY.md` and `deploy` find a node imported from
  `Projects/DEPLOY.md`. Query words may match across the three columns.
- **Prefix indexes** of 2 and 3 characters make search-as-you-type fast.
- **Ranking** is BM25: title weight 5, plain text weight 1, path weight 2. The ranking is stored
  in the table (`rank` option), so `ORDER BY rank` uses it.
- **Only the path property is indexed.** Other property values remain outside full-text search.
- **Kept in step by triggers** on nodes and `markdown.path`, defined in migration 5 in the
  appendix. Adding, changing or removing a path updates the index in the same transaction.
  Deleting a node removes its entry before the foreign-key cascade removes its path.
  A writer MUST NOT otherwise write to `nodes_fts`;
  `INSERT INTO nodes_fts (nodes_fts) VALUES ('rebuild')` rebuilds it from `nodes_fts_content`.
  Before schema version 5 it is rebuilt from `nodes` and uses weights 5 and 1.

**Querying (recommended).** The reference library turns the words people type into an FTS5
query where each word is quoted (so `AND`, `-` or `*` are words, not operators), every word is
required, and the last word is a prefix unless the query ends with a space:
`knode format` becomes `"knode" "format"*`. Results come from

```sql
SELECT rowid, snippet(nodes_fts, -1, '**', '**', '…', 16), rank
FROM nodes_fts WHERE nodes_fts MATCH ?1 ORDER BY rank LIMIT ?2
```

joined to `nodes` afterwards. Querying `nodes_fts` alone lets FTS5 sort by rank itself and run
`snippet()` only on the rows returned, which keeps a search of 10,000 nodes under 10 ms.
Snippets mark matches with `**` (Markdown bold) and cuts with `…`.

From schema version 4, search by meaning and hybrid search, which ranks words and meaning
together, are in section 19.

## 10. Provenance

Every write records who made it and from where:

- **Who:** `actor_kind` and `actor`. A person is `person` with their name; an agent is `agent`
  with a stable, lower-case name (`claude-code`, `codex`, `gemini-cli`, `cursor`); Knode's
  own changes (such as a migration that rewrites data) are `system` with actor `knode`.
- **From which conversation:** `session`, such as the session id of the agent conversation.
- **From where:** `source`, such as the project folder an agent worked in, a file path, or a URL.

A writer looks up the row with the same four values and inserts it if missing; nodes
(`created_by`, `updated_by`), links (`created_by`) and history (`changed_by`) point at it.

From schema version 3, an agent that writes through Knode Service is recorded with the name of
the agent its key belongs to, not a name it gives for itself (16.7), and every write is also a
row of `changes` (17.1).

## 11. History

Every change to a node adds one row to `history`, in the same transaction as the change:

- creating a node adds a `create` row with the new node;
- changing its kind, title, body or tags adds an `update` row with the node after the change,
  including bodies rewritten by a rename (7.4); a change that leaves every field as it was adds
  nothing;
- deleting it adds a `delete` row with the node as it was.

History rows are never changed, with one exception: a **run of session updates**. When an agent
with a session (a provenance with `actor_kind = 'agent'` and a non-empty `session`) updates a
node, and the node's newest `history` row is an `update` row with exactly the same provenance
row, a writer may replace that row instead of adding one: in the same transaction, delete it and
add the new `update` row, which gets a new `seq`. This keeps one row per run when an agent keeps
rewriting the same node, such as a conversation captured while it grows, where every version
is contained in the next one.

- `create` and `delete` rows are never replaced.
- A row written by any other provenance (a person, another agent or another session) ends the
  run: it and the row before it stay.
- So the newest row of a node always holds the node as it is now, and the version that anyone
  else changed is always in the history, ready to be restored.

A writer chooses when to replace; Knode does it for conversations it captures. Readers need
nothing new: `history` keeps the same shape and order.

The history of a deleted node stays. In schema versions 1 and 2, link changes made by hand are
not part of the history; links carry their own provenance. From schema version 3, every row
belongs to a change (a replaced row's change is replaced with it), links made or removed by hand
are kept in `link_history`, and changes can be undone (section 17).

## 12. Writing a node, step by step

Each write is one SQLite transaction, so a failed write changes nothing.

**Create.**

1. Check the kind, title and tags (section 5). Make a new ULID.
2. Read the body: plain text (section 8) and `[[links]]` (section 6).
3. Find or add the provenance row.
4. Insert into `nodes` with `created_at = updated_at = now` and
   `created_by = updated_by = provenance`; insert its tags and properties.
5. Apply its links (7.1), then resolve links waiting for its title (7.3).
6. Add a `create` row to `history`.

**Update.** Compare each new field with the current one and stop if nothing changes. Write the
changed fields (a new title also writes `title_key`; a new body also writes `plain` and applies
its links), set `updated_at` and `updated_by`, add an `update` row to `history` (or replace the newest one,
for a run of session updates, section 11), and on a new
title rewrite the nodes that link here (7.4) and resolve links waiting for it (7.3).

**Delete.** Turn the mentions of the node into unresolved links (7.5), add a `delete` row to
`history`, then delete the row from `nodes`.

**Import.** A node written elsewhere, such as a Markdown export of another space, MAY be created
keeping its `id`, `created_at`, `updated_at`, `created_by` and `updated_by`, so every copy of a
note has the same id, dates and authors. It is created as above, with these values in `nodes`
instead of the new ULID, `now` and the writer's provenance, and only when no node in `nodes` has
that id (an id that only `history` has, such as a node deleted here, is created again as a
recovered node is, 17.5). `updated_at` MUST NOT be earlier than `created_at`. The `history` row,
and from schema version 3 the `node.create` change, are those of the import: made `now`, with the
provenance of whoever imported it. So the node says who wrote it and when, and its history says
who brought it into this space and when.

**From schema version 3**, each of these writes also adds its row to `changes` first (17.1), and
points its `history` rows at it; a delete also adds a `link_history` row for each of the node's
links other than `mentions` (17.3).

**From schema version 4**, attachments written with a node are added before its links are read
(20.3), so `![[name]]` resolves to them; a writer that uses Loro writes the body through the
node's Loro document (21.4); and the triggers of migration 4 drop the node's embedding chunks
when its text changes (19.4) and mark its Loro document as behind when a body is written without
Loro (21.5).

## 13. Versions and migrations

Two numbers describe a space:

- **The format version**, `format` in `manifest.json`: the major version of this
  specification. It changes only when a reader of the old version could not safely read the
  new one. This document is format `0`.
- **The schema version**, `PRAGMA user_version` of `knode.db`: how many migrations have run.
  This document describes schema version `7`.

**Migrations** are numbered from 1. Migration *n* takes the database from schema version *n − 1*
to *n*. Version 0 is an empty database; migration 1 creates the tables of version 1, migration 2
adds `properties`, migration 3 adds settings, folders, agents, grants and changes, and migration 4
adds link kinds, views, embeddings, attachments and Loro documents. Migration 5 extends the
search index with imported Markdown paths, migration 6 adds the tables of sync, and migration 7
makes the title keys again. All are in the appendix.

| Migration | Schema version | What it does |
|---|---|---|
| 1 | 1 | Creates `settings`, `provenance`, `nodes`, `tags`, `links`, `unresolved_links`, `history` and `nodes_fts` |
| 2 | 2 | Adds `properties` (5.9) |
| 3 | 3 | Adds `folders` (15), `agents`, `agent_keys` and `grants` (16), `changes` and `link_history`, and `change_id` and `restored_from` to `history` (17). Makes every existing version a change of its own |
| 4 | 4 | Adds `link_kinds`, `views`, `positions` and `view_groups` (18), `embedding_models` and `embedding_chunks` (19), `blobs` and `attachments` (20), `loro_docs` and `loro_peers` (21), and the triggers `embedding_chunks_stale` and `loro_docs_body`. Changes no data |
| 5 | 5 | Rebuilds the derived full-text index with `markdown.path`, adds the `nodes_fts_content` view and path triggers. Changes no notes, metadata or history |
| 6 | 6 | Adds the tables of sync (5.10). Changes no notes, metadata or history |
| 7 | 7 | Makes `title_key` again in Unicode NFC (7.2), which SQL cannot do, and resolves the links that changes. Changes no notes, metadata or history |

**Moving to schema version 3.** Migration 3 only adds, as the rules below require:

- Nothing written before it changes meaning. Every existing `history` row becomes one change,
  numbered like the row, with the row's time, provenance and operation (`node.create`,
  `node.update` or `node.delete`); this records what was already there, so it is not a
  `system` change.
- A space with no `space.icon`, `capture.enabled` or folders behaves as in version 2: no icon,
  capture on, captured conversations go to the default space.
- A space with no agents and no grants is invisible to every agent (16.6). An implementation
  that upgrades from a version without keys SHOULD offer the person to connect the agents
  already set up and to give them the access they had, rather than give it silently.
- Readers of schema version 2 or older refuse a space at version 3 (step 2 below), so no older
  writer can write to it without adding changes.

**Moving to schema version 4.** Migration 4 only adds tables and triggers, and changes no row:

- It creates only ordinary tables, so it runs with or without sqlite-vec. The vector tables are
  created later, by the writer that embeds (19.4).
- A space at version 4 with no rows in the new tables behaves as at version 3: no kinds of link
  beyond the built-in ones, no views (a graph is laid out from nothing), no embeddings (search by
  words only), no attachments, and no Loro documents (every body is written whole). Each is filled
  when it is first used; nothing needs converting.
- `answers`, `contradicts` and `canvas` become built in; spaces of earlier versions have no links
  or nodes of these kinds unless a writer made them, and those keep their meaning.
- Readers of schema version 3 or older refuse a space at version 4, so no older writer can leave
  embedding chunks or Loro documents out of step without the triggers.

**Moving to schema version 5.** Migration 5 replaces only derived search data. Notes,
properties, provenance and history are unchanged; existing paths become searchable immediately.
The rebuild and trigger changes run in the migration transaction, so a failure leaves the old
index and schema version intact. Readers supporting at most schema 4 refuse the upgraded space.

**Moving to schema version 6.** Migration 6 only adds tables, and changes no row of the others. In a
space that has changes it leaves the row `residue` in `sync_state`: programs of before this version
did not write over what they deleted.

From this version a writer SHOULD use `PRAGMA secure_delete = ON`. After every purge, once its
transaction is committed, it SHOULD rebuild the full-text index
(`INSERT INTO nodes_fts (nodes_fts) VALUES ('rebuild')`), which otherwise keeps words of the deleted
node, and truncate the journal (`PRAGMA wal_checkpoint(TRUNCATE)`). In a space with the row `residue`
it SHOULD also run `VACUUM` between the two, and remove the row only when all of it worked. Whatever
its value, the row says that something is still to be cleared.

**Moving to schema version 7.** The SQL of migration 7 takes out of `unresolved_links` what was never
a link that waits. Then, in the same transaction, a program:

1. Makes `title_key` of every node again from its `title`, and `target_key` of every row of
   `unresolved_links` from its `target` (7.2). Two rows of a node that get the same key become one.
2. Turns every row of `unresolved_links` that a node now answers into a `mentions` link (7.3).
3. If any key, or any `markdown.path`, was not in NFC, SHOULD resolve the links of every body again:
   one that had a single node to point at may have an older or a nearer one now.

A new link takes the time and the provenance of the last change of the node it is in. No change is
recorded: keys and `mentions` links are derived from titles and bodies, which stay as they were. In
most spaces nothing but the version is different.

A program of an older version that had the space open goes on writing keys as before. So when a space
at version 7 is opened and a `title_key` is not in NFC, a writer SHOULD do the three steps again.

When a space is opened:

1. If `format` is not supported, refuse to open it.
2. If `user_version` is greater than the newest version the reader knows, refuse to open it:
   it was written by a newer version, and writing to it could lose data.
3. Check `settings.space.id` against the manifest's `id` (section 2), and refuse to open it when they
   differ. `settings` is there from schema version 1. A database at version 0 is a creation that did
   not finish, and is refused too. Until here nothing was written.
4. If `user_version` is lower, run each missing migration in order, each in its own
   transaction that also sets `user_version` to its number. A migration that fails rolls back
   and leaves the space at the version before it.

Rules for later versions:

- Within format 0, a new schema version only adds: tables, columns with defaults, indexes,
  settings keys, node and link kinds. Derived indexes may be rebuilt without recording a data
  change; original notes, metadata and history MUST be preserved. Older data stays valid.
- A migration that must change existing data records it as provenance `system`/`knode`.
- Each new schema version is described in this document's next revision, with its migration as
  SQL, before an implementation ships it.
- Version 1.0 starts from the schema of the last format 0 version, and writes `format` as `1`, once:
  the number says that the promise of 1.0 holds for the space
  ([freeze-1.0.md](freeze-1.0.md)). It is the one time `format` changes although the data does not.

## 14. Reserved for later versions

These are part of the design but not of version 0 yet. Readers of version 0 MUST leave them as
they are.

| What | Where | Planned |
|---|---|---|
| Compaction of old versions | `history` (17.7) | later |

How devices exchange changes, and with what keys, is in [sync-0.md](sync-0.md); what each device keeps
for it is in 5.10. Nothing of it is in `sync/` or `manifest.json`: names there that version 0 does not
define stay reserved.

Attachments (section 20), embeddings (section 19), saved positions (section 18) and the Loro
documents of node bodies (section 21) were reserved here until schema version 4.

## 15. Space settings and folders

Added in schema version 3. Each space keeps its own settings and the list of folders that feed
it, so a space read on another machine, or by another implementation, behaves the same.

### 15.1 Settings

Settings live in the `settings` table (5.1). This version defines these keys,
and `embedding.model` (19.2):

| Key | Value | When absent |
|---|---|---|
| `space.id` | The `id` from `manifest.json` (5.1) | Never absent |
| `space.icon` | The icon of the space: one emoji, such as `🌱` | No icon: readers show their default icon |
| `capture.enabled` | `on` or `off`: whether conversations captured from agents are written to this space at all (15.5) | `on` |
| `markdown.folder` | A folder, recorded as in 15.3, where the implementation keeps a `.md` file of every node, one way, from the space to the folder ([decision 0006](https://github.com/knodemd/handbook/blob/main/decisions/0006-markdown.md)). Files it did not write there are never changed or removed | No live Markdown folder |
| `recordings.summaries` | `on` or `off`: whether recordings are summarised once they are transcribed. Only `off` turns it off | `on` |
| `photos.location` | `on` or `off`: whether photos keep where they were taken. Only `off` turns it off | `on` |
| `photos_library.icloud` | `on` or `off`: whether photos that are only in iCloud are downloaded. Only `on` turns it on | `off` |
| `storage.warn_at` | The size of the space, in bytes, past which a writer warns before it adds more; `0` never warns | The writer decides (Knode: 10 GB) |
| `calendar.options` | What is kept of calendars: JSON, `{"days_back": 30, "days_ahead": 14, "attendee_emails": false}` | The writer decides |
| `capture.others`, `capture.folder.<id>` | On this device, whether conversations are captured into a space other people have. They never leave the device, and another program keeps them as they are | Nobody else has the space |
| `capture.since` | On this device too: since when conversations are captured | Every conversation is |
| `markdown.import.paths`, `reading.readwise.synced` | What an importer keeps to go on where it stopped. Only that importer writes them | It starts from the beginning |
| `media.discarded.<id>` | The files of a node the person chose not to keep (20.6) | None |
| `x.<program>.<name>` | Anything a program keeps for itself (5.9) | The program decides |
| `source.<id>` | A connector that brings things into the space on its own, such as a chat app or a mailbox, and what the person chose for it: JSON, as below | Not connected |

- The **name** of a space stays in `manifest.json` (section 2), so a list of spaces can be shown
  without opening each database. Renaming a space rewrites the manifest; it is not a setting.
- An absent key has the default above. A writer SHOULD NOT write a key only to store its
  default.
- A value a reader does not understand (an icon that is not one emoji, a `capture.enabled` that
  is not `on` or `off`) is treated as the default and kept as it is. For `capture.enabled`, any
  value other than `on` means the same as `off` for a writer of captured conversations: when in
  doubt, nothing is captured.
- Every change to a setting is recorded as a change (17.1) with action `settings.set`, the key
  as `subject` and `{"value": ...}` as `detail`.

In `source.<id>`, `<id>` is the id of a source: 1 to 48 lower case letters, digits and `-`, starting
with a letter, such as `source.apple-mail`. The value is a JSON object:

| Field | Type | Meaning |
|---|---|---|
| `on` | boolean | Whether it runs. `false` while the person has it paused |
| `history` | string | `from-today` or `everything`: what it brings in from before it was connected |
| `connected_at` | integer | When it was connected (section 3) |
| `since` | integer | The start of that day in the person's time zone. With `from-today`, nothing older is brought in |
| `exclude` | array, optional | The chats, folders or channels that are never read, each `{"id", "name"}` |
| `include` | array, optional | For a source that reads only what the person picks, such as albums: what was picked, each `{"id", "name"}` |
| `media_max_mb` | integer, optional | The largest photo or file it downloads, in megabytes; `0` for none. When absent, the connector decides |

For example, `source.whatsapp-mac`:

```json
{"on": true, "history": "from-today", "connected_at": 1798099200000, "since": 1798066800000,
 "exclude": [{"id": "34600000000-1600000000@g.us", "name": "Family"}]}
```

- A value a reader does not understand means that the source is off, and is kept as it is. Fields a
  reader does not know do not make the value unreadable.
- How far a connector of `source.<id>` has read, when it last ran and its errors belong to a machine:
  they MUST NOT be stored in its value. Neither are passwords, tokens or keys.

### 15.2 folders

The folders on disk that feed the space: projects whose conversations are captured into it,
folders of notes it imports, and folders where an agent keeps its sessions.

| Column | Type | Meaning |
|---|---|---|
| `id` | TEXT, primary key | The folder's id, a ULID |
| `kind` | TEXT | What the folder is (below) |
| `path` | TEXT | Where it is, as recorded in 15.3 |
| `capture` | TEXT | `on` or `off`. Default `on` |
| `rules` | TEXT | A JSON object with the rules of 15.4. Default `{}` |
| `created_at` | INTEGER | When it was added, ms UTC |
| `created_by` | INTEGER | The provenance of the change that added it |
| `updated_at` | INTEGER | When it last changed, ms UTC |
| `updated_by` | INTEGER | The provenance of the last change |

`(kind, path)` is unique. Kinds follow the naming rule of node kinds (5.3). This version defines:

| Kind | Meaning | `capture = off` means |
|---|---|---|
| `project` | A folder people and agents work in, such as a code repository. Conversations held in it, or in any folder inside it, are captured into this space (15.5). The project it holds the files of is the `project` node its `project` rule names (15.4), or, without that rule, the `project` node of the same name (5.3) | Nothing from conversations held in it is stored, in this space or any other |
| `notes` | A folder of Markdown files whose notes are imported into the space ([decision 0006](https://github.com/knodemd/handbook/blob/main/decisions/0006-markdown.md)) | The folder is not read |
| `agent` | A folder where an agent keeps its sessions, read by capture in addition to the agent's usual folders. `rules.agent` names the agent | The folder is not read |

- A reader MUST keep folders of kinds it does not know, and MUST NOT act on them.
- A folder that does not exist on the machine reading the space is kept and skipped, not an
  error. An app MAY show it as missing.
- Folders are only added, changed and removed by a person (16.6). Each such change is
  recorded as a change (17.1) with action `folder.set` or `folder.remove` and the folder's `id`
  as `subject`. Removing a folder deletes its row; nothing already captured or imported from it
  is removed.

### 15.3 Paths across machines

A space moves between machines (sync, a copy, a backup), and the same project usually sits under
a different home folder on each one. Paths are recorded so they still match there.

**Recording.** A path is first made absolute and normal: `/` separators (a Windows drive is
written `C:/...`), no `.` or `..` parts, no trailing `/`, Unicode NFC. Symbolic links are not
resolved: the path is the one the person chose. Then:

- a path inside the home folder of the person who adds it is stored relative to it, starting with
  `~/`, such as `~/Developer/knode`; the home folder itself is `~`;
- any other path is stored absolute, such as `/Volumes/Work/site`.

**Matching.** To find the folder a local path belongs to, the local path is recorded the same
way, with the local home folder. A folder matches when the recorded local path equals its `path`,
or starts with its `path` followed by `/`. The comparison is exact (case-sensitive) on the
recorded text. When several folders match, the one with the longest `path` wins.

For example, on a machine whose home is `/Users/ada`, a conversation held in
`/Users/ada/Developer/knode/core` is recorded as `~/Developer/knode/core` and belongs to the
`project` folder `~/Developer/knode`; on another machine whose home is `/home/ada`, the same
folder matches `/home/ada/Developer/knode/core`.

### 15.4 Rules

`folders.rules` is a JSON object. A reader MUST keep keys it does not know and ignore them. This
version defines:

| Key | Value | Kinds | When absent |
|---|---|---|---|
| `include` | Array of glob patterns | `notes` | `["**/*.md"]`: every Markdown file |
| `exclude` | Array of glob patterns | `project`, `notes` | `[]`. For `notes`, matching files and folders are not read. For `project`, a conversation held in a matching folder is treated as if the project's `capture` were `off` |
| `agent` | An agent name, as in provenance (`claude-code`, `codex`) | `agent` | Required: a folder of kind `agent` without it is skipped |
| `project` | The id of the `project` node (5.3) the folder holds the files of | `project` | The folder holds the `project` node of the same name as its last part, the oldest by `created_at`, then id. A folder whose rule names a node that is gone, or is not a project, holds none |

`project` is written by the writer that adds the folder, not chosen by the person, and a writer
that changes a folder keeps it. Two different folders of the same name can then hold different
projects, such as `api` and `api (b)`, and a project keeps its folder when it is renamed. A writer
that starts recording it MAY first record the project each folder without the rule holds, as a
`system` change (17.1), so a project added later does not change it. The rule needs no schema
version: readers that do not know it keep it (above) and find the project by name, as before.

A writer that records `project` SHOULD also set the project's `project.folder` property (5.9) to
the folder's recorded path. When no folder holds a project any more, a writer adding a folder
SHOULD give that project only to the folder `project.folder` names, and give any other folder a
project of its own, so a folder removed and added again finds its project and its notes. A project
without `project.folder` MAY go to the first folder of its name.

Patterns are matched against the path relative to the folder, with `/` separators: `*` matches
any characters except `/`, `**` matches any number of folders (including none), and `?` matches
one character. A folder `node_modules` and everything in it is excluded by `node_modules/**`.

### 15.5 Capture routing

When capture finds a conversation, it decides where it goes from the folder the conversation was
held in (for an agent session, its working directory) and the folders of every space the
implementation knows (for Knode Service, its list of spaces):

1. Find the `project` folders, in all those spaces, that match the conversation's folder (15.3),
   and keep the most specific ones: those with the longest `path`. The same path may be a
   project of more than one space.
2. If there are any, the conversation is written to each of their spaces where the folder's
   `capture` is `on`, the folder is not excluded by its `rules`, and the space's
   `capture.enabled` is `on`. If none of them qualifies, the conversation is **not stored
   anywhere**: capture off for a project means nothing of it is kept, not that it goes
   somewhere else.
3. If no `project` folder matches and the conversation was read from an `agent` folder of a
   space (with `capture` on), it goes to that space; otherwise to the default space of the
   implementation (for Knode, `default_space` in its configuration). In both cases only if that
   space's `capture.enabled` is `on`.

An implementation MAY also wait before it stores conversations in a new space, so that nothing is
captured before the person had a say: one where `capture.enabled` is absent and that has no folder
and no node. Once the space has any of these, or the person has set it up, the rules above hold
again. Other programs need not know that it waits.

Within a space, a conversation held in a `project` folder is part of the project that folder holds
the files of (5.3): the writer makes a `part-of` link from the conversation to the project of the
most specific `project` folder of that space that matches. A writer MAY make it later, such as
when a folder is added after its conversations were stored. It MUST NOT make it for a conversation
that is already `part-of` another node, or whose `link_history` has any `part-of` link from it:
someone chose otherwise.

A conversation that is not stored MUST NOT leave anything in any space: no node, no property,
no history row. An implementation MAY keep, outside every space, how far it has read each
session, so it does not read it again.

## 16. Agents, keys and grants

Added in schema version 3. Each agent proves who it is with its own key, and each space says
what each agent may do in it: nothing, read, or write. The model and its reasons are in
[decision 0008](https://github.com/knodemd/handbook/blob/main/decisions/0008-permissions.md).

### 16.1 The model

- An **agent** is a program that reads and writes spaces through Knode Service, such as Claude
  Code connected with `knode mcp`. The same program connected twice (say, for work and for
  personal projects) is two agents, each with its own key.
- A **key** is a secret the agent presents when it connects. Spaces only hold its
  **fingerprint**; the key itself never goes into a package (16.2).
- A **grant** gives one agent one level in one space: `none`, `read` or `write`. The space is the
  one that holds the row. An agent without a grant in a space has `none` there.
- **People are not agents.** The app and the CLI act for the person who owns the spaces and are
  not limited by grants. Only a person adds agents, issues and revokes keys, and changes grants.

### 16.2 Keys

- **Making a key.** A key is 32 bytes from a cryptographically secure random generator, written
  as `knk_` followed by 64 lower-case hexadecimal digits. Knode Service makes one when a person
  connects an agent (for example with `knode connect claude-code`) and when a key is rotated.
- **Fingerprint.** The fingerprint of a key is `sha256:` followed by the lower-case hexadecimal
  SHA-256 of the key's text (UTF-8, including `knk_`). The key
  `knk_0000000000000000000000000000000000000000000000000000000000000000` has the fingerprint
  `sha256:2d8e7ee0d1fd2f7fa95d62fff7405c54a6c86833c447fe84c53f2de800dfb3a1`. A key has 256
  random bits, so a plain hash is enough to make the fingerprint useless for finding the key;
  no salt or slow hash is needed.
- **Where keys live.** A key is stored only on the machine where it was made, outside every
  package: in the system's credential store (the Keychain on macOS, the Secret Service on
  Linux), or, where there is none, in a file under `$KNODE_HOME` that only its owner can read.
  An implementation MUST NOT write a key into a package (its database, manifest, `blobs/`,
  `sync/` or any other file), into a log, or into an export. Packages are synced and shared;
  fingerprints are safe to share, keys are not.
- **Rotating a key.** A new key is made, its fingerprint added, and the old one revoked, in one
  change (17.1). The agent keeps its id, name and grants.
- **Revoking a key.** Its row gets `revoked_at` and `revoked_by`; the row is never deleted, and a
  revoked fingerprint never becomes valid again. Removing an agent is revoking all its keys and
  setting its grants to `none`; the agent's row stays, so its past changes still have a name.
- **Copying to spaces.** When an agent is given a grant in a space, Knode Service writes the
  agent's row and the fingerprints of its keys into that space. When a key is revoked, it writes
  the revocation into every space it knows that lists the key. A space that is synced or copied
  carries the revocation with it, so a key revoked on one machine is refused on every machine
  that opens the space.

### 16.3 agents

| Column | Type | Meaning |
|---|---|---|
| `id` | TEXT, primary key | The agent's id, a ULID. The same in every space the agent has a grant in |
| `name` | TEXT, unique | The agent's name, used as `provenance.actor` for its changes (16.7). Follows the naming rule of node kinds (5.3), up to 64 characters. Never changes |
| `kind` | TEXT | The program, as in provenance: `claude-code`, `codex`, `gemini-cli` |
| `created_at` | INTEGER | When it was added to this space, ms UTC |
| `created_by` | INTEGER | The provenance of the person who added it |

The first agent of a kind is usually named after it (`claude-code`); a second one gets another
name (`claude-code-work`). Rows are never deleted.

### 16.4 agent_keys

| Column | Type | Meaning |
|---|---|---|
| `fingerprint` | TEXT, primary key | The key's fingerprint (16.2) |
| `agent_id` | TEXT | The agent the key belongs to |
| `created_at` | INTEGER | When the key was made, ms UTC |
| `created_by` | INTEGER | The provenance of the person who connected the agent |
| `revoked_at` | INTEGER, or NULL | When the key was revoked, ms UTC; NULL while it is valid |
| `revoked_by` | INTEGER, or NULL | The provenance of the person who revoked it |

Indexed by `agent_id`. An agent may have more than one valid key, such as one per machine.

### 16.5 grants

| Column | Type | Meaning |
|---|---|---|
| `agent_id` | TEXT, primary key | The agent |
| `level` | TEXT | `none`, `read` or `write` |
| `updated_at` | INTEGER | When the level was set, ms UTC |
| `updated_by` | INTEGER | The provenance of the person who set it |

No row and `none` mean the same; a row with `none` records that access was taken away. `write`
includes `read`.

### 16.6 What Knode Service checks

**When an agent connects**, it presents its key. Knode Service computes the fingerprint and looks
for it among the agents of its machine. A connection with no key, or with a key it does not
know, is refused: the agent is told to connect with `knode connect`.

**On every call**, not once per connection, so that a revocation or a lower grant takes effect
on the next call, and for every space the call names, lists or searches:

1. The fingerprint MUST be in the space's `agent_keys`, for the same agent, with `revoked_at`
   NULL. Otherwise the agent's level in that space is `none`.
2. The level is the agent's row in `grants`, or `none` when there is none.
3. With `none`, the space is **invisible**: it is left out of every list, search and
   notification, and a call that names it fails exactly as for a space that does not exist,
   with the same error and message. An agent cannot tell a space it may not see from one that
   is not there.
4. With `read`, calls that read are allowed and calls that write fail with a permission error.
5. With `write`, calls that read and calls that write are allowed.

| Level | Allowed calls (socket methods of Knode Service, and the MCP tools on top of them) |
|---|---|
| `none` | Nothing. The space is invisible |
| `read` | `node.get`, `links.from`, `links.back`, `search`, `recent`, `history`, reading properties, and `subscribe` notifications for the space |
| `write` | Everything `read` allows, plus `node.create`, `node.update`, `node.delete`, `link.create`, `link.delete`, setting and removing properties, undo (17.4) and restore (17.5) |

Whatever its level, an agent MUST NOT be able to create a space, change settings (15.1) or
folders (15.2), add agents, issue or revoke keys, change grants, or purge history (17.7). These
are for people only.

From schema version 4, `read` also allows reading link kinds, views, positions and attachments,
and searching by meaning; `write` also allows defining link kinds, changing views and positions,
and attaching and removing files. Purging blobs (20.5) is for people only.

### 16.7 Provenance of agents

A change made by an agent is recorded with `actor_kind = agent` and, as `actor`, the `name` of
the agent its key belongs to (16.3), never a name the client gives for itself. `session` and
`source` are filled as before (section 10). A provenance row whose `actor_kind` is `agent` and
whose `actor` equals an agent's `name` belongs to that agent, including rows written before the
agent had a key: an agent named `claude-code` owns the changes `claude-code` made before schema version 3.

### 16.8 What is logged

- **In the space:** every write is a change (17.1) with the provenance of whoever made it, and
  every change to agents, keys and grants is a change too: `agent.add` (subject: the agent id),
  `agent.key.add` and `agent.key.revoke` (subject: the fingerprint), and `grant.set` (subject:
  the agent id, detail: `{"level": "read", "previous": "none"}`).
- **On the machine, outside every space:** Knode Service keeps an access log under
  `$KNODE_HOME`, with one entry per call: the time, the agent's id, the space's id, the method,
  and the outcome (`allowed`, `denied` or `invisible`). The log MUST NOT contain keys, node
  content or search queries. Reads are not recorded in the space: it is synced and shared, and a
  record of every read would grow without end.

### 16.9 What grants do not do

Grants decide what an agent can do **through Knode Service**. They are not a sandbox: a program
that runs as the person can read the package directly, or run the `knode` CLI, which acts for the
person. Grants keep each agent to the spaces it was given and record what it did; keeping a
program away from the files is the operating system's job. Whoever can write to a package can
also change its grants; a package is protected by who can reach it, and, from v0.4, by
encryption.

## 17. Change history and undo

Added in schema version 3. Every change to a node or a link is kept, with who made it and when,
so any of them can be undone and traced. Undo never deletes history: it is one more change.

### 17.1 changes

One row per change: one write that a person or an agent asked for, made in one transaction.
Every row that a change adds to `history` and `link_history` points at it.

| Column | Type | Meaning |
|---|---|---|
| `id` | INTEGER, primary key, autoincrement | Order of the change in the space; it only grows |
| `changed_at` | INTEGER | When, ms UTC |
| `changed_by` | INTEGER | The provenance of the change |
| `action` | TEXT | What was done (below) |
| `subject` | TEXT, `''` for none | What it was done to: a node id, a folder id, an agent id, a setting key, a fingerprint |
| `undoes` | INTEGER, or NULL | For an `undo`, the change it undoes |
| `detail` | TEXT | A JSON object with details of the action. Default `{}` |

Indexed by `(subject, id)`, `undoes` and `changed_at`. Actions use the naming rule of kinds with
`.` between parts. This version defines:

| Action | Subject | Made when |
|---|---|---|
| `node.create` | The node | A node is created (with its properties, links and tags) |
| `node.update` | The node | A node's kind, title, body or tags change. A rename's rewritten bodies (7.4) are part of the same change |
| `node.delete` | The node | A node is deleted. `detail` keeps its properties (below) |
| `node.restore` | The node | A node is put back to an earlier version, or recovered after a delete (17.5) |
| `node.purge` | The node | A node and its history are erased (17.7) |
| `link.create` | The source node | A link is made by hand |
| `link.delete` | The source node | A link is removed by hand |
| `undo` | The subject of the undone change | A change is undone (17.4) |
| `import` | `''` | Many nodes are written at once, such as an import of Markdown files |
| `settings.set` | The key | 15.1 |
| `folder.set`, `folder.remove` | The folder | 15.2 |
| `agent.add`, `agent.key.add`, `agent.key.revoke`, `grant.set` | 16.8 | 16.8 |
| `migrate` | `''` | A migration rewrites data (section 13), with provenance `system`/`knode` |
| `link_kind.set`, `link_kind.remove` | The kind | 18.1 (schema version 4) |
| `view.set`, `view.remove` | The view | 18.3 (schema version 4) |
| `attachment.add`, `attachment.remove` | The node | 20.3 (schema version 4) |
| `blobs.purge` | `''` | 20.5 (schema version 4) |
| `project.move` | The project | A project and what is part of it move to or from another space (17.8) |

A reader MUST keep and show actions it does not know. Setting or removing properties alone adds
no change (5.9): properties carry their own provenance, like links did before this version.

**Properties of deleted nodes.** Every change that deletes nodes (`node.delete`, an `undo` that
deletes a node it created, an `import` undone) keeps the properties each node had just before,
in its `detail` under `"properties"`, by node id: `{"properties": {"<node id>": {"<key>":
"<value>", ...}}}`. A node without properties has no entry, and the key is left out when no
deleted node had any. A writer adds the entry in the same transaction as the delete. Changes
written before this rule have no entry: their nodes come back without properties.

A writer at schema version 3 MUST add exactly one `changes` row for each write in this table, in
the same transaction as the write, and MUST point every `history` and `link_history` row the
write adds at it.

### 17.2 history, from schema version 3

`history` (5.7) gains two columns:

| Column | Type | Meaning |
|---|---|---|
| `change_id` | INTEGER | The change the row belongs to. NULL only in rows written before schema version 3, and migration 3 fills those |
| `restored_from` | INTEGER, or NULL | When the row puts back an earlier version (17.4, 17.5), the `seq` of the row whose content it restores |

Each row still holds the node **after** the change (or, for `delete`, just before it). The
**previous value** of a row is the row before it for the same node (the highest lower `seq` with
the same `node_id`); a `create` has none. `changed_at` and `changed_by` stay, equal to those of
the change.

### 17.3 link_history

Every link made or removed by hand, kept like the versions of nodes.

| Column | Type | Meaning |
|---|---|---|
| `seq` | INTEGER, primary key, autoincrement | Order of the row in the space |
| `change_id` | INTEGER | The change |
| `op` | TEXT | `create` or `delete` |
| `source_id` | TEXT | The link's source. Not a foreign key: history outlives the node |
| `kind` | TEXT | The link's kind |
| `target_id` | TEXT | The link's target. Not a foreign key |

Indexed by `change_id`, `(source_id, seq)` and `(target_id, seq)`.

- Only links of kinds other than `mentions` are recorded. `mentions` links come from bodies
  (section 7), and every body is already in `history`, so they can always be computed again.
- When a node is deleted, each of its links other than `mentions`, in either direction, gets a
  `delete` row in the same change, so the delete can be undone with its links.

### 17.4 Undo

To **undo** a change C is to make a new change U, with action `undo`, `undoes` set to C's `id`,
and the provenance of whoever asked for it, that puts back everything C touched as it was just
before C:

- **Each node C has a `history` row for.** Its version before C is its latest row with a lower
  `seq` than C's first row for it.
  - C created the node (no earlier row, or the earlier row is a `delete`): U deletes it.
  - C deleted the node: U creates it again, with the same id, from C's `delete` row, with
    the properties C kept for it (17.1), written with the provenance of U.
  - Otherwise: U updates it to its version before C.
  - The rows U adds that put back a version have `restored_from` set to the row they put
    back; a `delete` row added by U has none.
- **Each `link_history` row of C**, the other way round: a link C created is deleted if it
  still exists; a link C deleted is made again if both nodes exist, with the provenance of U.
- **Nodes are written as in section 12**, with one exception: a title put back by an undo does not
  rewrite the bodies that link to it (7.4), because the bodies C rewrote are put back from their
  own versions. Links from bodies (7.1) and links waiting for a title (7.3) are worked out as
  for any write.

Rules:

- **Conflicts.** If a node or link that C touched has been changed by a later change, the undo
  would overwrite someone's later work. A writer MUST NOT apply it without the person's
  confirmation; to an agent it fails with an error that names the later changes. Restoring a
  version (17.5) is the way to go back past later changes on purpose.
- **Once.** A change that has an undo (a change whose `undoes` is its id) that has not itself
  been undone MUST NOT be undone again. Undoing the undo redoes the change.
- **What can be undone:** changes with actions `node.create`, `node.update`, `node.delete`,
  `node.restore`, `link.create`, `link.delete`, `undo` and `import`, and, from schema version 4,
  `attachment.add` and `attachment.remove` (20.3). Any other change MUST NOT be undone through
  undo; settings, folders, agents, keys, grants, link kinds and views are simply changed again.
- **Nothing is removed.** Undo never deletes or changes rows of `changes`, `history` or
  `link_history`, except when a move is undone in the space the project went to (17.8).
- **Moves.** A `project.move` change, and an `undo` of one, MUST NOT be undone as above, in one
  space: a move is undone in both its spaces at once (17.8).

### 17.5 Restoring a version

To put a node back to an earlier version R (a row of its `history`) is to make a change with
action `node.restore` and the node as `subject`, which writes R's kind, title, body and tags as
an `update` row (a `create` row if the node is deleted now), with `restored_from` set to R's
`seq`. It is written as an ordinary update: a restored title renames, and rewrites the bodies
that link to the node (7.4).

**Recovering a deleted node** is restoring it to its `delete` row. The node keeps its id, so links
written by id and `[[links]]` waiting for its title come back (7.3). The links other than
`mentions` that the delete removed (the `delete` rows of `link_history` in the change that deleted
it) are made again when both nodes exist, and the properties that change kept for it (17.1) are
written again with the provenance of the restore.

### 17.6 Who changed what

The history of a node is its `history` rows joined to `changes` and `provenance`, and, for an
agent, to `agents` by name (16.7). For example, Ada writes a note, `claude-code` adds a line
in a session, and Ada undoes it:

`changes`:

| id | changed_by | action | subject | undoes |
|---|---|---|---|---|
| 41 | person `Ada` | `node.create` | `01M5B425TNF334HAF0FXPS05AZ` | |
| 42 | agent `claude-code`, session `5f1c...` | `node.update` | `01M5B425TNF334HAF0FXPS05AZ` | |
| 43 | person `Ada` | `undo` | `01M5B425TNF334HAF0FXPS05AZ` | 42 |

`history` of the node (`kind`, `title` and `tags` left out):

| seq | change_id | op | body | restored_from |
|---|---|---|---|---|
| 57 | 41 | `create` | `Beds: tomato, basil.` | |
| 58 | 42 | `update` | `Beds: tomato, basil. Add mint.` | |
| 59 | 43 | `update` | `Beds: tomato, basil.` | 57 |

The previous value of row 58 is row 57; row 59 says it puts back row 57, as part of a change that
undoes change 42 and was made by Ada.

### 17.7 Retention

- **Everything is kept by default.** A writer MUST NOT delete or change rows of `changes`,
  `history` or `link_history`, except to purge.
- **Purge.** A person, never an agent, MAY erase a node and all of its versions for good, for
  example after pasting a secret into it. Purging deletes the node if it exists, its rows in
  `history`, and the rows of `link_history` where it is the source or the target, removes its
  entry from the properties kept in the `detail` of earlier changes (17.1), empties the `detail` of
  its `attachment.*` changes, which has file names, and adds a change with action `node.purge` and the
  node as `subject`, holding no content. The `changes` rows of
  earlier changes stay: they hold no content. A purged node cannot be restored, and an
  undo that would need its versions MUST be refused. From schema version 4, purging a node also
  deletes its attachments and the blobs no one else uses (20.5), its positions, the view of a
  canvas node with its positions and groups, and its folder in `sync/` (21.6); its embedding
  chunks and `loro_docs` row go with the node.
- **No compaction in this version.** Later versions may define how old versions are compacted;
  until then a writer keeps every version of every node. A reader MUST NOT take a gap for damage:
  numbers missing in `history.seq`, a node whose first version is not its creation, or a change with
  no version. It shows what there is, and refuses only to restore or undo what is not there.

### 17.8 Moving a project to another space

A person, never an agent, MAY move a project (5.3) to another space, such as the team space it is
shared in from now on. What moves is the project, every `project` node with a `part-of` link to a
moved project, at any depth, and every other node with a `part-of` link to a moved project, except
canvases, whose views belong to their space. The move writes the space it goes to (the
**target**) first and then the space it leaves (the **source**), each in one transaction with one
`project.move` change, whose `subject` is the project and whose `detail` is:

```json
{
  "from": { "id": "01K8…", "name": "Personal" },
  "to": { "id": "01K9…", "name": "Acme team" },
  "change": 41,
  "nodes": ["01M5…", "01M6…"],
  "renamed": { "01M6…": "01MA…" },
  "folders": ["01M7…"],
  "crossing": [{ "from": "01M5…", "from_title": "Acme", "kind": "part-of",
                 "to": "01M2…", "to_title": "Clients", "from_moves": true }]
}
```

`from` and `to` name both spaces by their manifest; `change`, only in the source, is the target's
`project.move` change; `nodes` lists the moved nodes, by the ids they have in the space with the change;
`renamed`, absent when empty, the nodes that got another id in the target, by the one they had in the
source; `folders` the moved folders; `crossing`, only
in the source, the links between a moved node and one that stays. The target MUST NOT record the
ids or titles of nodes that stay: whoever reads it may not be allowed to read the source.

**In the target**, every moved node keeps its id. The exception is a target that syncs and where a node
with that id was purged: its other devices would never take it back, so the node gets a new id, the
moved links to it follow, and `renamed` says so. In the current body and plain text of every moved
node the old id is replaced by the new one. Its `history` stays as it was written, and a node whose
body changed this way gets no `loro_docs` row (21.5). Every moved node gets:

- its row of `nodes` (kind, title, body, plain text, `created_at`, `updated_at`, `created_by`,
  `updated_by`), its tags, properties, `unresolved_links` rows and attachments, with their blobs
  (files first, 20.1), its folder in `sync/` and its `loro_docs` row, and the `loro_peers` rows of
  the peers its version names (21.3);
- **every row of its `history`**, in order, with the same `op`, `changed_at`, `changed_by`,
  kind, title, body and tags. Their `change_id` is the move, and `restored_from` the new `seq` of
  the row it named. This is the one exception to 17.2: a moved row's `changed_at` and
  `changed_by` are those of the version, not of its change, so the history keeps who wrote each
  version and when. Changes of the source are not copied: their numbers mean nothing in another
  space, and a version is put back with a restore (17.5);
- the rows of `link_history` whose two nodes both move, also as part of the move.

Provenance rows are matched by their four values (5.2) and added where missing. The links among
moved nodes are copied with their `created_at` and `created_by`, and link kinds they use that the
target does not define are copied too. Links waiting for a moved node's title or path resolve
(7.3). Folders of kind `project` whose project (15.4) moves are copied with the same id and a
`project` rule naming it, so capture routes their conversations to the target (15.5).

**Links do not cross spaces.** A link between a moved node and a node that stays is not copied.
A `mentions` link from a moved node becomes an `unresolved_links` row for the target as the author
wrote it (a title, an id or a path), never for a title the body does not have: the text stays as
written, and links again when the target has that node.
Every other kind is removed. `crossing` lists all of them, the `mentions` links too.

**In the source**, every moved node is deleted as in 7.5, as part of the move: its `history` gets a
`delete` row and its links other than `mentions` get `delete` rows in `link_history`, so the
source keeps everything needed to put it back. Its attachments and its folder in `sync/` stay, as
for any deleted node. The moved folders are removed.

**Before moving**, a writer MUST refuse when the target has a node with the id of a node that
moves, or the history of one whose last row is not the `delete` of a `project.move`, or of a
`node.delete` whose `detail` has `moved` set to `true`, which is how another device of a space that
syncs hears of a move. In that one
case the node is coming back to a space it was moved from: its old rows of `history`,
`link_history` and `attachments` there are replaced by the ones it brings, which include them.
A node deleted in the source by a `project.move` MUST NOT be restored there (17.5): it lives on in
the target.

**Undoing a move** is one `undo` change in each space, with `undoes` set to that space's
`project.move` change, and is refused when either change has an undo in effect. It is refused
when a later change of either space touched a moved node (it would be lost): moving the project
back carries those changes instead.

- In the source, each moved node is created again from its `delete` row, as 17.4 does; the links
  its `delete` rows of `link_history` name are made again when both nodes exist; its properties
  and the moved folders are copied back from the target.
- In the target, the moved nodes are removed as a purge removes them (17.7): their rows of
  `nodes`, `history` and `link_history`, attachments (and blobs nobody else uses), positions,
  folders in `sync/`, and the moved folders. This is the one case where undo deletes rows of
  `history`: content that goes back must not stay in the space it was moved to, which other people
  may read.

A crash between the two transactions of a move or of its undo leaves the nodes in both spaces,
never in neither. A writer that fails to write the source removes what it wrote in the target. When
the target has a `project.move` in effect from the source, and the source has no `project.move` to
that target with that `change`, or has undone it, the copy in the target is what a crash left: a
writer that moves the project, or undoes the move, again removes that copy and goes on, unless a
later change of the target touched its nodes.

## 18. Typed links and views

Added in schema version 4. Links say how two nodes relate, people and agents can name kinds of
link of their own, and the graph and the canvases keep where everything was put.

### 18.1 Link kinds

Every link has a kind (5.5). A kind is either **built in**, defined by this document, or
**defined by the space**, a row of `link_kinds`. The built-in kinds, and how a reader shows them:

| Kind | Direction | Read from the source | Read from the target |
|---|---|---|---|
| `mentions` | directed | mentions | mentioned in |
| `related` | symmetric | related to | related to |
| `part-of` | directed | part of | has part |
| `derived-from` | directed | derived from | source of |
| `answers` | directed | answers | answered by |
| `contradicts` | directed | contradicts | contradicted by |

`answers` (the source answers a question the target asks) and `contradicts` (the source says
the opposite of the target) are built in from schema version 4; a reader of an older schema shows
them by name, as any kind it does not know.

**link_kinds** holds the kinds a space defines:

| Column | Type | Meaning |
|---|---|---|
| `kind` | TEXT, primary key | The name, as stored in `links.kind` |
| `label` | TEXT | How the link reads from its source: Ideas for v2 *depends on* SQLite for local data. 1 to 64 characters |
| `inverse_label` | TEXT, `''` for none | How it reads from its target: SQLite for local data is *needed by* Ideas for v2. At most 64 characters |
| `direction` | TEXT | `directed` or `symmetric`. Default `directed` |
| `description` | TEXT, `''` for none | What the kind means, for people and agents choosing one |
| `created_at`, `created_by` | INTEGER | When and by whom it was defined |
| `updated_at`, `updated_by` | INTEGER | When and by whom it last changed |

Rules:

- **Names** follow the naming rule of node kinds (5.3): lower-case ASCII letters, digits and
  `-`, starting with a letter, at most 32 characters. Labels are text with no line breaks.
- **Built-in kinds are not rows.** A writer MUST NOT add a row for a built-in kind. If a later
  version makes built in a kind that a space already defines, the kind takes the built-in meaning
  and the row is kept for its labels.
- **Only known kinds are written.** From schema version 4, a writer MUST NOT create a link whose
  kind is neither built in nor in `link_kinds`. A reader MUST keep links of kinds it does not
  know, and shows them by their name.
- **`refers-to` is reserved** for references to other spaces (7.6), which live in the body. A writer
  MUST NOT define it or create a link with it.
- **Symmetric kinds** read the same from both nodes, with `label`; `inverse_label` is ignored.
  Asked to link B to A with a symmetric kind when A is already linked to B with it, a writer
  SHOULD treat the link as already there.
- **Changing a kind.** Labels and the description may change at any time. `direction` MUST NOT
  change, and the row MUST NOT be removed, while a row of `links` has the kind. `link_history`
  may keep a removed kind; it is then shown by name.
- Defining, changing and removing a kind are changes (17.1) with actions `link_kind.set` and
  `link_kind.remove`, the kind as `subject`, and the new row's `label`, `inverse_label`,
  `direction` and `description` as `detail`. They are not undone through undo (17.4); the kind is
  simply changed again. People, and agents with `write` (16.6), may make them.

### 18.2 Backlinks

The **backlinks** of a node are the links whose `target_id` is the node, of every kind, including
`mentions`. They are not stored anywhere else: `links` is the only store, and its index
`links_target` on `(target_id, kind)` makes them as fast to read as the links going out, which use
the primary key. For example:

```sql
SELECT l.kind, n.id, n.title
FROM links l JOIN nodes n ON n.id = l.source_id
WHERE l.target_id = ?1
ORDER BY l.kind, n.title_key;
```

- A reader shows the links going out with each kind's label, and the backlinks with its inverse
  label; for a symmetric kind, both with its label, and a node linked both ways once.
- A link from a node to itself is shown once, as a link going out.
- `unresolved_links` are not backlinks: their target does not exist yet.

### 18.3 Views

A **view** is a named arrangement of nodes on a plane. This version defines two kinds:

- **`graph`**: the space, or the part of it a filter keeps, as nodes and the links between them.
  The reader lays it out; positions record where nodes were put, so the map looks the same when
  it is opened again, on any machine. A node without a position is placed by the reader.
- **`canvas`**: a board arranged by hand. It holds only the nodes that have a position on it, in
  groups or not, and shows the links between them. Each canvas is also a **node** of kind
  `canvas` (5.3), so it has a title (the canvas's name), a Markdown body (what the canvas is
  for), tags, links and history, and is searched and linked like any other node. Its view row
  points at it with `node_id`. Linking two nodes on a canvas is making a link by hand (5.5).

**views**:

| Column | Type | Meaning |
|---|---|---|
| `id` | TEXT, primary key | The view's id, a ULID |
| `kind` | TEXT | `graph` or `canvas`. Follows the naming rule of node kinds |
| `name` | TEXT, `''` for none | The name of a `graph` view, 1 to 128 characters. `''` for a `canvas`, whose name is its node's title |
| `node_id` | TEXT, or NULL | For a `canvas`, its node. NULL for a `graph`. Unique: a node is at most one canvas |
| `settings` | TEXT | A JSON object (below). Default `{}` |
| `created_at`, `created_by` | INTEGER | When and by whom it was made |
| `updated_at`, `updated_by` | INTEGER | When and by whom its name or settings last changed |

`settings` keys, all optional; a reader MUST keep keys it does not know:

| Key | Value | Kinds |
|---|---|---|
| `viewport` | `{"x": 0, "y": 0, "zoom": 1}`: the point of the plane at the centre of the screen, and the zoom (1 is one point per point) | both |
| `filter` | An object; a node is shown only when it passes every key present: `node_kinds`, an array that must hold the node's kind; `tags`, an array that must hold one of its tags; `actors`, an array that must hold the `actor` of its `created_by` or `updated_by` provenance; `since` and `until`, RFC 3339 times that its `updated_at` must be at or after, and before. `link_kinds`, an array, shows only links of those kinds | `graph` |

Rules:

- A reader MUST keep views of kinds it does not know, and MUST NOT show them.
- **Creating a canvas** creates its node (a `node.create` change) and its view row in the same
  write. **Deleting a canvas** is deleting its node: the view row, its positions and its groups
  are kept, so undoing the delete or restoring the node (17.4, 17.5) brings the canvas back as it
  was. A reader does not show a canvas whose node does not exist.
- Creating a `graph` view, renaming it or changing its `filter` is a change with action
  `view.set`, the view's id as `subject` and its `name` and `filter` as `detail`; removing it is `view.remove`, which deletes its row,
  its positions and its groups. They are not undone through undo. A canvas view is not removed on
  its own; its node is deleted instead.
- Moving the viewport, positions (18.4) and groups (18.5) add no change: like properties (5.9),
  they carry their own provenance, and a drag would otherwise fill the history.
- Reading views, positions and groups needs `read` (16.6); changing them needs `write`.

### 18.4 positions

Where each node is in a view.

| Column | Type | Meaning |
|---|---|---|
| `view_id` | TEXT | The view, deleted with it |
| `node_id` | TEXT | The node. Not a foreign key: a position outlives a deleted node, so restoring it puts it back |
| `x`, `y` | REAL | The centre of the node, in points of the view's plane: `x` grows to the right, `y` grows down |
| `width`, `height` | REAL, or NULL | The size of the node's box in points, both greater than 0, or both NULL for the reader's default size |
| `z` | INTEGER | Stacking order on a canvas: a higher `z` is drawn in front. Default 0; ignored by a graph |
| `display` | TEXT | `open`: the node is shown with its content (on a canvas, its body); `collapsed`: only its title. Default `open` |
| `group_id` | TEXT, or NULL | The group it is in (18.5), on a canvas |
| `updated_at`, `updated_by` | INTEGER | When and by whom it was last placed |

Primary key `(view_id, node_id)`: a node is at most once in a view. Indexed by `node_id`.

- A position whose node does not exist is kept and not shown.
- Removing a node from a canvas deletes its position; the node is not deleted.
- Moving many nodes at once is one write, so the view is never seen half moved.

### 18.5 view_groups

A **group** is a labelled box on a canvas that holds nodes: they move with it, and when it is
collapsed only its label is shown.

| Column | Type | Meaning |
|---|---|---|
| `id` | TEXT, primary key | The group's id, a ULID |
| `view_id` | TEXT | The canvas view, deleted with it |
| `label` | TEXT, `''` for none | The group's label |
| `x`, `y` | REAL | The centre of the box, as for positions |
| `width`, `height` | REAL | The size of the box, greater than 0 |
| `display` | TEXT | `open` or `collapsed` (only the label is shown, and the nodes in it are hidden). Default `open` |
| `updated_at`, `updated_by` | INTEGER | When and by whom it was last changed |

Deleting a group leaves its nodes on the canvas, outside any group (`group_id` becomes NULL).
Groups do not nest in this version. A reader ignores groups of a view that is not a `canvas`.

## 19. Semantic search

Added in schema version 4. An **embedding model** turns a piece of text into a vector of numbers
so that texts with close meanings have close vectors. A space keeps the vectors of its nodes, cut
into **chunks**, in [sqlite-vec](https://github.com/asg017/sqlite-vec) tables, so a search finds
nodes by meaning as well as by words, on the device.

### 19.1 What a reader can count on

- **Embeddings are optional.** A reader MUST open a space whether or not it has embeddings, and
  whether or not the reader can load sqlite-vec. Without them, search is by words (section 9).
- **They are derived data**, like `nodes_fts`: everything in them is computed from `nodes`, and an
  implementation MAY delete them all and compute them again. Sync (v0.4) does not carry them, and
  an export leaves them out.
- **The model is never in the package.** Not its weights, its tokenizer or any of its files: a
  package records only which model made the vectors (19.2). Models are large, and packages are
  synced and shared. An implementation gets the model elsewhere, such as bundled with the app.
- Reading vectors and searching by meaning need `read` (16.6), like any search.

### 19.2 embedding_models

The models whose vectors the space holds. Two models are the same only when every column but
`id` and `created_at` is equal; any difference is a different model, whose vectors MUST NOT be
compared with the other's.

| Column | Type | Meaning |
|---|---|---|
| `id` | INTEGER, primary key | Row id; names the model's vector table (19.4) |
| `name` | TEXT | The model's name where it is published, such as `BAAI/bge-small-en-v1.5` |
| `revision` | TEXT, `''` for none | The version of its weights: a release, or the hash of a commit |
| `dimensions` | INTEGER | The length of its vectors, 1 to 8192 |
| `chunking` | TEXT | The chunking rules its chunks follow. This version defines `knode-1` (19.3) |
| `query_prefix` | TEXT, `''` for none | Text put before a query when it is embedded, as some models require, such as `query: ` |
| `document_prefix` | TEXT, `''` for none | Text put before a chunk when it is embedded, such as `passage: ` |
| `created_at` | INTEGER | When it was added, ms UTC |

**The model in use** is the setting `embedding.model` (5.1): the `id` of a row, in decimal, such
as `1`. Searching by meaning uses only that model. When the setting is absent the space has no
semantic search.

**Changing the model.** An implementation whose model differs from the one in use (another name,
revision, dimension, chunking or prefix) adds a row for it, creates its vector table and embeds
every node with it. Until every node is embedded with the new model it MAY keep searching with
the old one; then it sets `embedding.model` to the new row, deletes the old model's chunks, drops
its vector table and deletes its row, in one transaction. A model is never mixed with another:
the vectors of the old model are not reused.

### 19.3 Chunking: `knode-1`

A node is embedded in **chunks**, so a long node is found by the part that matches. A chunk is a
range of the node's `plain` text (section 8), counted in Unicode scalar values (characters) from
0, end excluded. Every chunk is embedded with the node's title, so a short chunk keeps its
context.

1. **Blocks and sections.** The blocks of the body are the lines of `plain` (section 8). A
   **section** starts at the beginning of `plain` and at each heading block, and runs to the next
   heading. Its **heading path** is the text of its heading and of the headings that enclose it
   (the nearest heading before it of a smaller level, then the nearest before that one of a smaller
   level still, and so on), from the outermost, joined with ` > `, such as `Plan > Q4`; `''`
   before the first heading.
2. **Packing.** Sections are taken in order. A chunk takes whole sections while its length,
   counting the `\n` between them, stays at most **1,000** characters; the next section starts a
   new chunk.
3. **Long sections.** A section longer than 1,000 characters is cut on its own: its blocks are
   packed the same way, whole blocks while the piece stays at most 1,000 characters; a block
   longer than that is cut after the last whitespace at or before its 1,000th character from the
   start of the piece, or at the 1,000th character when there is none.
4. **Overlap.** Each piece of a long section after its first also takes the end of the piece
   before it. Let *p* be 150 characters before the piece's start. The piece starts instead at the
   character after the first whitespace at or after *p*, if that is before its start, or at *p*
   when there is none. The overlap does not count towards the 1,000.
5. **Ranges** never start or end with the `\n` between blocks: a chunk starts at the first
   character of its first block (or inside a block, for a cut or an overlap) and ends after the
   last character of its last block.
6. A chunk's **heading** is the heading path of its first section.
7. **Empty text.** A node whose `plain` is empty has one chunk, the range 0 to 0, so its title is
   still embedded.
8. **What is embedded** is the model's `document_prefix`, then the node's title, the chunk's
   heading and the chunk's text, each on its own line, leaving out a heading that is `''`. If
   this is longer than the model accepts, the model's own truncation applies.

The chunks of a node are numbered from 0 in order (`ord`).

### 19.4 embedding_chunks and the vector tables

**embedding_chunks**, one row per chunk of each model:

| Column | Type | Meaning |
|---|---|---|
| `id` | INTEGER, primary key, autoincrement | The chunk's id; the rowid of its vector. Never used again once deleted |
| `node_id` | TEXT | The node, deleted with it |
| `model_id` | INTEGER | The model that embedded it |
| `ord` | INTEGER | Its number in the node, from 0 |
| `text_start`, `text_end` | INTEGER | Its range of `plain` (19.3) |
| `heading` | TEXT | Its heading path |
| `embedded_at` | INTEGER | When it was embedded, ms UTC |

`(node_id, model_id, ord)` is unique; indexed by `(model_id, node_id)`.

**The vector table** of a model is a sqlite-vec `vec0` virtual table named
`embedding_vectors_` followed by the model's `id`, with one row per chunk of that model, whose
rowid is the chunk's `id`. For model 1 with 384 dimensions it is created as:

```sql
CREATE VIRTUAL TABLE embedding_vectors_1 USING vec0 (
    embedding float[384] distance_metric=cosine
);
```

- **When it is created.** Never by a migration: it needs sqlite-vec, and its dimension is the
  model's. It is created by the writer that adds the model's row (19.2), in the same transaction,
  and only by a writer that has sqlite-vec loaded. It is dropped with the model's row. sqlite-vec
  also creates its own tables, whose names start with the vector table's name; they belong to it.
- **Vectors** are 32-bit floats, as the model gives them; the distance is cosine distance (1
  minus the cosine similarity, from 0 to 2), so their length does not matter.
- **sqlite-vec** is loaded as an extension (version 0.1 or a later version that reads its tables).
  If an implementation cannot read a vector table, it drops it and the model's chunks and embeds
  again: they are derived data.

**Keeping them in step.**

- The trigger `embedding_chunks_stale` deletes a node's chunks, of every model, when its title or
  `plain` changes, and deleting a node deletes them by foreign key. Both work without sqlite-vec,
  so every writer keeps chunks right, whether or not it embeds.
- Their vectors are not deleted then: no trigger can touch a `vec0` table where sqlite-vec is not
  loaded. A vector whose chunk is gone is an **orphan**. Orphans are harmless, because every search
  joins vectors to `embedding_chunks` and chunk ids are never used again; a writer with sqlite-vec
  SHOULD delete them from time to time:
  `DELETE FROM embedding_vectors_1 WHERE rowid NOT IN (SELECT id FROM embedding_chunks WHERE model_id = 1)`.
- **A node waits for embedding** when it has no chunk of the model:
  `SELECT id FROM nodes WHERE id NOT IN (SELECT node_id FROM embedding_chunks WHERE model_id = ?1)`.
  An implementation embeds those nodes when it chooses, such as in the background.
- **Embedding a node** is slow, so it is done outside a transaction; then, in one transaction, the
  writer checks that the node's title and `plain` are still the ones it embedded (else it starts
  again), deletes the node's chunks of the model and their vectors, and inserts the new chunks and
  their vectors.

### 19.5 Searching by meaning (recommended)

The query is embedded as the model's `query_prefix` followed by the text people typed. The 100
nearest chunks are found in the model's vector table, joined to their chunks, and each node is
ranked by its nearest chunk:

```sql
WITH hits AS MATERIALIZED (
    SELECT rowid, distance FROM embedding_vectors_1
    WHERE embedding MATCH ?1 AND k = 100
)
SELECT c.node_id, min(hits.distance) AS distance
FROM hits CROSS JOIN embedding_chunks c ON c.id = hits.rowid AND +c.model_id = 1
GROUP BY c.node_id
ORDER BY distance, c.node_id
LIMIT 50;
```

`MATERIALIZED`, `CROSS JOIN` and the `+` change no result. They keep SQLite from running the vector
search once for each chunk, or going through every chunk of the model, in a large space.

An implementation MAY find the nearest chunks another way, such as with the vectors in memory in a
smaller form, if it finds nearly the same ones. It MUST NOT keep that form in the vector table.

### 19.6 Hybrid search (recommended)

Hybrid search ranks words and meaning together with **reciprocal rank fusion** (RRF), which needs
only the order of each list, not its scores: BM25 scores and cosine distances are not on the same
scale. For a query and a number of results *L* (20 by default):

1. **Words.** The nodes of a full-text search (section 9), at most 50, in its order. A node's
   word rank *w* is its place in this list, from 1.
2. **Meaning.** The nodes of a search by meaning (19.5), at most 50, in its order. A node's
   meaning rank *m* is its place in this list, from 1.
3. **Score.** Each node in either list scores `1 / (60 + w) + 1 / (60 + m)`, leaving out the
   term of a list it is not in. In `hybrid`, the score of a **transcript**, a node of kind
   `conversation`, `chat` or `email`, is then multiplied by 0.5.
4. **Order.** Nodes are sorted by score, highest first; equal scores by the better of their two
   ranks, then by node id. The first *L* are the results.

- **Modes.** `words` uses step 1 alone, `meaning` step 2 alone, and `hybrid` both. When the
  space has no model in use, or sqlite-vec cannot be loaded, `hybrid` is `words`, and the
  implementation SHOULD say so to whoever searched.
- **Transcripts** are long and touch many topics in passing, so they match more queries than the
  short note that answers them. Halved, one that is first in both lists scores as a note that is
  first in only one. `words` and `meaning` alone rank them as any node. The three kinds are a closed
  list: a later version of this document may add one, and a node cannot ask to be weighed.
- A node that is not embedded yet is found by its words only.
- **Snippets** come from the full-text search when the node is in its list; otherwise from the
  node's nearest chunk, its text cut to about 16 words around the start.
- **Several spaces** searched at once are each searched this way, with their whole lists, and then
  merged. Scores of different spaces MUST NOT be compared as they are: they come from ranks, so the
  best node of a small space scores as the best of a large one. The nodes of the meaning lists are
  ranked again by distance in one list, which gives their *m*; this needs the same model in every
  space, and a space indexed with another is searched by words. Each node keeps the *w* of its space,
  since BM25 scores do not compare across spaces. Scores are then computed as in step 3, and equal
  ones go to the better rank, then the smaller distance, then the order of the spaces.
- The constants 60 (from [Cormack, Clarke and Büttcher, 2009](https://doi.org/10.1145/1571941.1572114)),
  50 and 100, the weight 0.5 and the kinds it applies to are part of the recommendation, so
  implementations rank the same; an implementation MAY expose them as settings for experiments.

For example, with *L* = 3, a words list (A, B, C) and a meaning list (C, A, D) give A
1/61 + 1/62 = 0.03252, C 1/63 + 1/61 = 0.03227, B 1/62 = 0.01613 and D 1/63 = 0.01587: the
results are A, C and B. A node found both ways comes before one found only one way.
If A is a `chat`, it scores 0.03252 × 0.5 = 0.01626, and the results are C, A and B.

## 20. Attachments

Added in schema version 4. Images, PDFs and other files live inside the space, in `blobs/`,
named by the hash of their content, and are linked from the nodes that use them.

### 20.1 Files in blobs/

- **Hash.** A file is named by the SHA-256 of its bytes, written as 64 lower-case hexadecimal
  digits: its **hash**.
- **Layout.** The file is `blobs/` followed by the first two digits of the hash, a `/`, and the
  other 62, with no extension:

  ```text
  blobs/
    9f/
      86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08
  ```

- **Immutable and shared.** A blob file never changes. Two attachments with the same content
  are one file: adding a file that is already there writes nothing.
- **Writing.** A writer writes the bytes to a temporary file in `blobs/` (a name starting with
  `.`), computes the hash while it writes, flushes it to disk, and renames it to its place (or
  deletes it if the place is taken). Only then does it add the rows of 20.2 and 20.3, so a row
  never names a missing file. A crash can leave a file with no row; it is removed by a purge
  (20.5).
- **Reading.** A reader MAY check a file's hash when it reads it, and MUST NOT use a file whose
  hash differs from its name. A blob whose file is missing (for example, not synced yet) is shown
  as missing, not as an error.
- Readers MUST ignore files in `blobs/` that do not follow this layout.
- **Size.** The format has no largest file. A writer MAY refuse to attach one above a size it chooses
  (Knode: 100 MB). A reader MUST open, show and keep a space with larger ones, and MAY decline to show
  the content of one.

### 20.2 blobs

| Column | Type | Meaning |
|---|---|---|
| `hash` | TEXT, primary key | The hash (20.1) |
| `size` | INTEGER | The size of the file in bytes |
| `media_type` | TEXT | Its [media type](https://www.iana.org/assignments/media-types/), such as `image/png` or `application/pdf`, lower case, without parameters. Default `application/octet-stream` |
| `created_at`, `created_by` | INTEGER | When and by whom it was first added |

The media type is found from the content when it can be, else from the name's extension.

### 20.3 attachments

Which node uses which blob, under which name.

| Column | Type | Meaning |
|---|---|---|
| `node_id` | TEXT | The node. Not a foreign key: an attachment outlives a deleted node, so restoring the node brings it back |
| `name` | TEXT | Its name in the node: the original name of the file, such as `beds.svg` |
| `hash` | TEXT | The blob |
| `created_at`, `created_by` | INTEGER | When and by whom it was attached |

Primary key `(node_id, name)`: names are unique in a node, exactly as written (compared
case-sensitively). Indexed by `hash`.

**Names** are trimmed, not empty, at most 255 characters, and MUST NOT contain `/`, `\`, `[`, `]`,
`|`, `#` or control characters, which file systems or `[[links]]` use. A writer that attaches a
file whose name is taken in the node adds ` 2`, ` 3`, and so on before the extension:
`beds 2.svg`. When one of the names it tries already has the same content, it keeps that attachment
and records nothing: attaching the same file again changes nothing.

- **Attaching** a file adds its blob (if new) and an `attachments` row. Done as part of creating
  or updating a node (pasting an image while writing), it belongs to that change. Done on its own,
  it is a change with action `attachment.add`, the node as `subject` and `{"name": ..., "hash": ...}`
  as `detail`.
- **Removing** an attachment deletes its row, never the blob: a change with action
  `attachment.remove` and the same `subject` and `detail`.
- **Undo** (17.4) of `attachment.add` removes the row if it is still there with the same hash;
  of `attachment.remove`, adds it back if the name is free and the blob's file exists. Undoing a
  node change that also attached a file leaves the attachment: an attachment no body uses is
  harmless.
- Reading attachments needs `read` (16.6); attaching and removing need `write`.

### 20.4 In Markdown

A body uses an attachment in two ways:

| Written | Means |
|---|---|
| `![[beds.svg]]` | The attachment of this node named `beds.svg`, shown in place (an image, a PDF, or a box with the file's name) |
| `[[beds.svg]]` | A link to that attachment, opened when clicked |
| `![Beds](knode:blob/9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08)` | The blob with that hash, shown in place, in standard Markdown |
| `[the plan](knode:blob/9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08)` | A link to the blob with that hash |

- **Resolving `[[...]]`.** Before the steps of 7.2, a destination (the whole destination, with
  no `#` split) that is exactly the name of one of the node's attachments resolves to that
  attachment. It makes no link and no `unresolved_links` row. So `![[Diagram]]` embeds the node
  titled Diagram, unless the node has an attachment named `Diagram`.
- When an attachment is added, the node's `unresolved_links` rows whose `target` is exactly its
  name are deleted; when one is removed and the body still uses its name, a row is added back, as
  7.1 would.
- **`knode:blob/<hash>`** is a URL that names a blob by its hash, in any Markdown link or image.
  It works without an `attachments` row, so a node can show a blob attached elsewhere; a writer
  that adds such a reference to a blob the node does not have SHOULD attach it too.
- **Plain text** (section 8) keeps the name in `![[beds.svg]]` and the description of
  `![Beds](knode:blob/...)`, as for any link and image.
- **Writers SHOULD write `![[name]]`** for a file attached to the node: it reads well in any
  Markdown editor. Exporting a space to Markdown files writes each attachment as a file next to
  the node's file, under its name, and turns `knode:blob/<hash>` into the path of that file.
- **Safety.** Attachments come from anywhere. A reader MUST NOT run scripts in them: SVG and
  HTML are shown as images or as text, never as active pages.

### 20.5 Purging blobs

A blob file is **never deleted by itself**: not when an attachment is removed, nor when a node is
deleted, so undo and restore can always bring them back. Blobs are removed only by an explicit
**purge**, asked for by a person, never an agent (16.6):

- **Purging unused blobs** removes, files and rows, every blob that no `attachments` row (of any
  node, deleted ones included) names and no `knode:blob/<hash>` in any `nodes.body` or
  `history.body` names, and every file in `blobs/` that has no row and no such reference. It is a
  change with action `blobs.purge`, subject `''` and `{"hashes": [...]}` as `detail`.
- **Purging a node** (17.7) deletes its `attachments` rows and then removes the blobs that are no
  longer used, as above, in the same change, whose `detail` is then `{"hashes": [...]}`: whatever was
  purged must not stay in the package.

A purge deletes the rows in one transaction and the files after it commits, so a failed purge
leaves files with no row, never rows with no file.

### 20.6 Discarded files

A person can choose not to keep the original of a file: only a smaller copy, or only its text. The
original stays in `blobs/` for a time, so it can be put back. Each node with such files has one
setting, `media.discarded.<node id>`, a JSON list of objects:

| Field | Meaning |
|---|---|
| `name`, `hash`, `size` | The file's name in the node, its blob and its size in bytes |
| `at` | When it was discarded, Unix milliseconds |
| `smaller`, `copy` | The name and hash of the smaller copy that replaced it, if there is one |
| `waited`, `counted` | How long it has waited, in milliseconds, and when that was last counted |

- A blob named in one of these lists, as `hash`, counts as used: a purge of unused blobs MUST NOT remove it.
- Only a person's own action adds to a list or frees a file early. An import, or an agent, MUST NOT
  write these settings, and a writer that does not know them leaves them alone.
- An implementation MAY free a file whose waiting time is over (Knode: 30 days, adding at most one
  day each time it counts, so a wrong clock can only delay it).
- They are not recorded as `settings.set`. Discarding is an `attachment.remove` with
  `"discarded": true` in its detail, and an `attachment.add` for the smaller copy.

## 21. Concurrent editing with Loro

Added in schema version 4. When a person and agents edit the same node at once, their edits to
its body merge with [Loro](https://loro.dev), a CRDT, instead of one overwriting the other. The
SQLite tables stay the readable source of truth; Loro documents in `sync/` are how edits merge.

### 21.1 What is a Loro document

- **Only the body.** Each node may have one Loro document, which holds its Markdown body. Titles,
  kinds, tags, properties and links are short values, written whole as before: the last write
  wins, and history keeps the others.
- The document has one root container, a `LoroText` named `body`, whose text is exactly
  `nodes.body`. Other root names are reserved; readers ignore them and writers keep them.
- **Documents are made when needed**: when a writer that uses Loro first edits a node's body
  through Loro. A node without a document is simply its body. The first document of a node
  starts from its current body, inserted by a peer whose provenance is `system`/`knode`
  (21.3), so the text written before co-editing has no other author.

### 21.2 Layout of sync/

```text
sync/
  nodes/
    01M5B73W76PSMH5FH4R0T2KGN7/
      snapshot.loro
      updates/
        01M5D1QX7W3E9Y2A6K0B8C4F5H.loro
        01M5D1R2N0V5T8M3G7J1P9X6QD.loro
```

- One folder per node, named by its id, holding:
  - `snapshot.loro`: the whole document, as Loro exports a snapshot (`ExportMode::Snapshot`);
    absent until the first compaction;
  - `updates/`: one file per write, the edits it made, as Loro exports updates
    (`ExportMode::Updates` from the version before the write). Each is named by a new ULID and
    `.loro`.
- **The document** is the snapshot, if any, with every update file imported. Loro updates can be
  imported in any order and more than once with the same result, so the files' order and
  duplicates do not matter.
- Files are written to a temporary name starting with `.` and renamed into place; a file never
  changes after that. Readers MUST ignore names they do not know in `sync/`. The rest of `sync/`
  is reserved (section 14).

### 21.3 loro_docs and loro_peers

**loro_docs** records, for each node whose body is in step with its document, the version of the
document that `nodes.body` holds:

| Column | Type | Meaning |
|---|---|---|
| `node_id` | TEXT, primary key | The node, deleted with it |
| `version` | TEXT | The document's version vector when `nodes.body` was written: a JSON object from each peer id, in decimal, to the number of its operations included, such as `{"7318201936571142": 52}` |
| `updated_at` | INTEGER | When, ms UTC |

**loro_peers** says who each Loro peer is, so authorship survives merging:

| Column | Type | Meaning |
|---|---|---|
| `peer` | TEXT, primary key | A Loro peer id: an unsigned 64-bit integer, in decimal |
| `provenance` | INTEGER | The provenance (section 10) of the edits made as that peer |
| `created_at` | INTEGER | When the peer was first used, ms UTC |

A writer uses a new random peer id for each provenance it edits for in each run of the program,
and records it before writing an update made as it. A peer id is never used by two programs at
once, as Loro requires.

### 21.4 Writing a body with Loro

A writer that uses Loro writes every new body of a node that has a document (an edit, an undo, a
restore, a body rewritten by a rename) as an edit of the document: Loro's text update from the
old text to the new one, made as the peer of the change's provenance, never by replacing the
document. Then:

1. It writes the update file (21.2) and flushes it to disk.
2. It writes the node as in section 12, in one transaction: `body`, `plain`, links, history and
   the change, with the change's provenance. In the same transaction, after the body is written,
   it sets the node's `loro_docs` row to the document's new version.

When people and agents edit at once, each write is merged into the document first and written to
the database as its own change, so history (section 11) and undo (17.4) keep every version and
who made it. A writer MAY gather a run of edits by the same provenance, such as typing, into one
write, but writes `nodes.body` before the edits are shown to anyone else, and when the run ends.

**Without Loro.** A writer that does not use Loro writes bodies as before. The trigger
`loro_docs_body` then deletes the node's `loro_docs` row, which marks the document as behind
`nodes.body`.

### 21.5 Keeping SQLite and the documents in step

`nodes.body` is the source of truth; a document only helps merging. Before a writer that uses Loro
edits a node that has a document, it loads the document and compares its version with the
node's `loro_docs` row:

- **The row is missing** (the body was written without Loro), **or the document lacks
  operations the row includes** (an update file was lost): it makes the document
  equal to `nodes.body` with a text update made as the peer of the node's `updated_by`
  provenance, writes the update file, and adds the `loro_docs` row. Nothing is written to `nodes`.
- **The document is ahead of the row** (it has every operation the row includes, and more, from an
  update file written by a write that did not commit, or, from v0.4, from another device): it
  writes the document's text to the node as an update (section 12), with the provenance of the
  peers that made those operations if they are all one, otherwise `system`/`knode`, and sets the
  row to the document's version.
- **Otherwise** the document and the body are in step.

**A reader that does not use Loro** reads `nodes.body` and nothing in `sync/`, and MUST NOT
change or delete anything there. Search, links, history and every other table work the same,
because every merged edit is written to SQLite.

### 21.6 Compaction

A node's `updates/` folder grows with every write. When it holds more than 100 files, or more
bytes than its `snapshot.loro`, a writer that uses Loro SHOULD compact it:

1. Load the document from the snapshot and the update files, remembering which files it read.
2. Export a new full snapshot, write it to a temporary file and rename it over `snapshot.loro`.
3. Delete the update files it read, and only those: others may have been written meanwhile.

A crash between steps 2 and 3 leaves updates that the snapshot already has; importing them again
changes nothing. Compaction MUST write a full snapshot (`ExportMode::Snapshot`), never a shallow
one, which drops the history that merging with another device's edits needs.

**Deleted and purged nodes.** When a node is deleted its folder is kept, so an undo or a restore
finds it (and 21.5 brings it in step with the restored body). Purging a node (17.7) deletes its
folder: a document holds every version of the text.

### 21.7 Loro versions

The files in `sync/` use the binary encoding of Loro 1.x, which Loro keeps compatible from 1.0: a
writer MUST write files that Loro 1.0 and later 1.x versions can import, and a reader that uses
Loro MUST be able to import files written by any Loro 1.x. The reference implementation uses
Loro 1.16. If a later Loro changes its encoding, a new schema version will say how existing files
are rewritten, in a migration.

## Appendix: the schema

Schema version 7: migrations 1 to 7, in order, exactly as written here.

Migration 1:

```sql

CREATE TABLE settings (
    key   TEXT PRIMARY KEY NOT NULL,
    value TEXT NOT NULL
) STRICT;

CREATE TABLE provenance (
    id         INTEGER PRIMARY KEY,
    actor_kind TEXT NOT NULL CHECK (actor_kind IN ('person', 'agent', 'system')),
    actor      TEXT NOT NULL,
    session    TEXT NOT NULL DEFAULT '',
    source     TEXT NOT NULL DEFAULT '',
    UNIQUE (actor_kind, actor, session, source)
) STRICT;

CREATE TABLE nodes (
    seq        INTEGER PRIMARY KEY,
    id         TEXT NOT NULL UNIQUE CHECK (length(id) = 26),
    kind       TEXT NOT NULL DEFAULT 'note',
    title      TEXT NOT NULL,
    title_key  TEXT NOT NULL,
    body       TEXT NOT NULL DEFAULT '',
    plain      TEXT NOT NULL DEFAULT '',
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL,
    created_by INTEGER NOT NULL REFERENCES provenance (id),
    updated_by INTEGER NOT NULL REFERENCES provenance (id)
) STRICT;

CREATE INDEX nodes_title_key ON nodes (title_key);
CREATE INDEX nodes_updated_at ON nodes (updated_at);
CREATE INDEX nodes_kind ON nodes (kind, updated_at);

CREATE TABLE tags (
    node_id TEXT NOT NULL REFERENCES nodes (id) ON DELETE CASCADE,
    tag     TEXT NOT NULL,
    PRIMARY KEY (node_id, tag)
) STRICT, WITHOUT ROWID;

CREATE INDEX tags_tag ON tags (tag);

CREATE TABLE links (
    source_id  TEXT NOT NULL REFERENCES nodes (id) ON DELETE CASCADE,
    kind       TEXT NOT NULL,
    target_id  TEXT NOT NULL REFERENCES nodes (id) ON DELETE CASCADE,
    created_at INTEGER NOT NULL,
    created_by INTEGER NOT NULL REFERENCES provenance (id),
    PRIMARY KEY (source_id, kind, target_id)
) STRICT, WITHOUT ROWID;

CREATE INDEX links_target ON links (target_id, kind);

CREATE TABLE unresolved_links (
    source_id  TEXT NOT NULL REFERENCES nodes (id) ON DELETE CASCADE,
    target_key TEXT NOT NULL,
    target     TEXT NOT NULL,
    PRIMARY KEY (source_id, target_key)
) STRICT, WITHOUT ROWID;

CREATE INDEX unresolved_links_target ON unresolved_links (target_key);

CREATE TABLE history (
    seq        INTEGER PRIMARY KEY AUTOINCREMENT,
    node_id    TEXT NOT NULL,
    op         TEXT NOT NULL CHECK (op IN ('create', 'update', 'delete')),
    changed_at INTEGER NOT NULL,
    changed_by INTEGER NOT NULL REFERENCES provenance (id),
    kind       TEXT NOT NULL,
    title      TEXT NOT NULL,
    body       TEXT NOT NULL,
    tags       TEXT NOT NULL DEFAULT '[]'
) STRICT;

CREATE INDEX history_node ON history (node_id, seq);

CREATE VIRTUAL TABLE nodes_fts USING fts5 (
    title,
    plain,
    content = 'nodes',
    content_rowid = 'seq',
    tokenize = 'unicode61 remove_diacritics 2',
    prefix = '2 3'
);

-- Rank by BM25, a match in the title weighing five times one in the text.
INSERT INTO nodes_fts (nodes_fts, rank) VALUES ('rank', 'bm25(5.0, 1.0)');

CREATE TRIGGER nodes_fts_insert AFTER INSERT ON nodes BEGIN
    INSERT INTO nodes_fts (rowid, title, plain) VALUES (new.seq, new.title, new.plain);
END;

CREATE TRIGGER nodes_fts_delete AFTER DELETE ON nodes BEGIN
    INSERT INTO nodes_fts (nodes_fts, rowid, title, plain)
    VALUES ('delete', old.seq, old.title, old.plain);
END;

CREATE TRIGGER nodes_fts_update AFTER UPDATE OF title, plain ON nodes BEGIN
    INSERT INTO nodes_fts (nodes_fts, rowid, title, plain)
    VALUES ('delete', old.seq, old.title, old.plain);
    INSERT INTO nodes_fts (rowid, title, plain) VALUES (new.seq, new.title, new.plain);
END;
```

Migration 2:

```sql
CREATE TABLE properties (
    node_id    TEXT NOT NULL REFERENCES nodes (id) ON DELETE CASCADE,
    key        TEXT NOT NULL,
    value      TEXT NOT NULL,
    updated_at INTEGER NOT NULL,
    updated_by INTEGER NOT NULL REFERENCES provenance (id),
    PRIMARY KEY (node_id, key)
) STRICT, WITHOUT ROWID;

CREATE INDEX properties_key_value ON properties (key, value);
```

Migration 3:

```sql
-- Space settings and folders (section 15).
CREATE TABLE folders (
    id         TEXT PRIMARY KEY NOT NULL CHECK (length(id) = 26),
    kind       TEXT NOT NULL,
    path       TEXT NOT NULL,
    capture    TEXT NOT NULL DEFAULT 'on' CHECK (capture IN ('on', 'off')),
    rules      TEXT NOT NULL DEFAULT '{}',
    created_at INTEGER NOT NULL,
    created_by INTEGER NOT NULL REFERENCES provenance (id),
    updated_at INTEGER NOT NULL,
    updated_by INTEGER NOT NULL REFERENCES provenance (id),
    UNIQUE (kind, path)
) STRICT;

-- Agents, keys and grants (section 16). Keys themselves are never stored here.
CREATE TABLE agents (
    id         TEXT PRIMARY KEY NOT NULL CHECK (length(id) = 26),
    name       TEXT NOT NULL UNIQUE,
    kind       TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    created_by INTEGER NOT NULL REFERENCES provenance (id)
) STRICT;

CREATE TABLE agent_keys (
    fingerprint TEXT PRIMARY KEY NOT NULL
                CHECK (length(fingerprint) = 71 AND substr(fingerprint, 1, 7) = 'sha256:'),
    agent_id    TEXT NOT NULL REFERENCES agents (id),
    created_at  INTEGER NOT NULL,
    created_by  INTEGER NOT NULL REFERENCES provenance (id),
    revoked_at  INTEGER,
    revoked_by  INTEGER REFERENCES provenance (id)
) STRICT;

CREATE INDEX agent_keys_agent ON agent_keys (agent_id);

CREATE TABLE grants (
    agent_id   TEXT PRIMARY KEY NOT NULL REFERENCES agents (id),
    level      TEXT NOT NULL CHECK (level IN ('none', 'read', 'write')),
    updated_at INTEGER NOT NULL,
    updated_by INTEGER NOT NULL REFERENCES provenance (id)
) STRICT;

-- Change history and undo (section 17).
CREATE TABLE changes (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    changed_at INTEGER NOT NULL,
    changed_by INTEGER NOT NULL REFERENCES provenance (id),
    action     TEXT NOT NULL,
    subject    TEXT NOT NULL DEFAULT '',
    undoes     INTEGER REFERENCES changes (id),
    detail     TEXT NOT NULL DEFAULT '{}'
) STRICT;

CREATE INDEX changes_subject ON changes (subject, id);
CREATE INDEX changes_undoes ON changes (undoes) WHERE undoes IS NOT NULL;
CREATE INDEX changes_changed_at ON changes (changed_at);

ALTER TABLE history ADD COLUMN change_id INTEGER REFERENCES changes (id);
ALTER TABLE history ADD COLUMN restored_from INTEGER REFERENCES history (seq);

CREATE INDEX history_change ON history (change_id);

CREATE TABLE link_history (
    seq       INTEGER PRIMARY KEY AUTOINCREMENT,
    change_id INTEGER NOT NULL REFERENCES changes (id),
    op        TEXT NOT NULL CHECK (op IN ('create', 'delete')),
    source_id TEXT NOT NULL,
    kind      TEXT NOT NULL,
    target_id TEXT NOT NULL
) STRICT;

CREATE INDEX link_history_change ON link_history (change_id);
CREATE INDEX link_history_source ON link_history (source_id, seq);
CREATE INDEX link_history_target ON link_history (target_id, seq);

-- Every version written before schema version 3 becomes a change of its own,
-- with the same number as its history row.
INSERT INTO changes (id, changed_at, changed_by, action, subject)
SELECT seq, changed_at, changed_by, 'node.' || op, node_id FROM history ORDER BY seq;

UPDATE history SET change_id = seq;
```

Migration 4:

```sql
-- Typed links and views (section 18).
CREATE TABLE link_kinds (
    kind          TEXT PRIMARY KEY NOT NULL CHECK (length(kind) BETWEEN 1 AND 32),
    label         TEXT NOT NULL CHECK (length(label) BETWEEN 1 AND 64),
    inverse_label TEXT NOT NULL DEFAULT '' CHECK (length(inverse_label) <= 64),
    direction     TEXT NOT NULL DEFAULT 'directed' CHECK (direction IN ('directed', 'symmetric')),
    description   TEXT NOT NULL DEFAULT '',
    created_at    INTEGER NOT NULL,
    created_by    INTEGER NOT NULL REFERENCES provenance (id),
    updated_at    INTEGER NOT NULL,
    updated_by    INTEGER NOT NULL REFERENCES provenance (id)
) STRICT;

CREATE TABLE views (
    id         TEXT PRIMARY KEY NOT NULL CHECK (length(id) = 26),
    kind       TEXT NOT NULL,
    name       TEXT NOT NULL DEFAULT '',
    node_id    TEXT CHECK (node_id IS NULL OR length(node_id) = 26),
    settings   TEXT NOT NULL DEFAULT '{}',
    created_at INTEGER NOT NULL,
    created_by INTEGER NOT NULL REFERENCES provenance (id),
    updated_at INTEGER NOT NULL,
    updated_by INTEGER NOT NULL REFERENCES provenance (id)
) STRICT;

CREATE UNIQUE INDEX views_node ON views (node_id) WHERE node_id IS NOT NULL;

CREATE TABLE view_groups (
    id         TEXT PRIMARY KEY NOT NULL CHECK (length(id) = 26),
    view_id    TEXT NOT NULL REFERENCES views (id) ON DELETE CASCADE,
    label      TEXT NOT NULL DEFAULT '',
    x          REAL NOT NULL,
    y          REAL NOT NULL,
    width      REAL NOT NULL CHECK (width > 0),
    height     REAL NOT NULL CHECK (height > 0),
    display    TEXT NOT NULL DEFAULT 'open' CHECK (display IN ('open', 'collapsed')),
    updated_at INTEGER NOT NULL,
    updated_by INTEGER NOT NULL REFERENCES provenance (id)
) STRICT;

CREATE INDEX view_groups_view ON view_groups (view_id);

CREATE TABLE positions (
    view_id    TEXT NOT NULL REFERENCES views (id) ON DELETE CASCADE,
    node_id    TEXT NOT NULL CHECK (length(node_id) = 26),
    x          REAL NOT NULL,
    y          REAL NOT NULL,
    width      REAL CHECK (width IS NULL OR width > 0),
    height     REAL CHECK (height IS NULL OR height > 0),
    z          INTEGER NOT NULL DEFAULT 0,
    display    TEXT NOT NULL DEFAULT 'open' CHECK (display IN ('open', 'collapsed')),
    group_id   TEXT REFERENCES view_groups (id) ON DELETE SET NULL,
    updated_at INTEGER NOT NULL,
    updated_by INTEGER NOT NULL REFERENCES provenance (id),
    PRIMARY KEY (view_id, node_id),
    CHECK ((width IS NULL) = (height IS NULL))
) STRICT, WITHOUT ROWID;

CREATE INDEX positions_node ON positions (node_id);
CREATE INDEX positions_group ON positions (group_id) WHERE group_id IS NOT NULL;

-- Embeddings for semantic search (section 19). The vector tables themselves
-- (embedding_vectors_<model id>, sqlite-vec) are created by the writer that
-- embeds, never by this migration (19.4).
CREATE TABLE embedding_models (
    id              INTEGER PRIMARY KEY,
    name            TEXT NOT NULL CHECK (length(name) BETWEEN 1 AND 200),
    revision        TEXT NOT NULL DEFAULT '',
    dimensions      INTEGER NOT NULL CHECK (dimensions BETWEEN 1 AND 8192),
    chunking        TEXT NOT NULL,
    query_prefix    TEXT NOT NULL DEFAULT '',
    document_prefix TEXT NOT NULL DEFAULT '',
    created_at      INTEGER NOT NULL,
    UNIQUE (name, revision, dimensions, chunking, query_prefix, document_prefix)
) STRICT;

CREATE TABLE embedding_chunks (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    node_id     TEXT NOT NULL REFERENCES nodes (id) ON DELETE CASCADE,
    model_id    INTEGER NOT NULL REFERENCES embedding_models (id),
    ord         INTEGER NOT NULL CHECK (ord >= 0),
    text_start  INTEGER NOT NULL CHECK (text_start >= 0),
    text_end    INTEGER NOT NULL CHECK (text_end >= text_start),
    heading     TEXT NOT NULL DEFAULT '',
    embedded_at INTEGER NOT NULL,
    UNIQUE (node_id, model_id, ord)
) STRICT;

CREATE INDEX embedding_chunks_model ON embedding_chunks (model_id, node_id);

-- A node whose title or text changes loses its chunks, so it is embedded again.
CREATE TRIGGER embedding_chunks_stale AFTER UPDATE OF title, plain ON nodes
WHEN old.title IS NOT new.title OR old.plain IS NOT new.plain BEGIN
    DELETE FROM embedding_chunks WHERE node_id = new.id;
END;

-- Attachments (section 20). The files are in blobs/, named by their hash.
CREATE TABLE blobs (
    hash       TEXT PRIMARY KEY NOT NULL
               CHECK (length(hash) = 64 AND hash NOT GLOB '*[^0-9a-f]*'),
    size       INTEGER NOT NULL CHECK (size >= 0),
    media_type TEXT NOT NULL DEFAULT 'application/octet-stream',
    created_at INTEGER NOT NULL,
    created_by INTEGER NOT NULL REFERENCES provenance (id)
) STRICT, WITHOUT ROWID;

CREATE TABLE attachments (
    node_id    TEXT NOT NULL CHECK (length(node_id) = 26),
    name       TEXT NOT NULL CHECK (length(name) BETWEEN 1 AND 255),
    hash       TEXT NOT NULL REFERENCES blobs (hash),
    created_at INTEGER NOT NULL,
    created_by INTEGER NOT NULL REFERENCES provenance (id),
    PRIMARY KEY (node_id, name)
) STRICT, WITHOUT ROWID;

CREATE INDEX attachments_hash ON attachments (hash);

-- Concurrent editing with Loro (section 21). The documents are in sync/.
CREATE TABLE loro_docs (
    node_id    TEXT PRIMARY KEY NOT NULL REFERENCES nodes (id) ON DELETE CASCADE,
    version    TEXT NOT NULL,
    updated_at INTEGER NOT NULL
) STRICT, WITHOUT ROWID;

-- A body written without Loro marks the node's document as behind (21.4).
CREATE TRIGGER loro_docs_body AFTER UPDATE OF body ON nodes
WHEN old.body IS NOT new.body BEGIN
    DELETE FROM loro_docs WHERE node_id = new.id;
END;

CREATE TABLE loro_peers (
    peer       TEXT PRIMARY KEY NOT NULL
               CHECK (length(peer) BETWEEN 1 AND 20 AND peer NOT GLOB '*[^0-9]*'),
    provenance INTEGER NOT NULL REFERENCES provenance (id),
    created_at INTEGER NOT NULL
) STRICT, WITHOUT ROWID;
```

Migration 5:

```sql
-- knode.db schema version 5, format 0: search imported Markdown paths.
-- Only derived search data changes; nodes, properties and history stay as they were.
DROP TRIGGER nodes_fts_insert;
DROP TRIGGER nodes_fts_delete;
DROP TRIGGER nodes_fts_update;
DROP TABLE nodes_fts;

CREATE VIEW nodes_fts_content AS
SELECT n.seq, n.id, n.title, n.plain, coalesce(p.value, '') AS markdown_path
FROM nodes n LEFT JOIN properties p ON p.node_id = n.id AND p.key = 'markdown.path';

CREATE VIRTUAL TABLE nodes_fts USING fts5 (
    title, plain, markdown_path,
    content = 'nodes_fts_content', content_rowid = 'seq',
    tokenize = 'unicode61 remove_diacritics 2',
    prefix = '2 3'
);
INSERT INTO nodes_fts (nodes_fts, rank) VALUES ('rank', 'bm25(5.0, 1.0, 2.0)');
INSERT INTO nodes_fts (nodes_fts) VALUES ('rebuild');

CREATE TRIGGER nodes_fts_insert AFTER INSERT ON nodes BEGIN
    INSERT INTO nodes_fts (rowid, title, plain, markdown_path)
    SELECT seq, title, plain, markdown_path FROM nodes_fts_content WHERE id = new.id;
END;

-- Delete before the foreign-key cascade removes the path property.
CREATE TRIGGER nodes_fts_delete BEFORE DELETE ON nodes BEGIN
    INSERT INTO nodes_fts (nodes_fts, rowid, title, plain, markdown_path)
    SELECT 'delete', seq, title, plain, markdown_path FROM nodes_fts_content WHERE id = old.id;
END;

CREATE TRIGGER nodes_fts_update AFTER UPDATE OF title, plain ON nodes BEGIN
    INSERT INTO nodes_fts (nodes_fts, rowid, title, plain, markdown_path)
    SELECT 'delete', old.seq, old.title, old.plain, markdown_path
    FROM nodes_fts_content WHERE id = new.id;
    INSERT INTO nodes_fts (rowid, title, plain, markdown_path)
    SELECT seq, title, plain, markdown_path FROM nodes_fts_content WHERE id = new.id;
END;

-- An AFTER INSERT trigger avoids deleting twice during INSERT ... ON CONFLICT UPDATE.
CREATE TRIGGER properties_fts_insert AFTER INSERT ON properties
WHEN new.key = 'markdown.path' BEGIN
    INSERT INTO nodes_fts (nodes_fts, rowid, title, plain, markdown_path)
    SELECT 'delete', seq, title, plain, '' FROM nodes_fts_content WHERE id = new.node_id;
    INSERT INTO nodes_fts (rowid, title, plain, markdown_path)
    SELECT seq, title, plain, markdown_path FROM nodes_fts_content WHERE id = new.node_id;
END;

CREATE TRIGGER properties_fts_before_delete BEFORE DELETE ON properties
WHEN old.key = 'markdown.path' BEGIN
    INSERT INTO nodes_fts (nodes_fts, rowid, title, plain, markdown_path)
    SELECT 'delete', seq, title, plain, markdown_path FROM nodes_fts_content WHERE id = old.node_id;
END;

CREATE TRIGGER properties_fts_delete AFTER DELETE ON properties
WHEN old.key = 'markdown.path' BEGIN
    INSERT INTO nodes_fts (rowid, title, plain, markdown_path)
    SELECT seq, title, plain, markdown_path FROM nodes_fts_content WHERE id = old.node_id;
END;

CREATE TRIGGER properties_fts_before_update BEFORE UPDATE OF node_id, key, value ON properties
WHEN old.key = 'markdown.path' OR new.key = 'markdown.path' BEGIN
    INSERT INTO nodes_fts (nodes_fts, rowid, title, plain, markdown_path)
    SELECT 'delete', seq, title, plain, markdown_path FROM nodes_fts_content
    WHERE id IN (old.node_id, new.node_id);
END;

CREATE TRIGGER properties_fts_update AFTER UPDATE OF node_id, key, value ON properties
WHEN old.key = 'markdown.path' OR new.key = 'markdown.path' BEGIN
    INSERT INTO nodes_fts (rowid, title, plain, markdown_path)
    SELECT seq, title, plain, markdown_path FROM nodes_fts_content
    WHERE id IN (old.node_id, new.node_id);
END;
```

Migration 6:

```sql
-- Schema version 6: what a device keeps to sync a space with the person's other devices.
-- Empty until sync is set up for the space, which also makes the triggers of sync-triggers.sql.

-- Small values: `device` (this device's id, present only when sync is set up), `clock`, `seq`...
CREATE TABLE sync_state (
    key   TEXT PRIMARY KEY NOT NULL,
    value TEXT NOT NULL
) STRICT, WITHOUT ROWID;

-- A space of before this version did not write over what it deleted: the first note erased for good
-- compacts the database, which leaves nothing of it.
INSERT INTO sync_state (key, value) SELECT 'residue', '1' WHERE EXISTS (SELECT 1 FROM changes);

-- Every device that ever wrote, and the last of its updates applied here.
CREATE TABLE sync_devices (
    id      INTEGER PRIMARY KEY,
    device  TEXT NOT NULL UNIQUE,
    applied INTEGER NOT NULL DEFAULT 0
) STRICT;

-- Last-writer-wins values. A NULL value is a removal.
CREATE TABLE sync_fields (
    entity TEXT NOT NULL,
    id     TEXT NOT NULL,
    field  TEXT NOT NULL,
    value  TEXT,
    clock  INTEGER NOT NULL,
    device INTEGER NOT NULL REFERENCES sync_devices (id),
    PRIMARY KEY (entity, id, field)
) STRICT, WITHOUT ROWID;

-- Sets. A member is present while some device's last add is newer than the add of that device
-- the removals had seen.
CREATE TABLE sync_members (
    entity  TEXT NOT NULL,
    id      TEXT NOT NULL,
    member  TEXT NOT NULL,
    device  INTEGER NOT NULL REFERENCES sync_devices (id),
    added   INTEGER NOT NULL DEFAULT 0,
    removed INTEGER NOT NULL DEFAULT 0,
    value   TEXT,
    PRIMARY KEY (entity, id, member, device)
) STRICT, WITHOUT ROWID;

CREATE INDEX sync_members_target ON sync_members (substr(member, -26)) WHERE entity = 'link';

-- The Loro documents of each node's body, kept after the node is deleted. `clock` and `device`
-- name a document. A node has more than one only when two copies of it were written apart before
-- they met: its text is that of the one edited last.
CREATE TABLE sync_docs (
    node_id TEXT NOT NULL,
    clock   INTEGER NOT NULL,
    device  INTEGER NOT NULL REFERENCES sync_devices (id),
    edited  INTEGER NOT NULL,
    doc     BLOB NOT NULL,
    PRIMARY KEY (node_id, clock, device)
) STRICT;

-- The documents of each note as they were when sync stopped, until the note goes in again: what
-- was written since is an edit of them.
CREATE TABLE sync_left (
    node_id TEXT NOT NULL,
    clock   INTEGER NOT NULL,
    device  INTEGER NOT NULL REFERENCES sync_devices (id),
    edited  INTEGER NOT NULL,
    doc     BLOB NOT NULL,
    PRIMARY KEY (node_id, clock, device)
) STRICT;

-- The documents as they were before they got other names for what a server lost: if it has it all
-- after all, from a newer backup, those names go away. `ends` is how far each peer went in the
-- document with the new names.
CREATE TABLE sync_unnamed (
    node_id TEXT NOT NULL,
    clock   INTEGER NOT NULL,
    device  TEXT NOT NULL,
    ends    BLOB NOT NULL,
    doc     BLOB NOT NULL,
    PRIMARY KEY (node_id, clock, device)
) STRICT;

-- The deleted notes that are the copy this device had of one erased for good on another. They are
-- of this device only, whether it syncs or not. `at` is when the news came, and `unseen` whether
-- the person wrote in it and has still to be told.
CREATE TABLE sync_aside (
    node_id TEXT PRIMARY KEY NOT NULL,
    at      INTEGER NOT NULL,
    unseen  INTEGER NOT NULL,
    waited  INTEGER NOT NULL,
    counted INTEGER NOT NULL
) STRICT, WITHOUT ROWID;

-- What the space had before sync and is not in the replicated state yet.
CREATE TABLE sync_base (
    n      INTEGER PRIMARY KEY,
    entity TEXT NOT NULL,
    id     TEXT NOT NULL,
    UNIQUE (entity, id)
) STRICT;

-- What changed here since the last capture.
CREATE TABLE sync_dirty (
    entity TEXT NOT NULL,
    id     TEXT NOT NULL,
    PRIMARY KEY (entity, id)
) STRICT, WITHOUT ROWID;

-- The name every device knows a change by.
CREATE TABLE sync_changes (
    uid       TEXT PRIMARY KEY NOT NULL,
    change_id INTEGER NOT NULL
) STRICT, WITHOUT ROWID;

CREATE INDEX sync_changes_change ON sync_changes (change_id);

-- Sealed updates of this device no carrier has taken yet.
CREATE TABLE sync_outbox (
    seq       INTEGER PRIMARY KEY,
    epoch     INTEGER NOT NULL,
    ct        BLOB NOT NULL,
    signature BLOB NOT NULL
) STRICT;

-- Verified updates waiting for another one that has not arrived.
CREATE TABLE sync_inbox (
    device  TEXT NOT NULL,
    seq     INTEGER NOT NULL,
    payload BLOB NOT NULL,
    PRIMARY KEY (device, seq)
) STRICT;

-- Changes of texts that build on others that are not here, taken out of an update so the rest of it
-- could be applied. `clock` and `device` name the document, `signer` is the device that sent them,
-- `seq` is the number of its update and `at` is when they came. `due` says that the document changed
-- since they were tried.
CREATE TABLE sync_held (
    n       INTEGER PRIMARY KEY,
    signer  TEXT NOT NULL,
    seq     INTEGER NOT NULL DEFAULT 0,
    node_id TEXT NOT NULL,
    clock   INTEGER NOT NULL,
    device  TEXT NOT NULL,
    edited  INTEGER NOT NULL,
    data    BLOB NOT NULL,
    at      INTEGER NOT NULL,
    due     INTEGER NOT NULL DEFAULT 0
) STRICT;

CREATE INDEX sync_held_node ON sync_held (node_id);
CREATE INDEX sync_held_signer ON sync_held (signer);
CREATE INDEX sync_held_at ON sync_held (at);
CREATE INDEX sync_held_due ON sync_held (n) WHERE due = 1;

-- Blobs a carrier is known to have.
CREATE TABLE sync_blobs (
    hash TEXT PRIMARY KEY NOT NULL
) STRICT, WITHOUT ROWID;
```

Migration 7:

```sql
-- Schema version 7: titles are compared in Unicode NFC, so an e with an accent is the same letter
-- however it was typed. SQL cannot do it: after this, the program makes nodes.title_key again from
-- the titles and, where a key or a path was not in NFC, reads again the links of every body.

-- What is no link that waits: [[ ]], and the name of a file of the node, written in a table.
DELETE FROM unresolved_links WHERE target_key = '' OR EXISTS (
    SELECT 1 FROM attachments a WHERE a.node_id = source_id AND a.name = target
);
```
