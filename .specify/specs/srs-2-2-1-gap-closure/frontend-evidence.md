# Frontend verification for T005, T008 and T049

## Before the fixes

`npm run test:e2e -- tests/finance.spec.ts tests/security.spec.ts` exited 1 against
the original production build. The public map popup turned the fixture name's
markup into a DOM element. The five finance cases reached the signed-in traveler
view and found the expected backend status and integer VND limit, then failed
because the progress bar was missing.

`npm run test:e2e -- --grep 'budget at (80|85|100|125)%'` exited 1 against that
build after adding the card color assertion. All four cards used the neutral
border even though the backend fixture returned a warning or exceeded status.

## After the fixes

Commands ran from `apps/web` using Node.js 24.22.2, also pinned in the frontend CI job.

| Command | Observed result |
| --- | --- |
| `npm ci && npm run typecheck` in a disposable source copy | Exit 0 on a clean install without generated Next.js types. npm flagged the ESLint 9 release as deprecated. |
| `npm run lint` | Exit 0. Six existing warnings for fonts and images. |
| `npm run typecheck` | Exit 0. |
| `npm run build` | Exit 0. Optimized Next.js production build generated all routes. |
| `npx playwright install chromium` | Exit 0 with Chromium already in the local cache. |
| `npm run test:e2e` | Seven passed against the new production build, including the logout case. |
| `CI=true npm run test:e2e` | Seven passed with CI settings and no retries. |
| `git diff --check -- apps/web .github/workflows/ci.yml` | Exit 0. |

The finance tests assert the backend alert text, card border, rendered fill
color and width, and the accessible percentage at 79.99%, 80%, 85%, 100% and
125%. The 85% test checks FOOD spending of 1.700.000 ₫ against a 2.000.000 ₫
limit. The 125% test verifies the fill stops at the end of the track without
losing the actual utilization in the accessible value. The public map case
checks that the name is visible literally and supplies no event-handler element.
The finance fixture verifies the traveler bearer token on the auth endpoint.

CI runs the frontend gates as separate required steps within its frontend job.
The workflow YAML was parsed locally. The GitHub-hosted job has not run here.
The Chromium installation command with `--with-deps --dry-run` identified 19
missing system packages on the local host and exited 1. The verified headless
suite used the existing local Chromium bundle. CI has an explicit browser and
system dependency installation step.

The baseline lock audited with `npm audit --package-lock-only --json --fetch-retries=0`
and the updated lock audited with `npm audit --json --fetch-retries=0` both
reported the same three findings. They affect MapLibre GL JS 4.7.1 and Next.js
15.5.29 through its bundled PostCSS 8.4.31. Runtime lockfile versions are unchanged.
