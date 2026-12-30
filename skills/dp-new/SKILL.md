---
name: dp-new
description: "Start a new Minecraft datapack in one run - the folder, CLAUDE.md, src/ with pack.mcmeta and a load hook, a build script, tests/dp_test.json, the research/ folder dp-design needs, and a local git repository. Use when the user asks for a new pack or datapack project, or wants one set up; then go on to dp-design."
---

# dp-new: a new pack in one run

## 1. Settle these first

| what | default |
|---|---|
| pack name (folder and id) | ask; lower case, `_` between words |
| namespace | the pack name |
| title (a working name, not branding) | from the pack name |
| build types | ask or infer: castle, dungeon, village, house, ship, station, tower, underground, nether, end |
| test world | `<title> Preview`: the pack's ONE test world |
| where it goes | the `packs_root` setting, or `--root DIR` |

## 2. Run it

```
python -I -X utf8 "${CLAUDE_PLUGIN_ROOT}/scripts/dp_new.py" <pack> --ns <ns> --title "<Title>" \
    --build-types dungeon,castle --summary "<one or two sentences>" [--root DIR]
```

It refuses (exit 2, nothing written) a bad name, a title or summary holding a control character (a newline would become a
command line in `load.mcfunction`) or `{{`, an unknown build type, and an existing folder. A later failure removes what it
made, or says plainly that it could not. It makes a local git repository with one commit (`--no-git` skips that) and no
remote: publishing is the user's decision.

## 3. What the pack holds

| path | what |
|---|---|
| `CLAUDE.md` | the pack's working notes: namespace, build, test, the one test world |
| `src/pack.mcmeta` | the pack format for the target version (26.4 unless you pass `--mc`) |
| `src/data/<ns>/function/load.mcfunction` and the `minecraft` load tag | a comment-only load hook |
| `scripts/build.py` | zips `src/` to `dist/<Zip>_<mc>.<version>.zip`; older zips go to `dist/prev/` |
| `tests/dp_test.json` | the test file; `structures` is empty until the first build |
| `research/README.md`, `findings.md` | the dp-design phase 1 folder |

## 4. Then

- The dp-design skill: research, then `design/SPECIAL.md`, before any builder runs.
- Make the test world once, in the game. Every later build goes into it with `dp_test.py run ... --install`.
- First build: `scripts/build.py 0.1.0`, then `dp_test.py` at `--level full` (a round needs an earlier build to compare with).
