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
- **Result:** 11 agents, 5 skills, their scripts, references, templates, tests and the worked example. `load_test.py` is new: it loads one
  pack on a throwaway server, in place of a private tool. The leak gate passes on the tree and the history, and fails on a planted name,
  email, home path and change number. From a clone in another folder with an empty home: the trial example read back 13 of 13 checks on a 26.4
  server, and a pack from `dp_new.py` with one tree from `tree_builder.py` built, loaded and passed `dp_test --level full`.

## Defect 1: a release passed without its static check
- **Symptom:** a full run with no static checker ended in a plain `result: PASSED`.
- **Root cause:** `Run.row` keeps extra fields in the row's `detail`; `exit_code` and `verdict_line` looked for `not_validated` on the row itself.
- **Introduced by:** revision 1. **Found by:** the real server run; no test covered the result line.
- **Fix:** one helper, `not_validated(rows)`, reads the detail. **Prevention:** `NotValidated` in `tests/test_dp_test.py` makes its rows with
  the real `s_static` and `Run.row`, and fails on the old code.

## Defect 2: tests crashed when settings were missing
- **Symptom:** 20 failures and 36 errors in a clean clone with no settings.
- **Root cause:** tests that read vanilla reports had no skip; two tests that fake a server boot relied on the EULA setting.
- **Introduced by:** revision 1, which took the built-in paths away. **Found by:** the clean-clone run.
- **Fix:** those tests skip and are counted; the two set the EULA value themselves, for a fake jar that never starts. **Prevention:** run the
  suite with and without settings before a release.

## Revision 2: MIT licence
- **Reason:** the user chose MIT. Without a licence nobody may reuse the plugin, and the plugin directory refuses it.
- **Plan:** a `LICENSE` file, `"license": "MIT"` in `plugin.json`, a line in the README, `LICENSE` in the manifest.
  `docs/ORIGINS.md` lists no third-party code, so one licence covers every file. No design vet: a trivial change.
- **Checks:** the leak gate fails while `LICENSE` is missing from the manifest and passes once it is listed; the plugin validates.
- **Result:** as planned. Gate failed on the unlisted `LICENSE`, then passed; the plugin validates and the directory's licence objection is
  gone (it still asks for an icon); tests with no settings: 582 passed, 0 failed, 91 skipped.

## Revision 3: the author's public name
- **Reason:** the author name and commit address were placeholders, and the address could belong to someone else. The user chose their
  public name.
- **Plan:** the name in `plugin.json` and `LICENSE`; the author's own GitHub no-reply address on every commit, rewriting the earlier ones
  (nothing was pushed). The leak gate accepts the name on those two lines and as a commit author, and nowhere else. No design vet: trivial.
- **Checks:** file trees unchanged by the rewrite; the gate passes on files and history, and fails on the name planted in another file.
- **Result:** as planned; trees, dates and messages are the same before and after the rewrite. The gate passes, and fails in a scratch clone
  on the name planted in the README and on a commit by a lookalike author.

## Revision 4: a plugin icon
- **Reason:** the plugin directory warns without one, and may only take it with the first submission. The user picked the forge design.
- **Plan:** `.claude-plugin/icon.png`, 1024 x 1024, and `tools/make_icon.py`, which draws it (voxels from code, no game texture). One spark
  that touched the block moves clear of it. No design vet: the user approved the picture.
- **Checks:** the script redraws the same bytes; no metadata in the file; the gate fails while the two files are unlisted, then passes; the
  plugin validates with no icon warning.
- **Result:** as planned. Tests with no settings: 582 passed, 0 failed, 91 skipped.
