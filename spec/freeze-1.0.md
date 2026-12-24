# Towards .knode 1.0

**Status:** proposal, for review. Nothing here is in force: the format is still
[version 0](knode-0.md), and its version does not change with this document. It holds the rules
proposed for 1.0, how a space of each 0.x version gets there, and the questions to close first.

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
- A reader keeps what it does not know, and writes it back as it was.
- An implementation that says it supports 1.x reads every schema version from 1 to that of 1.x, and
  passes the [conformance suite](../conformance) of that version for the operations it has.
- A new schema version is published with its SQL, its cases in the suite, and a space of the version
  before it, before an implementation ships it.
- sqlite-vec and its tables are outside the promise. They are derived data, and may be dropped and
  made again (19.4).

## 2. Migration from every 0.x version

Every space of format 0 has a schema version, whatever program wrote it. Each migration runs in
order, in its own transaction ([section 13](knode-0.md#13-versions-and-migrations)); its SQL is in
the appendix and in [`conformance/migrations/`](../conformance/migrations).

| Schema version | What the space has | What happens to it |
|---|---|---|
| 1 | Nodes, tags, links, history, search | Migrations 2 to 5. Every version in `history` becomes a change, with its time and author. No agent has access, capture is on, and there are no folders |
| 2 | And properties | Migrations 3 to 5. As from 1; properties stay, and `markdown.path` is searched |
| 3 | And settings, folders, agents, grants, changes | Migrations 4 and 5. No row changes |
| 4 | And link kinds, views, embeddings, attachments, Loro documents | Migration 5. Only the search index is made again |
| 5 | And search by path | Nothing |
| 6 and later, until the freeze | Not defined yet | To be added here, with a case in the suite, by the change that defines it |

Then, once, the step to format 1, if question 1 is answered as proposed:

1. Bring the database to the schema version of 1.0, and commit.
2. Replace `manifest.json` atomically (section 2), with `format` as `1` and every other field as it
   was, unknown ones included.

A crash between the two leaves format 0 at the newest schema version, which is valid; opening the
space again does step 2. There is no way back: a program that knows only format 0 refuses the space
and changes nothing. An implementation SHOULD offer a copy of the package before step 1.

A manifest with `format` `0` and `user_version` `0` is not a space: it is a creation that did not
finish.

The suite proves the migrations from 1 to 4 today. The step to format 1 needs its cases when
question 1 is closed.

## 3. Open questions

Each has a recommended answer. None is decided, except 5 and 9, which are settled and kept so the
numbers stay.

| # | Question | Recommended answer |
|---|---|---|
| 1 | **Does 1.0 write `format: 1`?** Section 13 says that `format` changes only when an old reader could not read safely, and that 1.0 starts from the schema of the last 0.x, so by that rule it would stay 0 | Yes, once. `0` tells everyone the space may be a draft, and `1` is what the promise hangs on. Amend section 13 to say so. Its cost is that older programs refuse the space, which any new schema version does too |
| 2 | **What is in 1.0 of sync and encryption?** Both are specified and implemented ([sync-0.md](sync-0.md)), but not in the suite | Freeze `knode-0.md` without them, and say in 1.0 that they are not part of it: `sync-0.md` has its own version. Do not freeze reserved names nobody has used |
| 3 | **May a reader open a space with a newer schema version, only to read?** Now it MUST refuse (13) | Yes for the person whose space it is, read only and without migrating, since 1.x only adds: an older phone can then show a space a newer Mac wrote. No for agents: a later version may add an access rule that hides something from an agent, and an older reader, not knowing it, would show it. A program that serves agents still refuses |
| 4 | **When is the id of the space checked?** Section 13 migrates first, so a database of another space is changed and then refused | Check it before migrating: `settings` is there from schema version 1 |
| 5 | **Are ids of the space in lower case accepted?** Section 3 says that readers accept them; Knode compared the manifest and the database as written, and refused | Settled: Knode accepts them now, and writes upper case |
| 6 | **Do `é` as one character and as `e` with an accent make the same title?** `title_key` does not say, and Knode treats them as two, so a link typed on one system may not find a file named on another | Same title: normalise `title_key` and the path key to NFC. A migration can make it again from the titles, but only before the freeze: later it would change where links point (1.3) |
| 7 | **What defines the Markdown rules?** Section 6 points at the tests of a crate in another repository, and at one version of a parser | The text of the specification with the cases of the suite. Move the cases that matter from knode-md, and mention the parser only as the reference |
| 8 | **Is `exactly that schema` literal?** (5) | The same tables, columns, constraints, indexes and triggers. The text of the SQL and its comments may differ |
| 9 | **What if the same file is attached again under the same name?** Section 20.3 gave it a free name; Knode keeps the attachment it has and records nothing | Settled: 20.3 says now what Knode does |
| 10 | **What about keys Knode writes that are not in the document?** `recordings.summaries`, `photos.location`, `storage.warn_at`; `recording.*` and `photo.*` properties; the kinds `chat` and `email` | Define them, as was done with `source.<id>`, or stop writing them into the space. 5.1 also has to list `markdown.folder` |
| 11 | **Where may other programs keep their own data?** Nothing stops two of them from choosing the same key | Reserve `x.<program>.` for settings and property keys, never used by the format. No tables of their own |
| 12 | **Is there a largest attachment?** Knode refuses more than 100 MB; the document says nothing | No limit in the format. A writer may have one; a reader must not fail on a larger file |
| 13 | **How is old history compacted?** Reserved in 14 and 17.7 | Leave it out of 1.0, but say now that a reader must not take a gap in `history` for damage, so 1.x can add it |

## 4. What is left before the freeze

- Close the questions above; each one that changes the document or the core is an issue of its own.
- Merge references to other spaces (section 7.6, proposed in its own change), with their cases. They
  change how a `[[link]]` is resolved, which 1.x cannot (1.3), so they must land before the freeze.
- Add the schema versions after 5 to section 2 and to the suite.
- Cover in the suite what it leaves out ([list](../conformance/README.md#what-it-does-not-cover)), or
  mark those sections as recommended.
- Review every section of the document with someone who did not write it. An implementation in
  another language that passes the suite is the best proof; the example reader covers only reading.
- Copy the document to `knode-1.md` with the rules of part 1 in its section 13, tag a release
  candidate and announce it.
