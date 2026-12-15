# Automation ledger — plan: automation-plan.md

Baseline: a840286, feat/srs221-safety, clean working tree.
Ruling: continue in the current checkout — the task extends its already published local data batch; moving the running service to a separate worktree adds unrelated deployment changes.
Ruling: use deterministic facts and public RSS search without a paid model/search dependency — no search/model credentials are configured; source text is data only.
Ruling: the previous proposal and the explicit implementation request authorize the design and local publication; no repeated approval gate.
Pre-flight: collector emits all 186 pending review entries for existing build_reviewed_records; only the 145 unresolved entries may contain new descriptions. prepare_reviewed preserves old accepted records and verifies source timestamp/payload drift.
Task 1: focused gate and collector tests passed (59 combined). Initial independent review reproduced branch, attribution, closure, copied-sentence and cache-key flaws; regression tests and stricter subject predicates fixed them before publication. Additional lowercase-address and historical-menu variants were also reproduced and blocked. Final re-review pending.
Ruling: public Bing search is robots-denied and Wikimedia endpoint probing is unreliable. Use fresh connected-search candidate exports for this batch; optional Brave Web Search API supports later unattended discovery without new dependencies. No denied endpoint is bypassed.
Original collector policy1 result is discovery-only and will never be published. Final run uses fresh policy2 binding and re-evaluates cached page evidence.
