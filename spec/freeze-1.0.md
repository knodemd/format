# Towards .knode 1.0

**Status:** the questions of part 3 are decided; 1.0 is not frozen. The format is still
[version 0](knode-0.md), and its version does not change with this document. It holds the rules
of 1.0, how a space of each 0.x version gets there, what was decided on the way, and what is left.

## 1. Compatibility rules

The promise: **a space written by any version from 1.0 on can be read by every later 1.x
implementation, with nothing lost.**

### 1.1 How versions are numbered

| Number | Where | Changes when |
|---|---|---|
| Format version | `format` in `manifest.json` | A reader of the old one could no longer read the new one safely. `1` for all of 1.x |
| Schema version | `PRAGMA user_version` | The tables change. Goes on from the last one of format 0; never starts again |
| Document version | The title of the specification: 1.0, 1.1 | Every published revision. A new schema version is always a new 1.x. A revision that only makes the text clearer is 1.x.y |

Each document says which schema version it describes. Program versions, such as those of the Rust
crates, are separate and say nothing about the format.

### 1.2 What may change in 1.x

Only additions, with older data valid as it is:

- new tables, indexes, triggers and views of the database, and new columns with a default;
- new settings keys, property keys, kinds of node, link, view and folder, actions and rules;
- new optional fields in `manifest.json` and in the JSON objects the format defines;
- new files in the places the specification reserves;
- derived data (`nodes_fts`, embeddings, `plain`) made in another way, if the migration makes it
  again;
- closed lists, such as `grants.level` and `provenance.actor_kind`, with a new value, which needs a
  new schema version since the tables check them. A reader treats a value it does not know as the
  least it can mean: a level is no access, and an actor is not a person;
- anything in a section marked *recommended*, such as the ranking of a search.

### 1.3 What may not change in 1.x

- Removing or renaming a table, column, key or kind, or giving it another meaning.
- A constraint that refuses data that was valid.
- How ids, times, hashes and blob paths are written, and how a `[[link]]` is resolved, which includes
  how `title_key` is made from a title.
- The rules of `knode-1` chunks: other rules get another name.
- What a reader must keep although it does not know it.

Any of these needs format 2, with a migration from 1.

### 1.4 What implementations do

- A writer opens a space only at a schema version it knows, and brings older ones up to date.
- A program a person uses MAY open their space at a newer schema version of 1.x only to read, without
  migrating it or writing anything, and SHOULD say that it has to be updated to write. A program that
  serves agents MUST refuse it: a later version may add a rule that hides something from an agent, and
  a program that does not know the rule would show it. In format 0, where a version may change more,
  everyone refuses.
- A reader keeps what it does not know, and writes it back as it was.
- An implementation that says it supports 1.x reads every schema version from 1 to that of 1.x, and
  passes the [conformance suite](../conformance) of that version for the operations it has.
- A new schema version is published with its SQL, its cases in the suite, and a space of the version
  before it, before an implementation ships it.
- sqlite-vec and its tables are outside the promise. They are derived data, and may be dropped and
  made again (19.4).
- So are sync and its encryption: [sync-0.md](sync-0.md), the `sync_*` tables (5.10) and the settings
  `capture.others`, `capture.folder.<id>` and `capture.since`. A reader keeps them and does not read them.

## 2. Migration from every 0.x version

Every space of format 0 has a schema version, whatever program wrote it. Each migration runs in
order, in its own transaction ([section 13](knode-0.md#13-versions-and-migrations)); its SQL is in
the appendix and in [`conformance/migrations/`](../conformance/migrations).

| Schema version | What the space has | What happens to it |
|---|---|---|
| 1 | Nodes, tags, links, history, search | Migrations 2 to 7. Every version in `history` becomes a change, with its time and author. No agent has access, capture is on, and there are no folders |
| 2 | And properties | Migrations 3 to 7. As from 1; properties stay, and `markdown.path` is searched |
| 3 | And settings, folders, agents, grants, changes | Migrations 4 to 7. As from 5 |
| 4 | And link kinds, views, embeddings, attachments, Loro documents | Migrations 5 to 7. The search index is made again; the rest as from 5 |
| 5 | And search by path | Migrations 6 and 7. No row changes unless a title is not in NFC |
| 6 | And the tables of sync | Migration 7. Title keys are made again in NFC, and the links that changes |
| 7 | And title keys in NFC | Nothing |
| 8 and later, until the freeze | Not defined yet | To be added here, with a case in the suite, by the change that defines it |

Then, once, the step to format 1:

1. Bring the database to the schema version of 1.0, and commit.
2. Replace `manifest.json` atomically (section 2), with `format` as `1` and every other field as it
   was, unknown ones included.

A crash between the two leaves format 0 at the newest schema version, which is valid; opening the
space again does step 2. There is no way back: a program that knows only format 0 refuses the space
and changes nothing. An implementation SHOULD offer a copy of the package before step 1.

A manifest with `format` `0` and `user_version` `0` is not a space: it is a creation that did not
finish.

The suite proves the migrations from 1 to 6 today. The step to format 1 gets its cases, and programs
begin to write `1`, in the change that freezes 1.0: doing it before would promise what may still change.

## 3. Questions, decided

Questions 5 and 9 were settled first; the rest on 1 January 2027, as this document recommended.

| # | Question | Decision | Where |
|---|---|---|---|
| 1 | Does 1.0 write `format: 1`? | Yes, once, when it is frozen. `0` tells everyone the space may be a draft, and `1` is what the promise hangs on. Older programs refuse the space, as with any new schema version | Section 13 |
| 2 | What is in 1.0 of sync and encryption? | Nothing. [sync-0.md](sync-0.md) has its own version, and 1.0 says so. The `sync_*` tables (5.10) are private to the program that writes them, and outside the promise | Below |
| 3 | May a reader open a space with a newer schema version, only to read? | For the person whose space it is, yes, from 1.0 on. For agents, no | 1.4 |
| 4 | When is the id of the space checked? | Before migrating, so the database of another space is not touched | Section 13 |
| 5 | Are ids of the space in lower case accepted? | Yes, and written in upper case | Section 3 |
| 6 | Do `é` as one character and as `e` with an accent make the same title? | Yes: `title_key` and the path key are in NFC, from schema version 7 | Section 7.2 |
| 7 | What defines the Markdown rules? | The text of the specification and the cases of the suite. The parser is only what to do where both are silent | Section 6 |
| 8 | Is `exactly that schema` literal? | No: the same tables, columns, constraints, indexes, views and triggers. The text of the SQL may differ | Section 5 |
| 9 | What if the same file is attached again under the same name? | The attachment stays and nothing is recorded | Section 20.3 |
| 10 | What about keys Knode writes that were not in the document? | Those another program can use are defined. The rest belong to the importer that writes them, and are kept | Sections 5.3, 5.11 and 15.1 |
| 11 | Where may other programs keep their own data? | In settings and properties named `x.<program>.<name>`. No tables of their own | Section 5.9 |
| 12 | Is there a largest attachment? | Not in the format. A writer may have one; a reader opens a space with larger files | Section 20.1 |
| 13 | How is old history compacted? | It is not in 1.0. A reader does not take a gap in the history for damage, so 1.x can add it | Section 17.7 |

## 4. What is left before the freeze

- Add any schema version after 7 to section 2 and to the suite.
- Cover in the suite what it leaves out ([list](../conformance/README.md#what-it-does-not-cover)), or
  mark those sections as recommended.
- Review every section of the document with someone who did not write it. An implementation in
  another language that passes the suite is the best proof; the example reader covers only reading.
- Copy the document to `knode-1.md` with the rules of part 1 in its section 13, write `format` as `1`
  with its cases, tag a release candidate and announce it.
