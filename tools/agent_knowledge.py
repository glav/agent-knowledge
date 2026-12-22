#!/usr/bin/env python3
"""Index committed Markdown and answer local JSON queries. No network or model required."""

import argparse
import difflib
import json
import re
import sqlite3
import subprocess
import sys
from contextlib import closing
from datetime import date
from pathlib import Path

KINDS = ("lessons", "patterns", "anti-patterns", "concepts", "skills")
LINKS = ("related_to", "supersedes", "conflicts_with")
ID = re.compile(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*")
NEGATIONS = {"no", "not", "never", "avoid", "without", "dont", "disable"}
STOP = {"a", "an", "and", "the", "of", "for", "to", "in", "is", "or", "on", "with"}


def words(text):
    return re.findall(r"\w+", text.casefold().replace("'", ""))


def valid_id(value):
    return isinstance(value, str) and len(value) <= 80 and ID.fullmatch(value)


def validate(entry):
    fields = {"id", "kind", "summary", "body", "scope", "review_on", "evidence", "status"}
    if (
        not isinstance(entry, dict)
        or not fields <= entry.keys()
        or entry.keys() - fields - {"versions", *LINKS}
    ):
        raise ValueError("Check the entry fields against the schema.")
    if not valid_id(entry["id"]) or entry["kind"] not in KINDS:
        raise ValueError("Choose a known kind and a short lowercase id with hyphens.")
    if entry["status"] not in ("active", "retired"):
        raise ValueError("Status must be active or retired.")
    for key, size in (("summary", 200), ("evidence", 500), ("body", 4000), ("review_on", 10)):
        text = entry[key]
        if not isinstance(text, str) or not text.strip() or len(text) > size or "\0" in text:
            raise ValueError(f"Supply {key} (1-{size} characters).")
        if key != "body" and len(text.splitlines()) != 1:
            raise ValueError(f"Use a single line for {key}.")
    if date.fromisoformat(entry["review_on"]).isoformat() != entry["review_on"]:
        raise ValueError("Use YYYY-MM-DD for review_on.")
    for key in ("scope", "versions", *LINKS):
        values = entry.get(key, [])
        if not isinstance(values, list) or len(values) > 20 or (key == "scope" and not values):
            raise ValueError(f"Check the {key} list.")
        for item in values:
            if not isinstance(item, str) or not words(item) or len(item) > 80:
                raise ValueError(f"Invalid {key} item.")
            if key in LINKS and (not valid_id(item) or item == entry["id"]):
                raise ValueError(f"Invalid link in {key}.")
        if len(set(values)) != len(values):
            raise ValueError(f"Repeated item in {key}.")
    return f"{entry['kind']}/{entry['id']}.md"


def render(entry):
    validate(entry)
    meta = {k: v for k, v in entry.items() if k != "body"}
    header = json.dumps(meta, indent=2, ensure_ascii=False, sort_keys=True)
    body = entry["body"].strip("\r\n")
    return f"---\n{header}\n---\n\n{body}\n"


def parse(text):
    if not text.startswith("---\n"):
        raise ValueError("Missing front matter.")
    header, body = text[4:].split("\n---\n", 1)
    meta = json.loads(header)
    if not isinstance(meta, dict) or "body" in meta:
        raise ValueError("Expected metadata followed by Markdown.")
    return dict(meta, body=body.strip("\r\n"))


def git(repo, *args, data=None):
    return subprocess.run(
        ["git", "--no-lazy-fetch", "--no-replace-objects", *args],
        cwd=repo,
        input=data,
        check=True,
        capture_output=True,
    ).stdout


def revision(repo, ref):
    return (
        git(repo, "rev-parse", "--verify", "--end-of-options", ref + "^{commit}").decode().strip()
    )


def files(repo, rev, previous):
    # cat-file reports "missing" for both deletions and absent promised objects.
    if previous:
        changes = git(
            repo, "diff", "--no-renames", "--name-status", "-z", previous, rev, "--", *KINDS
        )
        fields = changes.split(b"\0")[:-1]
        return {
            path.decode(): status != b"D"
            for status, path in zip(fields[::2], fields[1::2], strict=True)
            if path.endswith(b".md")
        }
    names = git(repo, "ls-tree", "-r", "--name-only", "-z", rev, "--", *KINDS)
    return {p.decode(): True for p in names.split(b"\0") if p.endswith(b".md")}


def insert_links(db, entry):
    db.executemany(
        "INSERT INTO links VALUES(?,?,?)",
        ((entry["id"], name, target) for name in LINKS for target in entry.get(name, [])),
    )


def signature(entry):
    terms = words(entry["summary"])
    claim = sorted(set(terms) - STOP - NEGATIONS - {"always", "enable"})
    return " ".join(claim), bool(NEGATIONS.intersection(terms))


def update(db, repo, rev):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS snapshot(revision TEXT);
        CREATE TABLE IF NOT EXISTS entries(
            id TEXT PRIMARY KEY, path TEXT UNIQUE, data TEXT, original TEXT,
            claim TEXT, negative INTEGER, content TEXT
        );
        CREATE INDEX IF NOT EXISTS claims ON entries(claim);
        CREATE INDEX IF NOT EXISTS contents ON entries(content);
        CREATE TABLE IF NOT EXISTS links(
            source TEXT, relation TEXT, target TEXT, PRIMARY KEY(source, relation, target)
        );
        CREATE INDEX IF NOT EXISTS backlinks ON links(target, relation);
        CREATE VIRTUAL TABLE IF NOT EXISTS search USING fts5(id UNINDEXED, scope, summary, body);
    """)
    db.execute("BEGIN IMMEDIATE")
    old = db.execute("SELECT revision FROM snapshot").fetchone()
    if old and old[0] == rev:
        return
    previous = old[0] if old else None
    if previous:
        try:
            revision(repo, previous)
        except subprocess.CalledProcessError:
            previous = None
    if not previous:
        for table in ("entries", "links", "search"):
            db.execute(f"DELETE FROM {table}")
    changes = files(repo, rev, previous)
    for path in changes:
        found = db.execute("SELECT id,rowid FROM entries WHERE path=?", (path,)).fetchone()
        if found:
            db.execute("DELETE FROM links WHERE source=?", (found[0],))
            db.execute("DELETE FROM search WHERE rowid=?", (found[1],))
            db.execute("DELETE FROM entries WHERE path=?", (path,))
    paths = sorted(path for path, present in changes.items() if present)
    for offset in range(0, len(paths), 128):
        batch = paths[offset : offset + 128]
        if any("\n" in p or "\r" in p for p in batch):
            raise ValueError("Unexpected newline in an entry path.")
        requests = "".join(f"{rev}:{p}\n" for p in batch).encode()
        blobs = git(repo, "cat-file", "--batch", data=requests)
        for path in batch:
            header, blobs = blobs.split(b"\n", 1)
            if header.endswith(b" missing"):
                raise ValueError(f"Missing local Git object for {path}. Use a complete clone.")
            _, kind, size = header.split()
            if kind != b"blob" or int(size) > 65536:
                raise ValueError(f"Not a small Markdown file: {path}")
            original = blobs[: int(size)].decode()
            blobs = blobs[int(size) + 1 :]
            try:
                entry = parse(original)
                if validate(entry) != path:
                    raise ValueError("Path does not match the kind and id.")
            except ValueError as error:
                raise ValueError(f"{path}: {error}") from error
            key = entry["id"]
            row = db.execute(
                "INSERT INTO entries VALUES(?,?,?,?,?,?,?)",
                (
                    key,
                    path,
                    json.dumps(entry),
                    original,
                    *signature(entry),
                    " ".join(words(entry["body"])),
                ),
            )
            db.execute(
                "INSERT INTO search(rowid,id,scope,summary,body) VALUES(?,?,?,?,?)",
                (row.lastrowid, key, " ".join(entry["scope"]), entry["summary"], entry["body"]),
            )
            insert_links(db, entry)
    db.execute("DELETE FROM snapshot")
    db.execute("INSERT INTO snapshot VALUES(?)", (rev,))


def matches(query, value, *, version=False):
    # A dotted version must match the whole label, not a prefix of another release.
    start, end = (r"(?<!\w)(?<!\d\.)", r"(?!\w|\.\d)") if version else (r"(?<!\w)", r"(?!\w)")
    return re.search(start + re.escape(value.casefold()) + end, query) is not None


def topic_match(query, terms, scope):
    shared = set()
    best = (0, False)
    topic = None
    for phrase in scope:
        overlap = terms.intersection(words(phrase))
        if not overlap:
            continue
        shared.update(overlap)
        score = (len(overlap), matches(query, phrase))
        if score > best:
            best, topic = score, phrase
    return (len(shared), *best), topic


def overlaps(left, right):
    for field in ("scope", "versions"):
        a, b = ({v.casefold() for v in entry.get(field, [])} for entry in (left, right))
        if a and b and a.isdisjoint(b):
            return False
    return True


def current(db, entry):
    return (
        entry["status"] == "active"
        and not db.execute(
            "SELECT 1 FROM links WHERE target=? AND relation='supersedes'", (entry["id"],)
        ).fetchone()
    )


def held(db, entry):
    key = entry["id"]
    if not current(db, entry):
        return True
    for (data,) in db.execute(
        """
        SELECT data FROM entries WHERE id IN (
            SELECT target FROM links WHERE source=? AND relation='conflicts_with'
            UNION SELECT source FROM links WHERE target=? AND relation='conflicts_with'
        )""",
        (key, key),
    ):
        if current(db, json.loads(data)):
            return True
    claim, negative = signature(entry)
    if claim:
        for (data,) in db.execute(
            "SELECT data FROM entries WHERE claim=? AND negative!=?", (claim, negative)
        ):
            other = json.loads(data)
            if overlaps(entry, other) and current(db, other):
                return True
    return False


def ranked(db, text, limit=-1):
    tokens = sorted(set(words(text)) - STOP)[:64]
    if not tokens:
        return []
    query = " OR ".join(f'"{term}"' for term in tokens)
    return db.execute(
        """
        SELECT entries.data FROM search JOIN entries ON entries.rowid=search.rowid
        WHERE search MATCH ? ORDER BY bm25(search,0,4,2,1),entries.id LIMIT ?
    """,
        (query, limit),
    )


def retrieve(db, request, detail):
    query = request["query"].casefold()
    terms = set(words(query)) - STOP
    if detail:
        rows = db.execute("SELECT data FROM entries WHERE id=?", (request["id"],))
    else:
        rows = ranked(db, query)
    candidates = []
    for (data,) in rows:
        item = json.loads(data)
        score, topic = topic_match(query, terms, item["scope"])
        if not topic:
            continue
        preview = {"id": item["id"], "summary": item["summary"], "topic": topic}
        if versions := item.get("versions"):
            version = next((v for v in versions if matches(query, v, version=True)), None)
            if not version:
                continue
            preview["version"] = version
        if item["review_on"] <= date.today().isoformat():
            preview["review_on"] = item["review_on"]
        candidates.append((score, preview, item))

    # Stable sort keeps the full-text ranking for equally strong topic matches.
    candidates.sort(key=lambda row: row[0], reverse=True)
    result = []
    for _, preview, item in candidates:
        if held(db, item):
            continue
        if detail:
            fields = (
                "id",
                "summary",
                "review_on",
                "scope",
                "versions",
                "body",
                "evidence",
                "related_to",
            )
            return [{k: item[k] for k in fields if k in item}]
        result.append(preview)
        if len(result) == 3:
            break
    return result


def issues(db, entry):
    key = entry["id"]
    if entry["status"] == "retired":
        return
    if entry["review_on"] <= date.today().isoformat():
        yield "Review due; verify sources and applicable versions"
    if len(words(entry["evidence"])) < 3:
        yield "Check supporting evidence"
    for name in LINKS:
        for target in entry.get(name, []):
            found = db.execute("SELECT data FROM entries WHERE id=?", (target,)).fetchone()
            if not found:
                yield f"Missing {name} target: {target}"
            elif name == "conflicts_with" and current(db, json.loads(found[0])):
                yield f"Declared conflict: {target}"
    for source, relation, data in db.execute(
        "SELECT source,relation,data FROM links JOIN entries ON source=id WHERE target=?", (key,)
    ):
        if relation == "supersedes" or (
            relation == "conflicts_with" and current(db, json.loads(data))
        ):
            yield f"{relation} from {source}"
    claim, negative = signature(entry)
    content = " ".join(words(entry["body"]))
    candidates = db.execute("SELECT data FROM entries WHERE claim=? OR content=?", (claim, content))
    seen = {key}
    for rows in (candidates, ranked(db, entry["summary"], limit=50)):
        for (data,) in rows:
            other = json.loads(data)
            target = other["id"]
            if target in seen or not overlaps(entry, other) or not current(db, other):
                continue
            seen.add(target)
            second, opposite = signature(other)
            a, b = set(claim.split()), set(second.split())
            if claim and second == claim and negative != opposite:
                yield f"Possible conflict: {target}"
            elif content and content == " ".join(words(other["body"])):
                yield f"Duplicate text: {target}"
            elif a and len(a & b) / len(a | b) >= 0.6:
                yield f"Possible overlap: {target}"


def execute(db, action, request):
    if action in ("search", "read"):
        return {"matches": retrieve(db, request, action == "read")}
    if action == "check":
        return {
            "findings": [
                {"id": key, "reason": problem}
                for key, data in db.execute("SELECT id,data FROM entries ORDER BY id")
                for problem in issues(db, json.loads(data))
            ]
        }
    if action == "entry":
        found = db.execute("SELECT data FROM entries WHERE id=?", (request["id"],)).fetchone()
        if not found:
            raise ValueError("No such entry.")
        return {"entry": json.loads(found[0])}
    if action == "preview":
        entry = request["entry"]
        path = validate(entry)
        before = db.execute(
            "SELECT path,original FROM entries WHERE id=?", (entry["id"],)
        ).fetchone()
        if before and before[0] != path:
            raise ValueError("An id cannot change kind.")
        original = before[1] if before else ""
        text = render(entry)
        diff = "".join(
            difflib.unified_diff(
                original.splitlines(True),
                text.splitlines(True),
                fromfile="a/" + path if before else "/dev/null",
                tofile="b/" + path,
            )
        )
        if not diff:
            raise ValueError("No change to review.")
        # Other entries can become current again when a proposed edit removes a link.
        db.execute("SAVEPOINT preview")
        try:
            db.execute("DELETE FROM links WHERE source=?", (entry["id"],))
            insert_links(db, entry)
            findings = list(issues(db, entry))
        finally:
            db.execute("ROLLBACK TO preview")
            db.execute("RELEASE preview")
        return {"path": path, "text": text, "diff": diff, "findings": findings}
    return {"entries": db.execute("SELECT count(*) FROM entries").fetchone()[0]}


def query(repo, ref, action, request):
    # ls-tree and diff pathspecs are relative to cwd, but the cache is per checkout.
    repo = Path(git(repo, "rev-parse", "--show-toplevel").decode().rstrip("\n"))
    rev = revision(repo, ref)
    folder = Path(git(repo, "rev-parse", "--absolute-git-dir").decode().strip())
    # v1 cached bodies without significant indentation, even on unchanged revisions.
    with closing(sqlite3.connect(folder / "knowledge-v2.sqlite", timeout=30)) as db, db:
        update(db, repo, rev)
        return {"revision": rev, **execute(db, action, request)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--revision", default="refs/heads/main")
    parser.add_argument("action", choices=("sync", "search", "read", "check", "entry", "preview"))
    args = parser.parse_args()
    try:
        request = {} if args.action in ("sync", "check") else json.load(sys.stdin)
        print(json.dumps(query(args.repo, args.revision, args.action, request)))
    except (
        OSError,
        sqlite3.Error,
        subprocess.CalledProcessError,
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
    ) as error:
        sys.exit(f"Knowledge unavailable: {error}")


if __name__ == "__main__":
    main()
