"""instant: stitch Insta360 clips with the MediaSDK's own arithmetic."""
import contextlib
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from fractions import Fraction
from pathlib import Path

import numpy as np

from . import accessory, adjust, blockdenoise, colorplus, deflicker, defringe, denoise, draft, enhance, export, finder, fog, guess, lampflicker, looks, meta, objects, parallax, photodenoise, player, project, redate, render, sdkdeflicker, sdkdefringe, sdknet, sheet, soundclean, sphere, suggest, terminal, track, view, watch, web
from .names import DEFRINGE
from .picture import write as write_picture
from .options import clip_options, parser, size, stitch_options          # which others look for here
from .start import main
from .terminal import note


def picture(a):
    """(size, view or None)"""
    look = view.chosen(a)
    w, h = a.size or ((1920, 1080) if look else (5760, 2880))
    if not look and w != 2 * h:
        raise ValueError("the width of the whole sphere must be twice the height")
    return (w, h), look


def info(a):
    c = render.Clip.open(a.clip)
    if c.photo:
        print(f"{c.path.name}: Insta360 {c.camera}, a photo, 2 x {c.size[0]}x{c.size[1]}")
    else:
        print(f"{c.path.name}: Insta360 {c.camera}, 2 x {c.size[0]}x{c.size[1]}, {c.rate} fps, {c.frames} frames, {10 if c.ten_bit else 8} bit")
    print(f"firmware {c.meta.get('fw_version', '?')}, rolling shutter {c.meta.get('rolling_shutter_time', 0):.3f} ms")
    print(f"lens offset {meta.offset(c.meta)}")
    f = guess.found(c)
    print(f"on the lenses: {f.name}, {f.how}" if f.name else f"on the lenses: {f.lacks or 'nothing found'}")


def opened(path, a):
    """The clip or photo with what was in front of its lenses"""
    return guard(render.Clip.open(path), a)


def guard(c, a):
    name = a.accessory or ("none" if a.plain else "auto")
    if name == "auto":
        if getattr(a, "sdk", None):
            os.environ["INSTANT_SDK"] = str(sdknet.folder(a.sdk))
        f = guess.found(c)
        if f.name or f.lacks:
            say(a, f"{f.name}, {f.how}; --accessory none leaves it out" if f.name else f.lacks)
    c.accessory = guess.front(c, name)
    return c


def say(a, text):
    """To whoever asked: the terminal, unless the options bring a `note` of their own"""
    getattr(a, "note", note)(text)


def settle(a, c, start=0, count=0):
    """Fill in the options that were not given. What is on by default is left out where it cannot work; what was asked for by name is
    not, and gives an error there. count: of a video's frames, 0 for pictures"""
    on = not a.plain
    if a.deflicker:
        if a.sdk_deflicker:
            raise ValueError("--deflicker and --sdk-deflicker do the same thing: choose one")
        if c.photo:
            raise ValueError("--deflicker is not for photos: in a single moment bands cannot be told from the scene")
        a.sdk_deflicker = False
    if a.defog and c.photo:
        raise ValueError("--defog is not for photos: a single picture cannot tell a fogged lens from mist")
    c.fog = defog(a, c, start, count) if count else None
    if a.fusion is None:
        a.fusion = on
    if a.defringe is None:
        w, h = a.size
        a.defringe = DEFRINGE if on and not a.sdk_defringe and w % 4 == h % 4 == 0 else 0
    c.lateral = lens_colour(a, c) if a.defringe else None
    if a.denoise is None:
        a.denoise = on
        if on and c.photo and c.camera == "X4" and photodenoise.iso(c.path.read_bytes()) >= photodenoise.NETWORK_FROM and not has_sdk(a):
            a.denoise = False
            say(a, "no denoise: from ISO 400 on it needs the MediaSDK, see --sdk")
        elif on and count and (why := blockdenoise.lacks(c)):
            a.denoise = False
            say(a, f"no denoise: {why}")
    if a.sdk_deflicker is None:
        a.sdk_deflicker = False                                   # it smears what moves: a fan's five blades became ten pale ones
        if on and count and any(deflicker.frames(c, start, count)):
            say(a, "the camera noted lamps that flicker; if you see it, try --deflicker auto, or --sdk-deflicker, which smears moving things")


def lens_colour(a, c):
    """What corrects the colour shift of this clip's lenses, or None if they have none to speak of. Kept, as measuring takes seconds"""
    if c.camera in defringe.GOOD:
        return None
    try:
        kept = draft.folder(c.path) / f"lens-colour-{hashlib.sha256(Path(defringe.__file__).read_bytes()).hexdigest()[:8]}.npy"
        with contextlib.suppress(OSError, ValueError, EOFError):
            return shifted(a, np.load(kept))
        tables = defringe.measure(c)
    except (ValueError, OSError, subprocess.CalledProcessError) as e:
        say(a, f"the colour shift of the lenses could not be measured and is not corrected: {e}")
        return None
    with contextlib.suppress(OSError):
        kept.parent.mkdir(parents=True, exist_ok=True)
        part = kept.with_name(f"{os.getpid()}.npy")
        np.save(part, tables)
        part.replace(kept)
    return shifted(a, tables)


def shifted(a, tables):
    if not tables.any():
        return None
    say(a, f"the lenses of this clip put red and blue up to {2 * abs(tables).max():.1f} pixels beside green, which defringe corrects")
    return tables


def lamp(a, c, start, count):
    """Our own deflicker for these frames, or None"""
    if not a.deflicker:
        return None
    found = lampflicker.find(c, start, count, None if a.deflicker == "auto" else int(a.deflicker))
    if not found:
        blind = [h // 2 for h in (100, 120) if h not in lampflicker.seen_by_itself(float(Fraction(c.rate)))]
        say(a, "deflicker: no flicker found, nothing is changed" + "".join(f"; at {float(Fraction(c.rate)):.4g} frames a second lamps on {m} Hz mains cannot be recognised: if you see bands, say --deflicker {m}" for m in blind))
    return found


def defog(a, c, start, count):
    """Our own fog removal for these frames, or None"""
    if not a.defog:
        return None
    found = fog.find(c, start, count, a.defog)
    if not found:
        say(a, f"defog: {fog.lacks(c) or 'both lenses are clear'}, nothing is changed")
    return found


def has_sdk(a):
    try:
        return bool(sdknet.folder(a.sdk))
    except (ValueError, OSError):
        return False


def frames(a, ending="png"):
    c = opened(a.clip, a)
    if c.frames and a.start >= c.frames:
        raise ValueError(f"the clip has {c.frames} frames")
    a.size, look = picture(a)
    a.out.mkdir(parents=True, exist_ok=True)
    settle(a, c)
    if c.photo:
        return save(c, a, look, a.out / f"0.{ending}")
    c.fog = defog(a, c, a.start, a.count)
    render.frames(c, a.size, a.out / f"%d.{ending}", a.start, a.count, ["-start_number", str(a.start)], a.flowstate, stitch=a.stitch, fusion=a.fusion, lock=a.lock, passes=passes(a, c, flat=bool(look))[0], look=look, shell=a.cooling_shell, lamp=lamp(a, c, a.start, a.count))


def photo(a):
    c = opened(a.photo, a)
    if not c.photo:
        raise ValueError("not a photo; use instant frames")
    a.size, look = picture(a)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    settle(a, c)
    save(c, a, look, a.out)


def save(c, a, look, out):
    if a.sdk_defringe:
        raise ValueError("the SDK has no defringe for photos")
    c.save(a.size, out, a.flowstate, a.stitch, passes(a, c, flat=bool(look))[0], look, a.fusion, a.denoise, a.cooling_shell, a.sdk)


def deep(a, c):
    """Whether the video has 10 bits, once the options are settled"""
    return bool((a.ten_bit or a.denoise or a.sdk_deflicker or a.sdk_defringe) and c.ten_bit)      # as the SDK does


def coder(a, c, ten, size):
    """ffmpeg's options for the encoder"""
    if getattr(a, "fast", False):
        if a.crf is not None or a.preset:
            raise ValueError("--fast chooses the encoder and its settings itself: leave out --crf and --preset; --bitrate can stay")
        return export.quick(c, size, a.bitrate, ten)
    if a.crf is None and a.preset is None:
        return export.encoder(c, a.codec, a.bitrate, ten)
    if a.codec == export.GPU:
        raise ValueError(f"--crf and --preset are not for {export.GPU}; it goes by --bitrate")
    codec = "libx265" if ten else a.codec                               # hardly anything plays 10 bit H.264
    return ["-c:v", codec, *(["-b:v", a.bitrate] if a.bitrate else ["-crf", str(18 if a.crf is None else a.crf)]), "-preset", a.preset or "fast",
            *(["-tag:v", "hvc1", "-x265-params", "log-level=error"] if codec == "libx265" else [])]


def pictures(a, c, start, count, look, ten):
    """What render.video is told about the pictures"""
    before, last = passes(a, c, ten, True, bool(look))
    steady = sdkdeflicker.step(c, start, count, lambda: sdknet.Motion(sdknet.folder(a.sdk))) if a.sdk_deflicker else None
    return dict(stabilise=a.flowstate, stitch=a.stitch, fusion=a.fusion, ten=ten, passes=before, last=last, lock=a.lock, look=look, denoise=a.denoise, shell=a.cooling_shell, deflicker=steady, lamp=lamp(a, c, start, count))


def video(a):
    c = opened(a.clip, a)
    count = c.frames - a.start if a.count is None else min(a.count, c.frames - a.start)
    if count < 1:
        raise ValueError(f"the clip has {c.frames} frames")

    bar = (lambda n, total: n and print("frame", n, file=sys.stderr, flush=True)) if a.progress else terminal.progress("stitching", "frames")
    a.size, look = picture(a)
    settle(a, c, a.start, count)
    ten = deep(a, c)
    if ten and not a.ten_bit:
        say(a, "10 bit H.265, as the clip has 10 bits and denoise or the like is on")
    if a.ten_bit and not ten:
        say(a, "the clip has 8 bits, and so will the video")
    with watch.awake(lambda text: say(a, text)), tempfile.TemporaryDirectory(prefix="instant-") as d:
        voice = sound(a, c, count, d)
        bar(0, count)
        render.video(c, a.size, a.out, a.start, count, coder(a, c, ten, a.size), sound=voice, progress=lambda n: bar(n + 1, count), **pictures(a, c, a.start, count, look, ten))


def sound(a, c, count, folder):
    """What render.video is told about the sound: the words of --sound, or what mixes it. folder: for a file that it needs until then"""
    given = {k: v for k in ("at", "from", "level", "fade", "duck") if (v := getattr(a, f"music_{k}")) is not None} | ({"repeat": True} if a.music_repeat else {})
    if given and not a.music:
        raise ValueError(f"--music-{next(iter(given))} needs --music and a song")
    apart = soundclean.levels(a)
    if not a.music and a.sound_level == 100 and not apart:
        return a.sound
    if a.sound == "copy":
        raise ValueError("copied sound cannot be mixed, cleaned or made quieter: leave out --sound copy")
    heard = lambda: soundclean.heard(c, a, [(a.start, count)], folder, lambda text: say(a, text)) if apart and a.sound != "none" else None
    if not a.music:
        return a.sound if a.sound == "none" else project.over(a, a.start, (), heard())
    faults = project._Faults()
    pieces = project.pieces_of_music(faults, [{"file": str(a.music), **given}], ".", float(count / Fraction(c.rate)))
    if faults:
        raise ValueError("\n".join(faults).replace("music[0].file: ", "--music: ").replace("music[0].", "--music-"))
    return project.over(a, a.start, pieces, heard())


def edit(a):
    if a.out.exists():
        raise ValueError(f"{a.out} is there already")
    project.save(project.new(a.clip, a.out.parent), a.out)


def contact(a):
    sheet.save(sheet.make(render.Clip.open(a.clip), a.rows, a.columns, a.up, a.start, a.end, terminal.progress("looking")), a.out)


def suggestions(a):
    if a.out.exists():
        raise ValueError(f"{a.out} is there already")
    c = render.Clip.open(a.clip)
    bar = terminal.progress("looking")
    data, times = suggest.make(c, a.out.parent, a.length, a.shots, lambda t: bar(round(t), round(float(c.frames / Fraction(c.rate)))))
    project.save(data, a.out)
    terminal.close()
    print(f"{a.out}: movement only, look at it before you render")
    for s, k in zip(data["shots"], times):
        print(f"{s['name']}: {s['start']:g} to {s['end']:g} s, {k:.1f} times the usual movement")


def plan(a, **how):
    return project.check(project.load(a.plan), a.plan.parent, **how)


def check(a):
    film = plan(a)
    for s in film.shots:
        print(f"{s.name}: " + (f"a picture, {s.size[0]}x{s.size[1]}" if film.clip.photo else f"{s.seconds:.2f} s, {s.size[0]}x{s.size[1]}" + (f", {len(s.pieces)} pieces" if len(s.pieces) > 1 else "")))
    for p in film.music:
        first, last = (t / export.RATE for t in p.span(round(film.frames * export.RATE / Fraction(film.clip.rate))))
        print(f"music {p.path.name}: {first:.2f} to {last:.2f} s of the film, level {p.level}" + (f", {p.duck} % quieter while people talk" if p.duck else ""))


def draw(a):
    for f in project.render(plan(a, size=a.size, preview=a.preview, only=a.shot, fast=a.fast), a.out, a.join, terminal.progress("stitching", "frames"), note):
        print(f)


def looking(a, at):
    """(the networks, the clip to look at). Its directions are those of a stitch with the same options"""
    nets, c = finder.Networks(), opened(a.clip, a)
    if c.frames and not 0 <= at * Fraction(c.rate) < c.frames:
        raise ValueError(f"the clip has {float(c.frames / Fraction(c.rate)):.2f} seconds")
    return nets, sphere.Clip(c, a.flowstate, a.lock and not c.photo)


def looked(a):
    return {"flowstate": a.flowstate, "lock": a.lock, "accessory": a.accessory, "plain": a.plain}


def find(a):
    whole = a.first is not None or a.to is not None
    nets, c = looking(a, a.first or 0 if whole else a.at)
    if whole and c.clip.photo:
        raise ValueError("a photo has one moment only")
    if whole:
        found = track.throughout(nets, c, a.first or 0, a.to, a.shapes, progress=terminal.progress("looking"))
    else:
        found = track.suggest(nets, c, a.at, a.shapes)
    if a.out:
        objects.save(a.out, found, a.clip.name, looked(a))
    if a.picture:
        times = [a.at]
        if whole:                                          # the moments with most of them in sight, one from each quarter
            end = max((t for o in found for t, _ in o.sights), default=a.first or 0)
            times = [max(q, key=lambda t: len(objects.at(found, t))) for q in np.array_split(np.linspace(a.first or 0, end, 40), 4)]
        rows = []
        for t in times:
            f = c.frame(int(t * float(c.rate)))
            rows.append(objects.drawn(f.panorama(a.width), [(o.name, x) for o in found if (x := o.at(t) if whole else o.sights[0][1])]))
        write_picture(a.picture, np.vstack(rows)[..., ::-1])
    if a.json:
        return print(json.dumps([o.told() for o in found]))
    print(f"{'':16} sure   yaw pitch   size in degrees" + "   in sight, seconds" * whole if found else "nothing found; instant track can follow other things, too, by --yaw and --pitch")
    for o in found:
        t = o.sights[0][1].told()
        print(f"{o.name:16} {o.score:4.2f} {t['yaw']:5.0f} {t['pitch']:5.0f}   {t['width']:3.0f} x {t['height']:3.0f}" + ("         " + ", ".join(f"{p:.1f}-{q:.1f}" for p, q in o.seen)) * whole)


def follow(a):
    nets, c = looking(a, a.at)
    if c.clip.photo:
        raise ValueError("a photo has nothing to follow")
    box = None
    if a.box:
        x, y = a.box[0] / 2, a.box[1] / 2
        box = np.stack(sphere.angles(sphere.direction(np.array([-x, x, x, -x]), np.array([y, y, -y, -y])) @ sphere.axes(sphere.direction(a.yaw, a.pitch)).T), -1)
    thing = track.outline(nets, c.frame(round(a.at * float(c.rate))), box=box) if a.box else None
    way = track.track(nets, c, a.at, a.yaw, a.pitch, a.first or 0, a.to, terminal.progress("following"), thing=thing)
    [o] = objects.name([way.object(by="marked")])
    keys = o.keys(way.frames[0] / way.rate, way.frames[-1] / way.rate, calm=a.calm, within=a.within, fill=a.fill and a.fill / 100, aspect=a.size[0] / a.size[1])
    Path(a.out).write_text("[" + ",\n ".join(map(json.dumps, keys)) + "]\n")
    if a.track:
        objects.save(a.track, [o], a.clip.name, looked(a))
    note(f"{o.name}: seen in {sum(s is not None for s in way.sights)} of {len(way.sights)} frames looked at, {len(keys)} keyframes in {a.out}")
    for p, q in way.lost:
        note(f"lost from {p:.1f} to {q:.1f} s")


def around(a):
    page = player.make(a.video, a.out)
    print(page)
    if a.play:
        player.play(page, a.video)


def date(a):
    if a.write and not (a.set or a.undo):
        raise ValueError("--write goes with --set or --undo")
    if not (a.set or a.undo):
        for path in a.files:
            print(f"{path.name}: recorded {redate.places(path)[0].when}")
        return
    changes = [redate.plan_undo(p) if a.undo else redate.plan(p, a.set) for p in dict.fromkeys(p.resolve() for p in a.files)]      # all, before anything is written
    for c in changes:
        print(f"{c.path.name}: {c.old} -> {c.new}, {sum(len(old) for _, old, _ in c.places)} bytes in {len(c.places)} places" if c.places else f"{c.path.name}: {c.old} already")
        small = draft.beside(c.path)
        if small and small.resolve() not in [o.path for o in changes]:
            note(f"its small copy {small.name} is a file of its own and keeps its date, unless you name it too")
    if not a.write:
        return print("Nothing was written. To do it, add --write.")
    for c in changes:
        redate.write(c, note=not a.undo)
        if c.places:
            print(f"{c.path.name}: written; all other bytes are as before" + ("" if a.undo else ". --undo --write takes it back"))


def serve(a):
    if a.sdk:
        os.environ["INSTANT_SDK"] = str(sdknet.folder(a.sdk))          # the exports are programs of their own and get it from there
    if a.parallax_model:
        os.environ["INSTANT_PARALLAX"] = str(parallax.model(a.parallax_model))
    if a.choose:
        from . import choose
        a.path = choose.folder() if a.path == Path(".") else a.path
        a.out = choose.exports() if a.out == Path("exports") else a.out
    web.serve(a.path, a.out, a.port, a.open or a.choose)


def doctor(a):
    from .doctor import doctor
    sys.exit(doctor(a.quick, a.save))


def passes(a, clip, ten=False, video=False, flat=False):
    """What the pictures go through after the stitch, in the SDK's order, and what the first YUV form of a video does. A video has a
    denoiser of its own, see render.video, and so has a photo"""
    out, last, rate = [], [], float(Fraction(clip.rate))
    if a.stitch.startswith("sdk"):
        os.environ["INSTANT_SDK"] = str(sdknet.folder(a.sdk))           # where the stitch looks for it
    if a.stitch == "parallax":
        os.environ["INSTANT_PARALLAX"] = str(parallax.model(a.parallax_model))
    if a.sdk_colorplus or a.sdk_defringe or a.sdk_deflicker and video:
        sdk = sdknet.folder(a.sdk)
        if a.sdk_colorplus:
            out += colorplus.passes(lambda: sdknet.Colorplus(sdk), rate)
        if a.sdk_defringe:
            network = lambda size: sdknet.Defringe(sdk, size, clip.camera == "X4 Air")
            if not ten:                                              # the SDK's filter has 8 bits only
                out += sdkdefringe.passes(network, rate)
            if sdkdefringe.again(clip):
                last = sdkdefringe.last(network, rate)
    if a.denoise and not video and not clip.photo:
        out += denoise.passes(a.size)
    return out + defringe.passes(a.defringe) + colours(a, flat), last            # defringe first: brightened things look like blown out light


def colours(a, flat=False):
    """The last of the passes: all that --enhance, --look and the sliders do. flat: on a flat view, not on the sphere"""
    return (enhance.passes(a.enhance, a.enhance_strength) if a.enhance else []) + (looks.passes(a.look, a.look_strength, flat) if a.look else []) \
        + adjust.passes({k: getattr(a, k) for k in adjust.SLIDERS})


if __name__ == "__main__":
    main()
