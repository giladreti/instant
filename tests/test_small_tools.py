"""The contact sheet, on the made-up clip"""
import cv2, numpy as np, pytest
import synthetic as s
from insv import cli, render, sheet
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
