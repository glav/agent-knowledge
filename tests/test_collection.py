import subprocess
import tempfile
import unittest
from pathlib import Path

from tools.agent_knowledge import query, render


def sample(key, **overrides):
    return {
        "id": key,
        "kind": "lessons",
        "summary": f"Placeholder {key}",
        "scope": ["widget"],
        "body": f"Fixture {key}",
        "review_on": "2099-12-31",
        "status": "active",
        "evidence": "Synthetic unit test fixture",
    } | overrides


class CollectionTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.git("init", "-q", "-b", "main")
        self.folder = self.root / "lessons"
        self.folder.mkdir()

    def git(self, *args):
        subprocess.run(
            ["git", "-c", "user.name=test", "-c", "user.email=test@localhost", *args],
            check=True,
            cwd=self.root,
        )

    def commit(self, *entries):
        for entry in entries:
            (self.folder / (entry["id"] + ".md")).write_text(render(entry))
        self.git("add", ".")
        self.git("commit", "-qm", "fixture")

    def call(self, action, ref="main", **request):
        return query(self.root, ref, action, request)

    def test_uses_only_requested_commit_including_after_deletions(self):
        self.commit(sample("one", versions=["v3"]))
        first = self.call("search", query="Widget v3")
        self.assertNotIn("body", first["matches"][0])
        self.assertFalse(self.call("read", query="widget v30", id="one")["matches"])
        self.assertFalse(self.call("read", query="widget v3.1", id="one")["matches"])
        (self.folder / "one.md").unlink()
        self.assertTrue(self.call("read", query="widget v3", id="one")["matches"])
        self.commit(sample("two", scope=["another topic"]))
        self.assertFalse(self.call("search", query="widget v3")["matches"])
        self.assertTrue(self.call("search", first["revision"], query="widget v3")["matches"])
        self.assertFalse(self.call("search", query="unrelated")["matches"])

    def test_queries_from_subfolders_do_not_stale_the_shared_index(self):
        self.commit(sample("one"))
        self.assertEqual(query(self.folder, "main", "sync", {})["entries"], 1)
        self.commit(sample("one", summary="Updated"))
        query(self.folder, "main", "sync", {})
        self.assertEqual(self.call("search", query="widget")["matches"][0]["summary"], "Updated")

    def test_missing_promised_blob_fails_without_fetching_or_caching_a_partial_index(self):
        self.commit(sample("one"))
        self.git("config", "uploadpack.allowFilter", "true")
        partial = self.root / "partial"
        self.git("clone", "-q", "--filter=blob:none", "--no-checkout", self.root.as_uri(), partial)
        for action in ("search", "preview"):
            with self.assertRaisesRegex(ValueError, "lessons/one.md"):
                query(partial, "main", action, {"query": "widget", "entry": sample("two")})
        missing = subprocess.check_output(
            ["git", "--no-lazy-fetch", "cat-file", "--batch-check"],
            cwd=partial,
            input=b"HEAD:lessons/one.md\n",
        )
        self.assertTrue(missing.endswith(b" missing\n"))

    def test_markdown_body_keeps_indentation_and_trailing_whitespace(self):
        self.commit(sample("one"))
        body = "    first line  \n\tsecond line\t  "
        proposal = sample("one", body="\r\n" + body + "\r\n")
        preview = self.call("preview", entry=proposal)
        self.assertTrue(preview["text"].endswith("\n\n" + body + "\n"))
        self.commit(proposal)
        match = self.call("read", query="widget", id="one")["matches"][0]
        self.assertEqual(match["body"], body)

    def test_preview_uses_proposed_links_without_changing_retrieval(self):
        one = sample("one", summary="Enable alpha")
        two = sample("two", summary="Disable alpha")
        replacement = two | {"supersedes": ["one"]}
        self.commit(one, replacement)
        preview = self.call("preview", entry=two)
        self.assertIn("Possible conflict: one", preview["findings"])
        self.assertEqual([m["id"] for m in self.call("search", query="widget")["matches"]], ["two"])
        self.commit(two)
        self.assertNotIn(
            "Possible conflict: one", self.call("preview", entry=replacement)["findings"]
        )
        self.assertFalse(self.call("search", query="widget")["matches"])

    def test_preview_and_periodic_checks(self):
        self.commit(sample("one", review_on="2000-01-01", related_to=["absent"]))
        proposal = sample("two", body="Fixture one")
        preview = self.call("preview", entry=proposal)
        self.assertIn("Duplicate text: one", preview["findings"])
        self.assertEqual(preview["text"], render(proposal))
        self.assertFalse((self.folder / "two.md").exists())
        findings = self.call("check")["findings"]
        self.assertTrue(any("Review due" in f["reason"] for f in findings))
        self.assertTrue(any("absent" in f["reason"] for f in findings))
        with self.assertRaises(ValueError):
            self.call("preview", entry=sample("../outside"))

    def test_conflicts_and_replacements_are_scoped(self):
        self.commit(
            sample("one", summary="Enable alpha"),
            sample("two", summary="Disable alpha"),
            sample("three", summary="Enable alpha", scope=["other"]),
        )
        self.assertFalse(self.call("search", query="widget")["matches"])
        self.assertTrue(self.call("search", query="other")["matches"])
        self.commit(sample("two", summary="Disable alpha", supersedes=["one"]))
        self.assertEqual([m["id"] for m in self.call("search", query="widget")["matches"]], ["two"])
        self.commit(sample("two", conflicts_with=["three"]))
        self.assertFalse(self.call("read", query="other", id="three")["matches"])
        self.commit(sample("two", status="retired", conflicts_with=["three"]))
        self.assertTrue(self.call("read", query="other", id="three")["matches"])

    def test_replaced_guidance_no_longer_blocks_matching_advice(self):
        self.commit(
            sample("one", summary="Enable alpha", conflicts_with=["two"]),
            sample("two", summary="Disable alpha"),
            sample("three", summary="Enable alpha", supersedes=["two"]),
        )
        matches = self.call("search", query="widget")["matches"]
        self.assertEqual({m["id"] for m in matches}, {"one", "three"})
        self.assertTrue(self.call("read", query="widget", id="one")["matches"])
