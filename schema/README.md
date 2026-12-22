# Entry format, version 1

Place one UTF-8 file in `<kind>/<id>.md`. The first line is `---`, followed by
a JSON object (the JSON subset of YAML 1.2) and another `---` line. The remaining
Markdown is the `body`. The CLI accepts a single JSON object with the body included
and `preview` produces the canonical file. No executable instructions or includes.

| Field | Meaning |
| --- | --- |
| `id` | Stable across revisions, unique across kinds. Lowercase ASCII letters, digits and single separating hyphens, starting with a letter, up to 80 characters. |
| `kind` | `concepts`, `lessons`, `patterns`, `anti-patterns` or `skills`. |
| `summary` | One-line description with important qualifications (200 characters max). |
| `scope` | Non-empty array of precise topic phrases. One shared whole word, excluding common filler words, is enough for discovery. Use specific phrases: the best matching one appears in the preview. |
| `versions` | Optional list of applicable version labels. If present and nonempty, one must match too. |
| `evidence` | Public, non-identifying basis for the claim, one line (500 characters max). |
| `review_on` | Next review date, `YYYY-MM-DD`. Review due does not mean proven wrong. |
| `status` | `active` or `retired`. |
| `related_to`, `supersedes`, `conflicts_with` | Optional arrays of other IDs. The latter two withhold the superseded entry or both sides of a conflict respectively. |
| `body` | Self-contained Markdown (4,000 characters max). Include when it applies, the technique or observation, exceptions and how to verify it. |

Arrays hold up to 20 distinct strings of at most 80 characters each. Use stable IDs,
not paths, for links. A replacement permanently displaces its predecessors, even if it
is later retired; retired and superseded entries no longer block other advice as conflicts.
Version labels are literal (not ranges); `v3` does not match `v3.1`. Scope and version
matching are case-insensitive. Keep private sources and raw evidence outside the repository.
