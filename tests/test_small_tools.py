"""The contact sheet and the proposed shots, on the made-up clip"""
import subprocess
import cv2, numpy as np, pytest
import synthetic as s
from instant import cli, draft, project, render, sheet, suggest
from test_known_answer import made           # noqa: F401, the fixture

@pytest.fixture(autouse=True)
def cache(tmp_path, monkeypatch): monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))

def test_sheet_shows_things_where_it_says(made, tmp_path):
    draft.make(render.Clip.open(made["shaking"]))                                        # without it both rows would be the same key frame
    cli.main(["sheet", str(made["shaking"]), str(tmp_path / "a/s.png"), "--rows", "2"]); a = cv2.imread(str(tmp_path / "a/s.png"))[..., ::-1].astype(int)
    w, h = sheet.TILE; assert a.shape == (sheet.HEAD + 2 * (h + sheet.GAP), sheet.MARGIN + 6 * (w + sheet.GAP), 3) and sheet.columns(6) == [-180, -120, -60, 0, 60, 120]
    for row in range(2):
        for name, column in (("red", 3), ("orange", 0), ("orange", 1)):           # magenta touches the upper edge
            y, x = sheet.HEAD + row * (h + sheet.GAP), sheet.MARGIN + column * (w + sheet.GAP); tile = a[y:y + h, x:x + w]
            at = np.argwhere(abs(tile - s.MARKS[name][2]).max(-1) < 45); assert len(at) > 30, name
            lon, lat = s.MARKS[name][:2]; look = sheet.look(sheet.columns(6)[column], 0, 6); d = np.radians((lon - look.yaw + 180) % 360 - 180); up = np.tan(np.radians(look.fov) / 2)
            u, v = np.tan(d) / (up * w / h), np.tan(np.radians(lat)) / np.cos(d) / up; assert abs(at.mean(0) - ((1 - v) * h / 2, (1 + u) * w / 2)).max() < 5, name

def test_sheet_times(made):
    c = render.Clip.open(made["still"]); assert sheet.times(c, 4) == [2, 7, 12, 17] and sheet.times(c, 99) == list(range(20)) and sheet.times(c, 1, .3, .5) == [12]
    for bad in ((.5, .5), (3, None), (-1, None)):
        with pytest.raises(ValueError): sheet.times(c, 4, *bad)
    with pytest.raises(ValueError): sheet.save(np.zeros((4, 4, 3), np.uint8), "a.gif")

def test_nothing_moves(made, tmp_path):
    """Only the camera does"""
    with pytest.raises(ValueError, match="no direction"): suggest.make(render.Clip.open(made["shaking"]), tmp_path)

@pytest.mark.parametrize("half, yaw", ((0, 180), (1, 0)))
def test_finds_what_moves(made, tmp_path, half, yaw):
    c = render.Clip.open(made["still"]); small = draft.make(c); n = draft.LENS; moved = tmp_path / "moved.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-i", str(small), "-f", "lavfi", "-i", f"color=white:s=60x90:r={s.RATE}", "-filter_complex", f"[0:v][1:v]overlay=x={half * n + n / 2 - 100}+250*t:y={n / 2 - 45}:shortest=1", str(moved)], check=True)
    (_, _, keys, times), = suggest.choose(*suggest.movement(c, moved), s.FRAMES / s.RATE, 1.)
    assert abs((keys[0][1] - yaw + 180) % 360 - 180) < 15 and abs(keys[0][2]) < 15 and times > suggest.CLEAR

def test_directions(made):
    """The rows and columns movement is looked for in are latitudes and yaws"""
    c = render.Clip.open(made["still"]); both, n = draft.moment(c, 3, None); a = draft.towards(both, draft.table(c), draft.turns(c)[n], suggest.WAY)[..., ::-1]
    for name in ("red", "magenta", "orange", "green"): lon, lat, colour = s.MARKS[name]; assert abs(a[suggest.HIGH - lat, lon + 180] - colour).max() < 25, name

def test_choose():
    t = np.arange(0, 30, .2) + .2; a = np.full((len(t), suggest.HIGH - suggest.LOW + 1, 360), 1., np.float32)
    def move(start, end, yaw, much): a[(t > start) & (t <= end), 35:55, yaw + 170:yaw + 190] += much
    move(6, 12, 60, 60); move(12, 18, 80, 60); move(24, 30, -90, 30); out = suggest.choose(t, a, 30.)
    assert [(round(x), round(y)) for x, y, *_ in out] == [(6, 18), (24, 30)] and [round(k[1], -1) for k in out[0][2]] == [60, 80] and round(out[1][2][0][1], -1) == -90
    assert [round(x[0]) for x in suggest.choose(t, a, 30., most=2)] == [6]
    assert [suggest.side(y) for y in (3, 178, -90, 185, 365)] == ["ahead", "behind", "left 90", "behind", "ahead"]

def test_project_is_one_of_ours(made, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(suggest, "movement", lambda *a: (np.array([.2, .6]), None)); monkeypatch.setattr(suggest, "choose", lambda *a: [(0., .3, [(.15, 170., -20.)], 2.), (.3, .6667, [(.4, 175., 3.), (.6, 190., 3.)], 3.)])
    out = tmp_path / "plan.json"; cli.main(["suggest", str(made["still"]), "-o", str(out)]); assert "movement only" in capsys.readouterr().out
    plan = project.check(project.load(out), tmp_path); assert [x.name for x in plan.shots] == ["01 right 170", "02 behind"] and plan.shots[1].look.at(.6).yaw == 190
    cli.main(["check", str(out)])
    with pytest.raises(SystemExit): cli.main(["suggest", str(made["still"]), "-o", str(out)])
