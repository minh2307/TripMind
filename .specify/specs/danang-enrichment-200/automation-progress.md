# Automation ledger — plan: automation-plan.md

Baseline: a840286, feat/srs221-safety, clean working tree.
Ruling: continue in the current checkout — the task extends its already published local data batch; moving the running service to a separate worktree adds unrelated deployment changes.
Ruling: use deterministic facts and public RSS search without a paid model/search dependency — no search/model credentials are configured; source text is data only.
Ruling: the previous proposal and the explicit implementation request authorize the design and local publication; no repeated approval gate.
Pre-flight: collector emits all 186 pending review entries for existing build_reviewed_records; only the 145 unresolved entries may contain new descriptions. prepare_reviewed preserves old accepted records and verifies source timestamp/payload drift.
Task 1: focused gate and collector tests passed (59 combined). Initial independent review reproduced branch, attribution, closure, copied-sentence and cache-key flaws; regression tests and stricter subject predicates fixed them before publication. Additional lowercase-address and historical-menu variants were also reproduced and blocked. Final re-review pending.
Ruling: public Bing search is robots-denied and Wikimedia endpoint probing is unreliable. Use fresh connected-search candidate exports for this batch; optional Brave Web Search API supports later unattended discovery without new dependencies. No denied endpoint is bypassed.
Original collector policy1 result is discovery-only and will never be published. Final run uses fresh policy2 binding and re-evaluates cached page evidence.
Task 1 complete: ef6250a. Final independent review reports no remaining concrete Important findings. Focused 64 tests pass; full `make verify` passes 364 tests and all contract checks; full pytest passes 364 with 55 opt-in infrastructure tests skipped. Web lint/typecheck exit0 with 5 pre-existing warnings.
Task 2 in progress: fresh connected searches cover145/145;1448 candidate occurrences,1307 distinct URLs. Final policy2 evaluator uses a fresh bound output and never publishes policy1 outcomes.

Task 2 result: policy3 final run covers145,0 eligible descriptions,123candidate-only,22held (15prior+7new ambiguous-source records). No publication because there are no description changes. Fresh guarded preparation produced the exact previous records/report checksums for all200. Offline sealed replay made0network requests and returned the same manifest.
Ruling: preserve accents for operation notices — real pages revealed “Đông của”/“đóng cửa” homophones and visitor directions falsely interpreted as relocation. Two fail-first regressions fix those holds; policy bumped to3 and all145 reevaluated in a fresh root. Final independent targeted review found no Important issue;66focused tests,366full unit tests and366full discovery tests pass (55live tests skipped).
