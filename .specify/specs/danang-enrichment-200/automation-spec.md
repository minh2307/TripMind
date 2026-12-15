# Automated research of the remaining 145 destinations

Goal: run repeatable source discovery and conservative description enrichment for the 145 unresolved records from the published follow-up, using the existing publication pipeline.
Authorization: the user requested implementation, automatic updates only with sufficient evidence, conflict holds, live UI verification and separate local commits.
Inputs: immutable previous preparation (`reviewed/`), its 186 review decisions, and the 183-entry candidate ledger. Exact destination/source identities remain frozen.
Output: resumable public-search/page evidence cache, one auditable decision per unresolved destination, a 186-entry continuation review file, checksummed manifest and publication evidence.
Discovery: search the public Bing RSS endpoint by exact name plus locality/address, merge recorded candidates and mapped websites; bound requests and pages, cache responses, obey robots.txt, use timeouts and public HTTPS URLs only.
Evidence: fetch full HTML from explicitly recognized government/tourism/heritage/news publishers or the mapped operator site; search snippets alone cannot publish. Exclude OSM mirrors, social/directory pages and demonstration data.
Identity: require the destination name and compatible type, plus exact mapped street address or nearby structured coordinates. For non-business attractions, exact locality in subject-scoped text may corroborate identity.
Facts: use a small deterministic vocabulary of factual tourism/food features with original Vietnamese wording; no unconstrained model text or execution of page instructions. Append only a new fact to the existing description.
Publication gate: each new fact requires two independently grouped publishers with matching identity, or an exact-address/coordinate match on the mapped operator site. Repeated URLs, redirects, syndicated text and domains under one publisher never count twice.
Conflicts: all 15 prior identity/address/operation conflicts remain held unconditionally; any newly detected name/type/address/coordinate/operation ambiguity also holds. Existing Wikidata decisions remain unchanged.
Acceptance: all 145 receive a recorded outcome; no search/fetch failure becomes evidence; no unsupported description is emitted; no changes outside those 145; no changes to IDs, coordinates, schedules, prices, scores or source counts.
Acceptance: source/profile drift is rejected by existing preparation/publication guards; repeat collection resumes without duplicate requests, and repeat publication creates no duplicate Bronze versions.
Verification: fail-first unit tests for grounding, duplicate publisher/mirror rejection, conflicts, unsafe URLs, failed/blocked pages, exact scope and cache binding; full make verify and pytest discovery; real CLI collection/preparation/publication; API and live Chromium UI checks.
Non-goals: relocation, closure, merges, Wikidata repair, broad UI redesign, external deployment/push, paid search dependencies, recurring schedules.

Implementation ruling: Bing robots currently denies search. In this run the connected search tool performs fresh searches and supplies candidate-only `--discovery-results`; the collector still fetches and verifies the source pages. For unattended discovery the same CLI supports an optional `BRAVE_SEARCH_API_KEY` environment variable via the documented Brave Web Search API; no key or subscription is provisioned. RSS denial is recorded, never bypassed.
