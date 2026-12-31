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

## Revision 5: check with MCDDD, offer MCVIEW, both from elkonia.com
- **Reason:** the user: the plugin "should check MCDDD and offer MCView as it's an integral part", using the website elkonia.com. Until now
  MCDDD was a setting for a tool the README called "not included", so nobody outside could run the static check and no release could pass.
- **Measured:** `https://elkonia.com/mcddd/mcddd.zip` and `.../mcjig/mcjig.zip` are public. The MCDDD zip has no version data: alone it reports
  `complete: false` on a clean pack and calls an unknown command a warning. With the site's `spec/<mc>/commands.json`,
  `spec/<mc>/registries.json` and `spec/mcdoc/symbols.json` beside it, a clean pack is `complete: true` and the unknown command is an error.
  MCVIEW has no download: it is a web page that opens a pack in the browser.
- **Plan:**
  1. `scripts/get_tools.py` (new, stdlib): when the user runs it, it downloads MCDDD with its data for 26.3 and 26.4, and MCJIG, over https
     from elkonia.com only, into `tools/` beside the config file (`~/.packsmith/tools`). It unpacks into a new folder, accepts only
     `<tool>/*.py` members, runs the new copy once, then swaps it in; a failure leaves the old copy. It prints address, size and SHA-256.
     Nothing else ever downloads.
  2. `scripts/_config.py`: `mcddd_dir` and `mcjig_dir`, when not set, mean that folder if the tool is in it. `_config.py` says so.
  3. `scripts/dp_test.py`: with no MCDDD the static row stays SKIP, NOT VALIDATED and names the command that gets it and the web page. After a
     run on a zip that holds structures it prints one line: the MCVIEW address and the zip to drop there. It opens nothing itself.
  4. Agents and skills: the static check is a standard gate, not an optional one. Where a build is looked at (dp-design renders, dp-test, the
     structure builders' reports) MCVIEW is offered. README: a section on both, and what the site records.
  5. `plugin.json`: `homepage` and the author's `url` on elkonia.com. The private name list lets through that address with the tool pages only.
- **Checks:** a real download into an empty config folder, then a clean and a broken pack through `dp_test`'s static step; negatives: no tool, a
  failed download over a good copy, a zip with a path outside its folder; leak gate passes, and fails on the bare word planted elsewhere; full tests.
- **Design Vet:** 259k tokens for the pair, both REJECT with fixes. Caught: an incomplete MCDDD run was a plain WARN, so a release could pass on it.
  Taken: an incomplete run is NOT VALIDATED; the downloader refuses redirects, caps sizes, rejects a whole zip that holds anything unexpected, swaps tool
  and data together, and needs `complete: true` for every version before the swap; agents never run it unasked; the date and hashes are kept.
  Not taken: (a) hashes pinned in this repository: the site keeps one address per tool and updates it often, so a pin would break the download
  at the next update. The trust is https to the author's own site, the same author as this plugin; the README says so. (b) No downloader, only
  instructions: five files in an exact layout by hand. (c) "MCVIEW uploads the pack": read from the page's code, a dropped pack stays in the
  browser and only counts are sent. The MCDDD page does send a pack's description and result and lists its name, so the README says that.
- **Result:** as designed. From an empty config folder the real download gave MCDDD 3.12.2 (with 26.3 and 26.4 data) and MCJIG, both tried out
  before the swap. Through the real static step: a clean 26.4 pack PASS; a broken one FAIL, 2 errors; a 26.2 target, which has no data, NOT
  VALIDATED and the release NOT PASSED. Tests with no settings: 590 passed, 0 failed, 91 skipped. The gate failed while the two new files were
  unlisted. A full run on a real 26.4 server, with only
  the downloaded checkers: static PASS, load PASS, result PASSED, and the viewer line last. Not tried: the agents in a live session.

## Revision 6: install from GitHub
- **Reason:** the user chose to publish the repository; the README had no install command.
- **Plan:** `.claude-plugin/marketplace.json`, which lists this one plugin, and the install commands in the README. The leak gate accepts the
  repository's address on those lines only. No design vet: trivial.
- **Checks:** the plugin and the marketplace file validate; the leak gate passes; after the push, an install from the public address.
