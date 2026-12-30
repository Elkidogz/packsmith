"""Scaffold a datapack boss fight from a JSON spec.

Pattern: an anchor-marker state machine, with the guards real fights turned out to need:
  - PortalCooldown on the boss and adds, so they cannot leave through a portal;
  - a fight id on the anchor, boss, adds and a pos marker that rides the boss, compared by every check;
  - death is counted ONLY when the pos marker's chunk is loaded and no boss of this fight is within 16 of it;
    a boss that is merely missing (unloaded, out of range) adds to a lost counter and withdraws with NO loot;
  - an orphan check: a boss whose anchor is gone vanishes;
  - spawn refuses while any boss or anchor of this kind exists;
  - Peaceful: spawn refuses, and a fight that turns Peaceful withdraws with NO loot before the death test - the game
    removes hostile mobs on Peaceful, which the death test would otherwise pay as a kill. The boss itself
    marks its fight gone on Peaceful too, for when its anchor sits unloaded through the switch. A boss mob Peaceful
    does NOT remove is refused and withdrawn all the same: no fights on Peaceful, by design.
  - a withdraw or a vanish sends the adds to y -300 before the kill, as it does the boss, so neither pays their
    vanilla drops; an add a player kills keeps its own. Adds never pick up items (CanPickUpLoot:0b; the
    mobs that ignore that flag are refused as adds), so a player's gear does not go into the void with them, and
    whatever rides the boss or an add is set down first. Known limit: a lead, saddle or item a player
    puts on an add is lost with it when the fight withdraws.
Plus an altar call (custom_data item on a respawn anchor with charges=0, scanned every 10 ticks, a
refused item tagged so it is told once).

Writes into a STAGING datapack (outside any git tree; see _staging.py). The pack adopts the files from there. Default version 26.4. Every spec value is validated before anything is written.

Spec (see templates/boss_spec.example.json):
  ns, id, name, color (bossbar colour; text uses TEXT_COLOR's chat colour for it), mob, health (<= 1024 incl. Moonlit), scale, attack, armor,
  equipment{slot: item_id}, leash (1-48), idle_withdraw, awaken_ticks,
  phases[{at (0-1 = fraction of max health, >1 = HP), title, effects[[id, amplifier]], adds{mob, count}}],
  call{block} or null, loot[{item, count, name}], books[path to give_*.mcfunction], moon_only,
  moonlit{health_mult, effects[[id, amp]]}
Unverified until a server run: phase timing in play, the moon gate (`time query minecraft:day repetition`, measured on 26.3) and the Moonlit buff.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _staging import inside, record, staging_dir  # noqa: E402
from _versions import target  # noqa: E402

TAG = "[scaffold_boss]"
REQUIRED = ("ns", "id", "name", "mob", "health")
BAR_COLORS = {"pink", "blue", "red", "green", "yellow", "purple", "white"}
# the spec's one colour serves the bossbar AND every text component, and pink and purple are
# bossbar colours but not chat colours (26.3 ChatFormatting has neither), so names and titles failed to load.
# light_purple for both.
TEXT_COLOR = {"pink": "light_purple", "purple": "light_purple"}
CHAT_COLORS = {"black", "dark_blue", "dark_green", "dark_aqua", "dark_red", "dark_purple", "gold", "gray", "dark_gray",
               "blue", "green", "aqua", "red", "light_purple", "yellow", "white"}
SLOTS = {"mainhand", "offhand", "head", "chest", "legs", "feet"}
RID = re.compile(r"^[a-z0-9_.-]+:[a-z0-9_./-]+$")
MAX_HEALTH = 1024  # the max_health attribute's ceiling
MOON_MULT = 1.5    # default Moonlit health multiplier (used by validate and build alike)

# - their classes override canPickUpLoot and never read the CanPickUpLoot flag (26.3
# javap: SulfurCube returns !hasBodyItem(); Allay picks up what matches its held item), so they are refused as adds.
# Known limit, recorded: a lead, saddle or item a player puts on an add goes with it when the fight withdraws.
PICKS_UP_ANYWAY = {"minecraft:sulfur_cube", "minecraft:allay"}


def snbt(s: str) -> str:
    return json.dumps(s, ensure_ascii=False)


def validate(spec: dict) -> list:
    """Every problem with the spec (empty list = OK). (8; )."""
    errs = []

    def walk(v, path):
        if isinstance(v, str) and ("\n" in v or "\r" in v):
            errs.append(f"{path}: newlines are not allowed (they would become extra commands)")
        elif isinstance(v, dict):
            for k, x in v.items():
                walk(x, f"{path}.{k}")
        elif isinstance(v, list):
            for i, x in enumerate(v):
                walk(x, f"{path}[{i}]")
    walk(spec, "spec")
    for k in REQUIRED:
        if k not in spec:
            errs.append(f"missing {k}")
    if errs:
        return errs
    if not re.fullmatch(r"[a-z0-9_.-]+", str(spec["ns"])):
        errs.append("ns must be a lowercase namespace")
    if not re.fullmatch(r"[a-z0-9_]+", str(spec["id"])):
        errs.append("id must be lowercase a-z, 0-9, _")
    if not RID.match(str(spec["mob"])):
        errs.append(f"mob {spec['mob']!r} is not a namespaced id")
    if spec.get("color", "red") not in BAR_COLORS:
        errs.append(f"color must be one of the bossbar colours {sorted(BAR_COLORS)}")
    hp = float(spec["health"])
    mult = float(spec["moonlit"].get("health_mult", MOON_MULT)) if spec.get("moonlit") else 1.0
    if not 1 <= hp or hp * mult > MAX_HEALTH or mult < 1:
        errs.append(f"health x moonlit multiplier must be 1..{MAX_HEALTH} (got {hp:g} x {mult:g})")
    if not 1 <= int(spec.get("leash", 32)) <= 48:
        errs.append("leash must be 1-48 blocks")
    for slot, item in spec.get("equipment", {}).items():
        if slot not in SLOTS or not RID.match(str(item)):
            errs.append(f"equipment {slot}: {item!r}")
    for i, ph in enumerate(spec.get("phases", [])):
        at = float(ph.get("at", 0))
        if not (0 < at < 1 or 1 < at < hp):
            errs.append(f"phases[{i}].at must be a fraction 0-1 or HP below health")
        for eff in ph.get("effects", []):
            if not RID.match(str(eff[0])) or not 0 <= int(eff[1]) <= 255:
                errs.append(f"phases[{i}] effect {eff!r}")
        if ph.get("adds") and (not RID.match(str(ph["adds"].get("mob", ""))) or not 1 <= int(ph["adds"].get("count", 1)) <= 10):
            errs.append(f"phases[{i}].adds must name a mob id and 1-10 adds")
        if ph.get("adds") and str(ph["adds"].get("mob", "")) in PICKS_UP_ANYWAY:
            errs.append(f"phases[{i}].adds: {ph['adds']['mob']} picks up items whatever CanPickUpLoot says, so a withdraw "
                        "would take a player's item into the void with it")
    for eff in (spec.get("moonlit") or {}).get("effects", []):
        if not RID.match(str(eff[0])) or not 0 <= int(eff[1]) <= 255:
            errs.append(f"moonlit effect {eff!r}")
    if spec.get("call") and not RID.match(str(spec["call"].get("block", "minecraft:respawn_anchor"))):
        errs.append("call.block must be a block id")
    for it in spec.get("loot", []):
        if not RID.match(str(it.get("item", ""))):
            errs.append(f"loot item {it!r}")
    return errs


def build(spec: dict, tgt) -> dict:
    """Return {relative path: text} for the whole boss."""
    ns, bid = spec["ns"], spec["id"]
    p = f"{ns}:{bid}"                       # function prefix
    t = f"{ns}.{bid}"                       # tag prefix
    o = f"{ns}.{bid}"                       # objective prefix (full: 26.3 has no length cap; truncation let two bosses share one)
    hp, color = float(spec["health"]), spec.get("color", "red")
    tcolor = TEXT_COLOR.get(color, color)  # the text colour for the bar colour
    leash, idle = int(spec.get("leash", 32)), int(spec.get("idle_withdraw", 1200))
    awaken = int(spec.get("awaken_ticks", 60))
    phases = sorted(spec.get("phases", []), key=lambda ph: -float(ph["at"]))
    moon = spec.get("moonlit")
    files = {}
    BOSS = f"@e[tag={t}.boss,tag={t}.mine]"          # this fight's boss (tagged 'mine' at the top of each tick)
    POS = f"@e[type=minecraft:marker,tag={t}.pos,tag={t}.mine]"

    def fn(path, *lines):
        files[f"data/{ns}/function/{bid}/{path}.mcfunction"] = (
            f"# {spec['name']} — {path}. Scaffolded by packsmith scaffold_boss.py. See README_ADOPT.md\n"
            + "\n".join(lines) + "\n")

    attrs = [f'{{id:"minecraft:max_health",base:{hp:g}}}']
    for key, attr in (("scale", "scale"), ("attack", "attack_damage"), ("armor", "armor")):
        if key in spec:
            attrs.append(f'{{id:"minecraft:{attr}",base:{float(spec[key]):g}}}')
    equip = ",".join(f'{slot}:{{id:{snbt(item)},count:1}}' for slot, item in spec.get("equipment", {}).items())
    drops = ",".join(f"{slot}:0.0f" for slot in spec.get("equipment", {}))
    summon = (f'summon {spec["mob"]} ~ ~ ~ {{Tags:["{t}.boss","{t}.new"],PortalCooldown:2147483647,'
              f'CustomName:{{text:{snbt(spec["name"])},color:{snbt(tcolor)}}},CustomNameVisible:1b,'
              f'PersistenceRequired:1b,DeathLootTable:"minecraft:empty",attributes:[{",".join(attrs)}],Health:{hp:g}f'
              + (f",equipment:{{{equip}}},drop_chances:{{{drops}}}" if equip else "") + "}")

    fn("load",
       *(f"scoreboard objectives add {o}.{x} dummy" for x in ("st", "hp", "max", "pct", "idle", "lost", "t", "fid", "moon", "clk")),
       f"scoreboard players set #eight {o}.moon 8", f"scoreboard players set #hundred {o}.pct 100",
       f"bossbar add {p} {{text:{snbt(spec['name'])},color:{snbt(tcolor)}}}",
       f"bossbar set {p} color {color}", f"bossbar set {p} max {int(hp)}")
    tick = [f"execute as @e[type=minecraft:marker,tag={t}.anchor] at @s run function {p}/anchor/tick",
            f"execute as @e[tag={t}.boss] at @s run function {p}/boss/orphan_check",
            f"execute unless entity @e[type=minecraft:marker,tag={t}.anchor] run bossbar set {p} players"]
    if spec.get("call"):
        blk = spec["call"].get("block", "minecraft:respawn_anchor")
        blk_state = blk + ("[charges=0]" if blk == "minecraft:respawn_anchor" else "")
        tick += [f"scoreboard players add #clock {o}.clk 1",
                 f"execute if score #clock {o}.clk matches 10.. run function {p}/altar_scan"]
        fn("altar_scan", f"scoreboard players set #clock {o}.clk 0",
           f'execute as @e[type=minecraft:item,tag=!{t}.refused,nbt={{Item:{{components:{{"minecraft:custom_data":'
           f'{{{ns}_call:{snbt(bid)}}}}}}}}}] at @s if block ~ ~-1 ~ {blk_state} run function {p}/call')
        fn("call",
           f"execute store result score #ok {o}.st run function {p}/can_spawn",
           f"execute if score #ok {o}.st matches 0 run return run tag @s add {t}.refused",
           "kill @s", f"function {p}/spawn")
    fn("tick", *tick)
    # can_spawn: 1 if a fight may start here, else tells the nearby players why (once per refused item) and 0.
    # the game removes hostile mobs on Peaceful, so no fight starts there
    can = [f"execute store result score #diff {o}.st run difficulty",
           f"execute if score #diff {o}.st matches 0 run tellraw @a[distance=..16] "
           f'{{text:{snbt(spec["name"] + " does not rise while the world is at peace.")},color:"gray"}}',
           f"execute if score #diff {o}.st matches 0 run return 0",
           f"execute if entity @e[tag={t}.boss] run tellraw @a[distance=..16] "
           f'{{text:"Something already stirs here or elsewhere.",color:"gray"}}',
           f"execute if entity @e[tag={t}.boss] run return 0",
           f"execute if entity @e[type=minecraft:marker,tag={t}.anchor] run return 0"]
    if spec.get("moon_only"):
        can += [f"function {p}/moon/read",
                f"execute unless score #phase {o}.moon matches 0 run tellraw @a[distance=..16] "
                f'{{text:{snbt(spec["name"] + " does not rise tonight. Wait for the full moon.")},color:"gray"}}',
                f"execute unless score #phase {o}.moon matches 0 run return 0"]
    fn("can_spawn", *can, "return 1")
    fn("spawn",
       f"execute store result score #ok {o}.st run function {p}/can_spawn",
       f"execute if score #ok {o}.st matches 0 run return fail",
       f'summon minecraft:marker ~ ~ ~ {{Tags:["{t}.anchor","{t}.new"]}}',
       f"execute as @e[type=minecraft:marker,tag={t}.anchor,tag={t}.new,limit=1] at @s run function {p}/anchor/init")
    init = [f"tag @s remove {t}.new",
            f"scoreboard players add #next {o}.fid 1",
            f"scoreboard players operation @s {o}.fid = #next {o}.fid",
            f"scoreboard players operation #cur {o}.fid = @s {o}.fid",
            *(f"scoreboard players set @s {o}.{x} 0" for x in ("t", "idle", "lost")), f"scoreboard players set @s {o}.st 1",
            f"bossbar set {p} max {int(hp)}", f"bossbar set {p} color {color}",       # reset any Moonlit leftovers
            f"bossbar set {p} name {{text:{snbt(spec['name'])},color:{snbt(tcolor)}}}",
            summon,
            f'summon minecraft:marker ~ ~ ~ {{Tags:["{t}.pos","{t}.new"]}}',
            f"execute as @e[tag={t}.new] run scoreboard players operation @s {o}.fid = #cur {o}.fid",
            f"execute as @e[tag={t}.boss,tag={t}.new,limit=1] run function {p}/boss/init",
            f"tag @e[tag={t}.new] remove {t}.new",
            f"title @a[distance=..48] title {{text:{snbt(spec['name'])},color:{snbt(tcolor)}}}"]
    fn("anchor/init", *init)
    boss_init = []
    if moon:
        boss_init += [f"function {p}/moon/read", f"execute if score #phase {o}.moon matches 0 run function {p}/moonlit"]
    fn("boss/init", *(boss_init or ["# no setup beyond the summon"]))
    fn("anchor/tick",
       f"scoreboard players operation #cur {o}.fid = @s {o}.fid",
       f"tag @e[tag={t}.mine] remove {t}.mine",
       f"execute as @e[tag={t}.boss] if score @s {o}.fid = #cur {o}.fid run tag @s add {t}.mine",
       f"execute as @e[tag={t}.add] if score @s {o}.fid = #cur {o}.fid run tag @s add {t}.mine",
       f"execute as @e[type=minecraft:marker,tag={t}.pos] if score @s {o}.fid = #cur {o}.fid run tag @s add {t}.mine",
       # Peaceful removes the boss without a death; withdraw (no loot) BEFORE the death test can pay it
       f"execute store result score #diff {o}.st run difficulty",
       f"execute if score #diff {o}.st matches 0 run return run function {p}/anchor/withdraw",
       f"scoreboard players add @s {o}.t 1",
       f"execute if score @s {o}.st matches 1 if score @s {o}.t matches {awaken}.. run scoreboard players set @s {o}.st 2",
       f"execute if entity @a[distance=..64,gamemode=!creative,gamemode=!spectator] run scoreboard players set @s {o}.idle 0",
       f"execute unless entity @a[distance=..64,gamemode=!creative,gamemode=!spectator] run scoreboard players add @s {o}.idle 1",
       f"execute if score @s {o}.idle matches {idle}.. run return run function {p}/anchor/withdraw",
       # leash FIRST, then the pos marker follows the boss: a pull must never look like a death
       f"execute as @e[tag={t}.boss,tag={t}.mine,distance={leash}..] run tp @s ~ ~ ~",
       # tp's destination takes exactly one entity (measured on a server)
       f"execute if entity {BOSS} run tp {POS} @e[tag={t}.boss,tag={t}.mine,limit=1]",
       f"execute if entity {BOSS} run scoreboard players set @s {o}.lost 0",
       f"execute as {BOSS} store result bossbar {p} value run data get entity @s Health",
       f"bossbar set {p} players @a[distance=..64]",
       f"execute if score @s {o}.st matches 2 as {BOSS} run function {p}/boss/phase_check",
       f"execute if score @s {o}.fid = #gone {o}.fid run return run function {p}/anchor/withdraw",
       # death only when the boss's last position is LOADED and no boss of this fight stands there
       f"execute if score @s {o}.st matches 2 at {POS} if loaded ~ ~ ~ unless entity @e[tag={t}.boss,tag={t}.mine,distance=..16] run return run function {p}/anchor/end",
       # missing but not provably dead: count, then withdraw with no loot
       f"execute unless entity {BOSS} run scoreboard players add @s {o}.lost 1",
       f"execute if score @s {o}.lost matches 200.. run function {p}/anchor/withdraw")
    pc = [f"execute store result score @s {o}.hp run data get entity @s Health",
          f"execute store result score @s {o}.max run attribute @s minecraft:max_health get",
          f"scoreboard players operation @s {o}.pct = @s {o}.hp",
          f"scoreboard players operation @s {o}.pct *= #hundred {o}.pct",
          f"scoreboard players operation @s {o}.pct /= @s {o}.max"]
    for k, ph in enumerate(phases, start=2):
        at = float(ph["at"])
        cond = f"{o}.pct matches ..{int(at * 100)}" if at < 1 else f"{o}.hp matches ..{int(at)}"
        pc.append(f"execute unless entity @s[tag={t}.p{k}] if score @s {cond} run function {p}/boss/phase_{k}")
        lines = [f"tag @s add {t}.p{k}"]
        for eff, amp in ph.get("effects", []):
            lines.append(f"effect give @s {eff} infinite {int(amp)} true")
        if ph.get("title"):
            lines.append(f"title @a[distance=..48] subtitle {{text:{snbt(ph['title'])},color:{snbt(tcolor)}}}")
            lines.append('title @a[distance=..48] title {text:""}')
        if ph.get("adds"):
            a = ph["adds"]
            for _ in range(int(a.get("count", 1))):
                lines.append(f'summon {a["mob"]} ~ ~ ~ {{Tags:["{t}.add","{t}.newadd"],PersistenceRequired:1b,CanPickUpLoot:0b,PortalCooldown:2147483647}}')
            lines += [f"execute as @e[tag={t}.newadd] run scoreboard players operation @s {o}.fid = #cur {o}.fid",
                      f"tag @e[tag={t}.newadd] remove {t}.newadd"]
        fn(f"boss/phase_{k}", *lines)
    fn("boss/phase_check", *pc)
    fn("boss/orphan_check",
       f"scoreboard players operation #b {o}.fid = @s {o}.fid",
       # Peaceful while the anchor's chunk is unloaded discards the boss with no vanish, and
       # the anchor would pay on reload; the boss marks its fight gone while it still ticks
       f"execute store result score #diff {o}.st run difficulty",
       f"execute if score #diff {o}.st matches 0 run scoreboard players operation #gone {o}.fid = @s {o}.fid",
       f"scoreboard players set #found {o}.lost 0",
       f"execute as @e[type=minecraft:marker,tag={t}.anchor] if score @s {o}.fid = #b {o}.fid run scoreboard players set #found {o}.lost 1",
       f"execute if score #found {o}.lost matches 1 run return run scoreboard players set @s {o}.lost 0",
       f"scoreboard players add @s {o}.lost 1",
       # 400 ticks of grace, sized for a player walking back in (measured 7.4 s)
       f"execute if score @s {o}.lost matches 400.. run function {p}/boss/vanish")
    fn("boss/vanish",
       f"scoreboard players operation #b {o}.fid = @s {o}.fid",
       # scores are not tied to chunks: the anchor withdraws on this even if its pos marker sat unloaded.
       # One slot: two fights of this boss vanishing before either anchor reloads would need a storage list.
       f"scoreboard players operation #gone {o}.fid = #b {o}.fid",
       f"execute as @e[type=minecraft:marker,tag={t}.pos] if score @s {o}.fid = #b {o}.fid run kill @s",
       # below the void floor first, so the kill drops nothing (and its XP and gear go with it); riders are set
       # down first, or the tp carries them into the void too
       f"execute as @e[tag={t}.add] if score @s {o}.fid = #b {o}.fid on passengers run ride @s dismount",
       f"execute as @e[tag={t}.add] if score @s {o}.fid = #b {o}.fid run tp @s ~ -300 ~",
       f"execute as @e[tag={t}.add] if score @s {o}.fid = #b {o}.fid run kill @s",
       "execute on passengers run ride @s dismount", f"tp @s ~ -300 ~", "kill @s")
    end = [f"execute at {POS} run loot spawn ~ ~1 ~ loot {ns}:entities/{bid}"]
    if spec.get("books"):
        end.append(f"execute at {POS} as @a[distance=..64,gamemode=!spectator] run function {p}/books/give")
    end += [f"kill @e[tag={t}.add,tag={t}.mine]", f"kill {BOSS}", f"kill {POS}", f"bossbar set {p} players",
            f'tellraw @a[distance=..64] {{text:{snbt(spec["name"] + " has fallen.")},color:{snbt(tcolor)}}}', "kill @s"]
    fn("anchor/end", *end)
    fn("anchor/withdraw",
       # the adds go below the void floor too before the kill, so a withdraw pays nothing; riders of the boss and
       # of the adds are set down first
       f"execute as {BOSS} on passengers run ride @s dismount", f"tp {BOSS} ~ -300 ~", f"kill {BOSS}",
       f"execute as @e[tag={t}.add,tag={t}.mine] on passengers run ride @s dismount",
       f"tp @e[tag={t}.add,tag={t}.mine] ~ -300 ~", f"kill @e[tag={t}.add,tag={t}.mine]", f"kill {POS}",
       f"bossbar set {p} players",
       f'tellraw @a[distance=..96] {{text:{snbt(spec["name"] + " withdraws into the dark.")},color:"gray"}}', "kill @s")
    # Moon: day count via `time query minecraft:day repetition` (26.3; `time query day` is the tick within the day).
    fn("moon/read",
       f"execute in minecraft:overworld store result score #day {o}.moon run time query minecraft:day repetition",
       f"scoreboard players operation #phase {o}.moon = #day {o}.moon",
       f"scoreboard players operation #phase {o}.moon %= #eight {o}.moon")
    if moon:
        mult = float(moon.get("health_mult", MOON_MULT))
        mlines = [f"attribute @s minecraft:max_health modifier add {ns}:{bid}_moonlit {mult - 1:g} add_multiplied_total",
                  f"data modify entity @s Health set value {hp * mult:g}f",
                  f"bossbar set {p} max {int(hp * mult)}", f"bossbar set {p} color white",
                  f"bossbar set {p} name {{text:{snbt(spec['name'] + ', the Moonlit')},color:\"white\"}}",
                  f"data modify entity @s CustomName set value {{text:{snbt(spec['name'] + ', the Moonlit')},color:\"white\"}}"]
        for eff, amp in moon.get("effects", [["minecraft:resistance", 0], ["minecraft:strength", 0]]):
            mlines.append(f"effect give @s {eff} infinite {int(amp)} true")
        fn("moonlit", *mlines)
    if spec.get("books"):
        lines = []
        for bp in spec["books"]:
            text = Path(bp).read_text(encoding="utf-8").splitlines()
            lines += [ln for ln in text if ln.startswith("give ")]
        fn("books/give", *lines)
    entries = []
    for it in spec.get("loot", []):
        fns = [tgt.loot_fn("set_count", count=int(it.get("count", 1)))]
        if it.get("name"):
            fns.append(tgt.loot_fn("set_components", components={"minecraft:custom_name": {"text": it["name"], "italic": False}}))
        entries.append({"type": "minecraft:item", "name": it["item"], tgt.loot_fns_key(): fns})
    files[f"data/{ns}/loot_table/entities/{bid}.json"] = json.dumps(
        {"type": "minecraft:entity", "pools": [{"rolls": 1, "entries": [e]} for e in entries]}, indent=1, ensure_ascii=False)
    files["data/minecraft/tags/function/load.json"] = json.dumps({"values": [f"{p}/load"]}, indent=1)
    files["data/minecraft/tags/function/tick.json"] = json.dumps({"values": [f"{p}/tick"]}, indent=1)
    files["pack.mcmeta"] = json.dumps({"pack": {"description": f"{spec['name']} (scaffold, {tgt.id})",
                                                "min_format": tgt.pack_format, "max_format": tgt.pack_format}}, indent=1)
    return files


def reassert(out: Path, ns: str) -> list:
    """Re-read every file: JSON parses; every 'function ns:x' named exists; the guards are present."""
    problems = []
    for f in out.rglob("*.json"):
        try:
            json.loads(f.read_text(encoding="utf-8"))
        except ValueError as e:
            problems.append(f"{f.relative_to(out)}: {e}")
    fdir = out / "data" / ns / "function"
    names = {str(f.relative_to(fdir)).replace("\\", "/")[:-len(".mcfunction")] for f in fdir.rglob("*.mcfunction")}
    text = ""
    for f in out.rglob("*.mcfunction"):
        body = "\n".join(ln for ln in f.read_text(encoding="utf-8").splitlines() if not ln.lstrip().startswith("#"))
        text += body + "\n"
        for ref in re.findall(rf"function {re.escape(ns)}:([\w/.-]+)", body):
            if ref not in names:
                problems.append(f"{f.relative_to(out)}: names missing function {ns}:{ref}")
    n, w = re.escape(ns), r"[\w.]+"
    # each guard names its whole line, so a sibling line cannot satisfy it (finding 3)
    guards = (r"PortalCooldown:2147483647",
              rf"at @e\[type=minecraft:marker,tag={w}\.pos,tag={w}\.mine\] if loaded ~ ~ ~ unless entity @e\[tag={w}\.boss,"
              rf"tag={w}\.mine,distance=\.\.16\] run return run function {n}:[\w/]+/anchor/end",
              rf"\.lost matches 200\.\. run function {n}:[\w/]+/anchor/withdraw",
              rf"if score @s {w}\.fid = #gone {w}\.fid run return run function {n}:[\w/]+/anchor/withdraw",
              rf"at @s run function {n}:[\w/]+/boss/orphan_check",
              rf"\.lost matches 400\.\. run function {n}:[\w/]+/boss/vanish",
              rf"tag={w}\.pos\] if score @s {w}\.fid = #b {w}\.fid run kill @s",
              rf"scoreboard players operation #gone {w}\.fid = #b {w}\.fid",
              rf"\.fid = #cur {w}\.fid run tag @s add {w}\.mine",
              # Peaceful refuses a spawn and withdraws a running fight
              rf"if score #diff {w}\.st matches 0 run return 0",
              rf"if score #diff {w}\.st matches 0 run return run function {n}:[\w/]+/anchor/withdraw",
              rf"if score #diff {w}\.st matches 0 run scoreboard players operation #gone {w}\.fid = @s {w}\.fid")
    for guard in guards:
        if not re.search(guard, text):  # -10-28, a boss counted dead while merely missing
            problems.append(f"guard missing from the generated functions: {guard!r}")
    # the Peaceful withdraw must come BEFORE the death test, or the death test pays first
    # (the exact withdraw line and the exact death-test line, so a decoy line cannot satisfy it:)
    peace_re = re.compile(rf"^execute if score #diff {w}\.st matches 0 run return run function {n}:[\w/]+/anchor/withdraw$")
    death_re = re.compile(rf"^execute .*if loaded ~ ~ ~ unless entity .* run return run function {n}:[\w/]+/anchor/end$")
    for tick in fdir.rglob("anchor/tick.mcfunction"):
        lines = tick.read_text(encoding="utf-8").splitlines()
        peace = [i for i, ln in enumerate(lines) if peace_re.match(ln)]
        death = [i for i, ln in enumerate(lines) if death_re.match(ln)]
        if len(peace) != 1 or len(death) != 1 or peace[0] > death[0]:
            problems.append(f"{tick.relative_to(out)}: the Peaceful withdraw does not precede the death test")
    # a withdraw and a vanish send the adds below the void floor IMMEDIATELY before killing them (exact
    # lines, exactly one pair per file), or the kill pays their vanilla drops
    # The tp and the dismount are DERIVED from the matched kill, so they move the very adds it kills.
    kills = {"anchor/withdraw": (re.compile(rf"^kill (@e\[tag=({w})\.add,tag=\2\.mine\])$"),
                                 lambda m: (f"execute as {m.group(1)} on passengers run ride @s dismount",
                                            f"tp {m.group(1)} ~ -300 ~")),
             "boss/vanish": (re.compile(rf"^(execute as @e\[tag=({w})\.add\] if score @s ({w})\.fid = #b \3\.fid) run kill @s$"),
                             lambda m: (f"{m.group(1)} on passengers run ride @s dismount", f"{m.group(1)} run tp @s ~ -300 ~"))}
    any_add_kill = re.compile(r"kill @e\[tag=[\w.]+\.add[,\]]|\.add\] .* run kill @s$")   # not a boss id 'adder'
    for name, (kill_re, want) in kills.items():
        files = list(fdir.rglob(f"{name}.mcfunction"))
        if not files:
            problems.append(f"{name}.mcfunction is missing, so the vanish and leash pair cannot be checked")
        for f in files:
            lines = f.read_text(encoding="utf-8").splitlines()
            hits = [(i, kill_re.match(ln)) for i, ln in enumerate(lines) if kill_re.match(ln)]
            others = [ln for ln in lines if any_add_kill.search(ln) and not kill_re.match(ln)]
            ok = len(hits) == 1 and not others
            if ok:
                i, m = hits[0]
                dismount, tp = want(m)
                ok = i >= 2 and lines[i - 1] == tp and lines[i - 2] == dismount
            if not ok:
                problems.append(f"{f.relative_to(out)}: the adds are not set down and sent to y -300 immediately before "
                                "they are killed (or another line kills them where they stand)")
    # the boss's own tp sets its riders down first too
    for name, boss_tp, boss_dismount in (("anchor/withdraw", re.compile(rf"^tp (@e\[tag=({w})\.boss,tag=\2\.mine\]) ~ -300 ~$"), None),
                                         ("boss/vanish", re.compile(r"^tp @s ~ -300 ~$"), "execute on passengers run ride @s dismount")):
        for f in fdir.rglob(f"{name}.mcfunction"):
            lines = f.read_text(encoding="utf-8").splitlines()
            idx = [i for i, ln in enumerate(lines) if boss_tp.match(ln)]
            want_line = (boss_dismount if boss_dismount else
                         f"execute as {boss_tp.match(lines[idx[0]]).group(1)} on passengers run ride @s dismount") if len(idx) == 1 else None
            if len(idx) != 1 or idx[0] < 1 or lines[idx[0] - 1] != want_line:
                problems.append(f"{f.relative_to(out)}: the boss's riders are not set down before its tp to y -300")
    # adds never pick up items: a player's gear in an add's hands would go into the void with it
    for f in fdir.rglob("boss/phase_*.mcfunction"):
        for ln in f.read_text(encoding="utf-8").splitlines():
            if ln.startswith("summon ") and re.search(rf'Tags:\["{w}\.add"', ln) and "CanPickUpLoot:0b" not in ln:
                problems.append(f"{f.relative_to(out)}: an add is summoned without CanPickUpLoot:0b")
    # every TEXT COMPONENT's colour is a chat colour (a bossbar colour is not). Scoped to {text:...} objects,
    # so a dye colour in a book's banner pattern is not judged; the generator writes color:"x".
    for col in sorted(set(re.findall(r'\{text:[^{}]*?color:"?([a-z_]+)"?', text)) - CHAT_COLORS):
        problems.append(f"text colour {col!r} is not a chat colour (bossbar colours pink/purple are not)")
    return problems


def main(argv=None) -> int:
    """Validate the spec, write the boss, re-read it."""
    ap = argparse.ArgumentParser(description="Scaffold a boss fight from a JSON spec into a staging datapack")
    ap.add_argument("spec", type=Path)
    ap.add_argument("--out", required=True, help="staging folder outside any git tree")
    ap.add_argument("--mc", default=None, help="version (default 26.4)")
    a = ap.parse_args(argv)
    if not a.spec.exists():
        print(f"{TAG} ERROR: missing spec {a.spec}", file=sys.stderr)
        return 1
    spec = json.loads(a.spec.read_text(encoding="utf-8"))
    errs = validate(spec)
    if errs:
        for e in errs:
            print(f"{TAG} ERROR: {e}", file=sys.stderr)
        return 1
    tgt = target(a.mc)
    files = build(spec, tgt)
    out = staging_dir(a.out, "scaffold_boss")
    for rel, text in files.items():
        f = inside(out, rel)
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text, encoding="utf-8")
    entry = f"- `function {spec['ns']}:{spec['id']}/spawn` (run at the arena centre)."
    call = (f"- an item with custom_data `{{{spec['ns']}_call:\"{spec['id']}\"}}` dropped on "
            f"{spec['call'].get('block', 'minecraft:respawn_anchor')} (scanned every 10 ticks)." if spec.get("call")
            else "- no altar call configured.")
    (out / "README_ADOPT.md").write_text(
        f"""# {spec['name']} — scaffolded boss ({tgt.id})

Made by packsmith `scaffold_boss.py` from `{a.spec.name}`. Adopt into a pack under that pack's
own TC: copy `data/{spec['ns']}/` into the pack and MERGE (do not replace) the pack's own
`data/minecraft/tags/function/load.json` and `tick.json` with the values here. Then run the pack's gates and MCDDD.

Entry points:
{entry}
{call}
{"- the full-moon gate applies to BOTH entry points." if spec.get('moon_only') else ""}

Guards: portal cooldown; fight ids; loot only when the boss's last position is loaded
and it is gone; a missing boss withdraws with no loot after 200 ticks; orphaned bosses vanish.

Not yet checked (needs a server run): phase timing in play, the leash, idle withdraw, loot and book delivery,
{"the full-moon gate, " if spec.get('moon_only') else ""}{"the Moonlit buff, " if spec.get('moonlit') else ""}and bossbar visibility.
""", encoding="utf-8")
    record(out, "scaffold_boss", [*files, "README_ADOPT.md"])
    problems = reassert(out, spec["ns"])
    if problems:
        for pr in problems:
            print(f"{TAG} FAIL {pr}", file=sys.stderr)
        return 1
    print(f"{TAG} wrote {len(files) + 1} files for {spec['ns']}:{spec['id']} ({tgt.id}) into {out}; re-read OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
