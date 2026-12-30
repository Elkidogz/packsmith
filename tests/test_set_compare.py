"""set_compare: a copy is found however it is dressed, honest buildings pass."""
import re
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import block_files as F  # noqa: E402
import set_compare as S  # noqa: E402

nbt = F.nbt


def box(a, x1, y1, z1, x2, y2, z2, v=1):
    a[y1:y2 + 1, z1:z2 + 1, x1:x2 + 1] = v


def hall():
    """lopsided on purpose: a turned or mirrored copy does not sit on the original"""
    a = np.zeros((14, 20, 26), int)
    box(a, 0, 0, 0, 25, 4, 19)
    box(a, 2, 5, 2, 9, 13, 8)
    box(a, 14, 5, 3, 24, 7, 10)
    a[:, 12:, 18:] = 0
    return a


def tower():
    a = np.zeros((30, 9, 9), int)
    box(a, 0, 0, 0, 8, 29, 8)
    return a


def block():
    a = np.zeros((9, 9, 9), int)
    box(a, 0, 0, 0, 8, 8, 8)
    return a


def ring():
    a = np.zeros((8, 24, 24), int)
    box(a, 0, 0, 0, 23, 7, 23)
    box(a, 5, 0, 5, 18, 7, 18, 0)
    return a


def long_house():
    a = np.zeros((7, 8, 34), int)
    box(a, 0, 0, 0, 33, 4, 7)
    box(a, 0, 5, 2, 33, 6, 5)
    return a


def save(tmp, name, a, stone="sandstone", slab=False):
    if slab:                                                          # stands on a full ground layer with a margin
        a = np.pad(a, ((1, 0), (3, 3), (3, 3)))
        a[0] = 2
    h, d, w = a.shape
    pal = [{"Name": "minecraft:" + n} for n in (stone, "grass_block")]
    cells = [{"pos": [nbt.Int(int(v)) for v in (x, y, z)], "state": nbt.Int(int(a[y, z, x]) - 1)}
             for y, z, x in zip(*np.nonzero(a))]
    p = tmp / f"{name}.nbt"
    nbt.save(str(p), {"size": [nbt.Int(v) for v in (w, h, d)], "palette": pal, "blocks": cells})
    return str(p)


def run(capsys, *args):
    code = S.main([str(a) for a in args])
    out = capsys.readouterr()
    return code, out.out + out.err


BIG = lambda a: a.repeat(2, 0).repeat(2, 1).repeat(2, 2)  # noqa: E731


@pytest.mark.parametrize("change", [lambda a: a, BIG, lambda a: np.rot90(a, 1, (1, 2)), lambda a: a[:, :, ::-1],
                                    lambda a: BIG(np.rot90(a[:, ::-1], 3, (1, 2)))],
                         ids=["recoloured", "twice as big", "turned", "mirrored", "all three"])
def test_a_copy_is_found(tmp_path, capsys, change):
    code, out = run(capsys, save(tmp_path, "a", hall()), save(tmp_path, "b", change(hall()), "red_sandstone"))
    assert code == 1 and "COPY" in out


def test_a_copy_standing_on_a_ground_slab_is_found(tmp_path, capsys):
    code, out = run(capsys, save(tmp_path, "a", hall()), save(tmp_path, "b", hall(), slab=True))
    assert code == 1 and "COPY" in out


def test_ground_layers_left_in_would_hide_it(tmp_path, capsys):
    code, _ = run(capsys, "--ground", 0, save(tmp_path, "a", hall()), save(tmp_path, "b", hall(), slab=True))
    assert code == 0


def test_honest_buildings_pass(tmp_path, capsys):
    code, out = run(capsys, *(save(tmp_path, f.__name__, f()) for f in (hall, tower, block, ring, long_house)))
    assert code == 0 and "COPY" not in out and "TOO ALIKE" not in out


def test_a_tower_is_not_a_block():
    assert S.likeness(tower() > 0, block() > 0) < S.SET


def test_one_plan_with_the_settings_changed_fails_as_a_set(tmp_path, capsys):
    files = []
    for i, (up, wing) in enumerate(((13, 7), (11, 8), (12, 6), (13, 9))):
        a = hall()
        a[up + 1:, 2:9, 2:10] = 0
        a[5:wing + 1, 3:11, 14:25] = 1
        a[wing + 1:, 3:11, 14:25] = 0
        files.append(save(tmp_path, f"p{i}", a))
    code, out = run(capsys, *files)
    assert code == 1 and "TOO ALIKE" in out


def test_small_set_says_the_set_rule_did_not_run(tmp_path, capsys):
    code, out = run(capsys, save(tmp_path, "a", tower()), save(tmp_path, "b", ring()))
    assert code == 0 and "SET SKIPPED" in out


def test_waiver_is_printed_and_never_exit_0(tmp_path, capsys):
    f = save(tmp_path, "a", hall()), save(tmp_path, "b", hall())
    code, out = run(capsys, *f, "--allow", "a+b=twin gatehouses")
    assert code == 3 and "WAIVED: twin gatehouses" in out
    with pytest.raises(SystemExit):
        run(capsys, *f, "--allow", "a+b=")


def test_unreadable_or_single_file_is_exit_2(tmp_path, capsys):
    bad = tmp_path / "bad.nbt"
    bad.write_bytes(b"not nbt")
    good = save(tmp_path, "a", hall())
    assert run(capsys, good, bad)[0] == 2
    assert run(capsys, good)[0] == 2


def test_same_name_in_two_folders_stays_apart(tmp_path, capsys):
    (tmp_path / "x").mkdir()
    code, out = run(capsys, save(tmp_path, "a", tower()), save(tmp_path / "x", "a", ring()))
    assert code == 0 and "1:a" in out and "2:a" in out


