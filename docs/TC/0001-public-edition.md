# 0001 Public edition

Opened 2026-12-30 09:54. Status: in progress.

**What this area is.** The whole public plugin: what it contains and the rules that keep it clean.

## Revision 1: first build
- **Reason:** the user wants an edition of the private plugin that is fit for public use.
- **Plan:** see `PLAN.md` (what ships, what is left out, what is generalised, how it is checked).
- **Checks:** leak gate passes and fails on planted strings; plugin validates; tests pass; one real server round.
- **Design Vet:** 255k tokens (advisor 129k, adversary 126k), both REJECT with fixes, all taken - caught: an explicit file
  manifest, reuse of the existing leak checker, a skipped check must never read as a pass (release level), author names in
  git history, tests from a relocated clean install, reference and import checks, vendored-code origins.
