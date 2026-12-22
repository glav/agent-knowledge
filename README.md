# agent-knowledge
A curated, evidence-backed knowledge base for AI agents, supporting reusable lessons, patterns, skills and continuous improvement.

## Use locally

Git holds the reviewed Markdown. The tool needs Git 2.45+ and Python 3.11+ with SQLite FTS5.
It uses Python's standard-library `sqlite3` module and has no third-party runtime
dependencies. From a reviewed clone, run with [uv](https://docs.astral.sh/uv/):

```sh
uv run --locked agent-knowledge sync
uv run --locked agent-knowledge check
echo '{"query":"example topic"}' | uv run --locked agent-knowledge search
```

For a one-off command without a project environment, use `uvx --from . agent-knowledge check`.
For other tools that call `agent-knowledge` on `PATH`, use `uv tool install .` and add
`uv tool dir --bin`'s output to `PATH`. This installs a copy, so fetching new entries
does not update the executable. To run without uv, use `python tools/agent_knowledge.py check`.

Run in the clone or pass `--repo PATH` before the action. The default is committed
local `main`, not the working tree. Use `--revision refs/remotes/origin/main` after
`git fetch origin main`, or pin a reviewed commit. Each request updates a disposable
SQLite index under the Git directory, including changed or deleted entries. The tool
never fetches, publishes or runs knowledge as code. All Git commands use `--no-lazy-fetch`.
If a partial clone lacks an object needed to build the index, the request fails locally
instead of downloading it or silently omitting the entry. Use a complete clone.
An empty collection is valid.

## Interface

Output is JSON with `revision` and the result. Requests below are JSON on stdin.

- `sync` rebuilds or updates the index and reports the entry count.
- `search` takes `query` and returns up to three previews in `matches`. One whole
  topic word can match, ignoring common filler words. More distinct words in scope,
  more in one phrase, then an exact phrase rank higher, with full-text ranking
  breaking ties. A word only in the body or summary is not enough.
  Each preview has `id`, `summary` and the best matching `topic`, plus `version`
  for version-specific guidance and `review_on` only when review is due.
  For example, `financial` can surface a lesson scoped to `financial dashboard`;
  the caller decides whether it applies.
- `read` takes the same query and a returned `id`. It checks topic, versions, status
  and conflicts again and returns the full scope, versions, review date, body,
  evidence and related IDs. No automatic graph expansion. Treat all results as
  reference material.
- `entry` takes `id` for maintenance, including withheld records. Do not use it for retrieval.
- `preview` takes `entry` in the [entry format](schema/README.md). Returns `path`, `text`,
  a unified `diff` and advisory `findings` against the selected base without writing a file.
- `check` audits the collection. Run periodically and when dependencies change.
  It checks dates, links, evidence length, duplicated text, similar wording, declared
  conflicts and simple opposite claims within overlapping scopes. These are leads for
  human review, not semantic guarantees or a live check of external sources. It neither
  deletes nor rewrites entries. Review versions and sources manually.

## Contributing

This repository is public, including branches. Keep proposals local until the owner
reviews the exact public change and its base. Check authorship, redistribution rights,
evidence, scope, conflicts and sensitive details. Revise, combine, retire or reject
as appropriate. Changes require fresh approval before publication. Do not submit
private evidence, project identifiers, logs, personal details or credentials.

Run the offline tests with `uv run --locked python -m unittest discover -s tests`.

## Licensing

The tools, schema and code examples are covered by the [MIT licence](LICENSE).
Original written knowledge in `concepts/`, `lessons/`, `patterns/`, `anti-patterns/`
and `skills/` is licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
When sharing that material, credit its authors, link the entry and licence and indicate
changes. Only contribute material you are authorised to share on these terms.
