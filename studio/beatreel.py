#!/usr/bin/env python3
"""beatreel.py - beat-synced montage engine for Reels / Stories / TikTok / Shorts.

Subcommands
  footage  CLIP... --out DIR            analyse clips/photos: scores, best moments, contact sheets
  music    TRACK --target SEC --out F   beats, downbeats, drop, ready-made windows
  plan     --footage F --music F ...    automatic beat-synced edit plan (JSON) to review and edit
  render   PLAN [--scale 0.5]           render the plan to a finished MP4 (video, text, logo, mastered audio)
  check    VIDEO [--plan PLAN]          specs, loudness, contact sheet, safe-zone preview, cut-vs-beat check
  cover    VIDEO --t SEC [--title T]    cover image (1080x1920 JPG)
Needs: ffmpeg/ffprobe, numpy, opencv-python, Pillow; librosa for `music`.
"""
import argparse, json, math, os, re, subprocess, sys, tempfile, shutil

import numpy as np

IMG_EXT = ('.jpg', '.jpeg', '.png', '.webp', '.heic', '.tif', '.tiff', '.bmp')
SR = 48000
# Instagram/TikTok UI zones on a 1080x1920 frame (kept free of text/logos)
SAFE = {'top': 250, 'bottom': 480, 'left': 70, 'right': 150}

LOOKS = {
    'none': '',
    'clean': "eq=contrast=1.04:saturation=1.05,curves=master='0/0 0.25/0.235 0.75/0.77 1/1'",
    'warm': "colorbalance=rs=0.03:bs=-0.03:rm=0.02:bm=-0.025:rh=0.02:bh=-0.02,eq=contrast=1.05:saturation=1.03,"
            "curves=master='0/0.025 0.25/0.24 0.75/0.77 1/0.975'",
    'punchy': "eq=contrast=1.12:saturation=1.12,vibrance=0.12,curves=master='0/0 0.25/0.21 0.75/0.8 1/1'",
    'moody': "eq=contrast=1.1:saturation=0.88:gamma=0.97,colorbalance=rs=-0.03:bs=0.05:rh=0.04:bh=-0.03,"
             "curves=master='0/0.03 0.3/0.26 0.75/0.78 1/0.96'",
    'bw': "hue=s=0,eq=contrast=1.18,curves=master='0/0.02 0.25/0.2 0.75/0.8 1/0.98'",
}
HDR_TONEMAP = ("zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,tonemap=tonemap=hable:desat=0,"
               "zscale=t=bt709:m=bt709:r=tv,format=yuv420p")


# ---------------------------------------------------------------- helpers
def sh(cmd, cwd=None, text=True):
    r = subprocess.run(cmd, capture_output=True, text=text, cwd=cwd)
    if r.returncode:
        err = r.stderr if text else r.stderr.decode('utf8', 'replace')
        sys.exit(f"FAILED: {' '.join(map(str, cmd[:8]))} ...\n{err[-2000:]}")
    return r


def even(x):
    return max(2, int(round(x / 2.0)) * 2)


def jload(p):
    with open(p, encoding='utf8') as f:
        return json.load(f)


def jsave(obj, p):
    tmp = p + '.tmp'
    with open(tmp, 'w', encoding='utf8') as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, p)


def is_image(path):
    return path.lower().endswith(IMG_EXT)


def probe(path):
    if is_image(path):
        from PIL import Image, ImageOps
        im = ImageOps.exif_transpose(Image.open(path))
        return {'path': path, 'image': True, 'w': im.width, 'h': im.height, 'fps': 30.0,
                'duration': 3600.0, 'has_audio': False, 'hdr': False}
    j = json.loads(sh(['ffprobe', '-v', 'error', '-print_format', 'json', '-show_streams',
                       '-show_format', path]).stdout)
    v = next((s for s in j['streams'] if s['codec_type'] == 'video'), None)
    has_a = any(s['codec_type'] == 'audio' for s in j['streams'])
    dur = float(j.get('format', {}).get('duration', 0) or 0)
    if v is None:
        return {'path': path, 'image': False, 'video': False, 'duration': dur, 'has_audio': has_a}
    w, h = int(v['width']), int(v['height'])
    rot = 0
    for sd in v.get('side_data_list', []) or []:
        if 'rotation' in sd:
            rot = int(float(sd['rotation']))
    if 'rotate' in (v.get('tags') or {}):
        rot = int(v['tags']['rotate'])
    if abs(rot) % 180 == 90:
        w, h = h, w
    fps = 30.0
    for key in ('avg_frame_rate', 'r_frame_rate'):
        try:
            n, d = v.get(key, '0/0').split('/')
            if float(d) and 1 < float(n) / float(d) <= 240:
                fps = float(n) / float(d)
                break
        except Exception:
            pass
    hdr = v.get('color_transfer') in ('arib-std-b67', 'smpte2084')
    return {'path': path, 'image': False, 'video': True, 'w': w, 'h': h, 'fps': round(fps, 3),
            'duration': dur, 'has_audio': has_a, 'hdr': hdr}


def font_file(family):
    try:
        out = subprocess.run(['fc-match', '-f', '%{file}', family], capture_output=True, text=True).stdout
        return out or None
    except Exception:
        return None


def hex_rgb(h):
    h = h.lstrip('#')
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def ass_color(h, alpha=0):
    r, g, b = hex_rgb(h)
    return f"&H{alpha:02X}{b:02X}{g:02X}{r:02X}"


def ease_out(x):
    x = min(max(x, 0.0), 1.0)
    return 1 - (1 - x) ** 3


def grade_chain(look, info):
    parts = []
    if info.get('hdr'):
        parts.append(HDR_TONEMAP)
    look = look or {}
    if isinstance(look, str):
        look = {'preset': look}
    pre = LOOKS.get(look.get('preset', 'clean'), '')
    if look.get('correct'):
        parts.append(look['correct'])
    if look.get('lut'):
        lut = os.path.abspath(look['lut']).replace('\\', '/').replace(':', '\\:')
        f = 'haldclut' if look['lut'].lower().endswith('.png') else 'lut3d'
        strength = float(look.get('lut_strength', 1.0))
        if f == 'lut3d':
            if strength >= 0.99:
                parts.append(f"lut3d=file='{lut}'")
            else:
                parts.append(f"split[a][b];[b]lut3d=file='{lut}'[l];[a][l]blend=all_mode=normal:all_opacity={strength:.2f}")
    elif pre:
        parts.append(pre)
    return ','.join(p for p in parts if p)


# ---------------------------------------------------------------- footage analysis
def read_frames(path, vf, w, h, start=None, length=None, pix='gray'):
    ch = 1 if pix == 'gray' else 3
    cmd = ['ffmpeg', '-v', 'error']
    if start is not None:
        cmd += ['-ss', f'{max(0, start):.3f}']
    cmd += ['-i', path]
    if length is not None:
        cmd += ['-t', f'{length:.3f}']
    cmd += ['-vf', f'{vf},scale={w}:{h},format={pix}', '-f', 'rawvideo', '-']
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    n = w * h * ch
    while True:
        b = p.stdout.read(n)
        if len(b) < n:
            break
        a = np.frombuffer(b, np.uint8)
        yield a.reshape(h, w) if ch == 1 else a.reshape(h, w, 3)
    p.stdout.close()
    p.wait()


_CASCADES = None


def cascades():
    """Haar face models. OpenCV 5 wheels ship none, so fetch them once from the OpenCV 4 wheel on PyPI."""
    import cv2, glob, zipfile
    global _CASCADES
    if _CASCADES is not None:
        return _CASCADES
    names = ['haarcascade_frontalface_default.xml', 'haarcascade_profileface.xml']
    dirs = [getattr(cv2.data, 'haarcascades', ''), os.path.expanduser('~/.cache/beatreel')]
    found = {}
    for n in names:
        for d in dirs:
            if d and os.path.exists(os.path.join(d, n)):
                found[n] = os.path.join(d, n)
                break
    if len(found) < len(names):
        cache = dirs[1]
        os.makedirs(cache, exist_ok=True)
        tmp = tempfile.mkdtemp()
        subprocess.run([sys.executable, '-m', 'pip', 'download', '--no-deps', '-q', 'opencv-python-headless==4.10.0.84',
                        '-d', tmp], capture_output=True)
        for whl in glob.glob(os.path.join(tmp, '*.whl')):
            with zipfile.ZipFile(whl) as z:
                for n in names:
                    with z.open('cv2/data/' + n) as src, open(os.path.join(cache, n), 'wb') as dst:
                        dst.write(src.read())
                    found[n] = os.path.join(cache, n)
        shutil.rmtree(tmp, ignore_errors=True)
    _CASCADES = [cv2.CascadeClassifier(found[n]) for n in names if n in found]
    if not _CASCADES:
        print('warning: no face model available, framing falls back to the centre', file=sys.stderr)
    return _CASCADES


def faces_in(gray):
    cs = cascades()
    if not cs:
        return []
    h, w = gray.shape[:2]
    m = max(18, int(h * 0.05))
    r = cs[0].detectMultiScale(gray, 1.1, 5, minSize=(m, m))
    if len(r) or len(cs) < 2:
        return list(r)
    out = list(cs[1].detectMultiScale(gray, 1.1, 5, minSize=(m, m)))  # profile, facing one way
    flipped = cs[1].detectMultiScale(gray[:, ::-1].copy(), 1.1, 5, minSize=(m, m))
    out += [(w - x - fw, y, fw, fh) for (x, y, fw, fh) in flipped]
    return out


def cmd_footage(a):
    import cv2
    from PIL import Image, ImageDraw, ImageFont, ImageOps
    os.makedirs(a.out, exist_ok=True)
    font = ImageFont.truetype(font_file('DejaVu Sans:bold') or 'DejaVuSans-Bold.ttf', 15)
    report = {'clips': []}
    for ci, path in enumerate(a.clips):
        path = os.path.abspath(path)
        info = probe(path)
        name = os.path.basename(path)
        if info.get('image'):
            im = ImageOps.exif_transpose(Image.open(path)).convert('L')
            g = np.array(im.resize((480, max(2, int(480 * im.height / im.width)))))
            sharp = float(cv2.Laplacian(g, cv2.CV_64F).var())
            fc = len(faces_in(g))
            info.update({'name': name, 'kind': 'photo', 'sharpness': round(sharp, 1), 'faces': fc,
                         'moments': [{'t': 0.0, 'score': round(min(1, sharp / 400) * 0.55 + (0.2 if fc else 0), 3),
                                      'motion': 0.0, 'faces': fc}]})
            report['clips'].append(info)
            continue
        if not info.get('video'):
            continue
        dur = info['duration']
        step = 0.5 if dur <= 120 else (1.0 if dur <= 600 else 2.0)
        w0 = 480
        h0 = even(w0 * info['h'] / info['w'])
        hdr = HDR_TONEMAP + ',' if info.get('hdr') else ''
        samples, prev = [], None
        n_th = min(24, max(6, int(dur / 1.0)))
        want = {int(round(dur * (i + 0.5) / n_th / step)): i for i in range(n_th)}
        thumbs = {}
        for k, rgb in enumerate(read_frames(path, f'{hdr}fps={1 / step}', w0, h0, pix='rgb24')):
            t = k * step
            g = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
            if k in want:
                thumbs[want[k]] = (t, rgb.copy())
            sharp = float(cv2.Laplacian(g, cv2.CV_64F).var())
            small = cv2.resize(g, (160, max(2, int(160 * h0 / w0)))).astype(np.int16)
            motion = 0.0 if prev is None else float(np.mean(np.abs(small - prev)))
            prev = small
            fcs = faces_in(g) if k % 2 == 0 else []
            big = max([fw * fh for (_, _, fw, fh) in fcs], default=0) / float(w0 * h0)
            samples.append({'t': round(t, 2), 'sharp': sharp, 'bright': float(g.mean()), 'motion': motion,
                            'faces': int(len(fcs)), 'face_area': round(big, 4)})
        if not samples:
            continue
        sh_ = np.array([s['sharp'] for s in samples])
        mo = np.array([s['motion'] for s in samples])
        sn = np.clip(sh_ / (np.percentile(sh_, 90) + 1e-6), 0, 1)
        mn = np.clip(mo / (np.percentile(mo, 90) + 1e-6), 0, 1)
        for s, a_, b_ in zip(samples, sn, mn):
            br = s['bright']
            expo = 1.0 if 45 < br < 210 else 0.4
            s['score'] = round(0.45 * a_ + 0.2 * b_ + 0.2 * min(1, s['face_area'] * 25) + 0.15 * expo, 3)
            s['motion_n'] = round(float(b_), 3)
        # best moments: local maxima at least 2 s apart
        order = sorted(range(len(samples)), key=lambda i: -samples[i]['score'])
        moments = []
        for i in order:
            s = samples[i]
            if s['t'] < 0.3 or s['t'] > dur - 0.6:
                continue
            if all(abs(s['t'] - m['t']) >= 2.0 for m in moments):
                moments.append({'t': s['t'], 'score': s['score'], 'motion': s['motion_n'], 'faces': s['faces']})
            if len(moments) >= max(4, int(dur / 4)):
                break
        info.update({'name': name, 'kind': 'video', 'moments': moments,
                     'motion_avg': round(float(mn.mean()), 3), 'samples': len(samples)})
        report['clips'].append(info)
        # contact sheet from the thumbnails kept during the pass
        n = len(thumbs)
        tw, th = (220, int(220 * info['h'] / info['w'])) if info['w'] >= info['h'] else (150, int(150 * info['h'] / info['w']))
        th = even(th)
        cols = 6
        rows = max(1, math.ceil(n / cols))
        sheet = Image.new('RGB', (cols * (tw + 6) + 6, rows * (th + 26) + 32), (18, 18, 18))
        d = ImageDraw.Draw(sheet)
        d.text((8, 6), f'[{ci}] {name}  {info["w"]}x{info["h"]} {info["fps"]}fps {dur:.1f}s'
                       f'{"  HDR" if info.get("hdr") else ""}', fill=(255, 210, 0), font=font)
        for i, key in enumerate(sorted(thumbs)):
            t, fr = thumbs[key]
            x, y = 6 + (i % cols) * (tw + 6), 32 + (i // cols) * (th + 26)
            sheet.paste(Image.fromarray(fr).resize((tw, th)), (x, y))
            d.text((x + 3, y + th + 3), f'{t:.1f}s', fill=(230, 230, 230), font=font)
        sp = os.path.join(a.out, f'sheet_{ci:02d}.jpg')
        sheet.save(sp, quality=85)
        info['sheet'] = sp
    for c in report['clips']:
        c.pop('path_abs', None)
    jsave(report, os.path.join(a.out, 'footage.json'))
    print(f"{len(report['clips'])} clips analysed -> {a.out}/footage.json")
    for c in report['clips']:
        top = ', '.join(f"{m['t']}s({m['score']})" for m in c['moments'][:5])
        print(f"  {c['name']}: {c.get('w')}x{c.get('h')} {c.get('fps')}fps {c['duration']:.1f}s "
              f"{'HDR ' if c.get('hdr') else ''}best: {top}  sheet: {c.get('sheet', '-')}")


# ---------------------------------------------------------------- music analysis
def cmd_music(a):
    import librosa
    tmp = tempfile.mkdtemp()
    wav = os.path.join(tmp, 'm.wav')
    sh(['ffmpeg', '-v', 'error', '-y', '-i', a.track, '-ac', '1', '-ar', '22050', wav])
    y, sr = librosa.load(wav, sr=22050)
    kw = {'start_bpm': a.bpm} if a.bpm else {}
    tempo, beats = librosa.beat.beat_track(y=y, sr=sr, units='time', tightness=100, **kw)
    tempo = float(np.atleast_1d(tempo)[0])
    beats = np.asarray(beats, float)
    if len(beats) < 16:
        sys.exit('too few beats detected; pass --bpm')
    hop = 512
    rms = librosa.feature.rms(y=y, hop_length=hop)[0]
    rt = librosa.frames_to_time(np.arange(len(rms)), sr=sr, hop_length=hop)
    e = np.array([rms[(rt >= beats[i]) & (rt < beats[i + 1])].mean() if i + 1 < len(beats) else rms[rt >= beats[i]].mean()
                  for i in range(len(beats))])
    e = np.nan_to_num(e)
    en = np.clip((e - np.percentile(e, 5)) / (np.percentile(e, 95) - np.percentile(e, 5) + 1e-9), 0, 1)
    # drop = where the low end (kick + bass) arrives: novelty of sub-150 Hz energy, helped by overall loudness
    Sd = np.abs(librosa.stft(y, n_fft=2048, hop_length=512))
    fq = librosa.fft_frequencies(sr=sr, n_fft=2048)
    lowe = Sd[fq < 150].sum(0)
    lt = librosa.frames_to_time(np.arange(len(lowe)), sr=sr, hop_length=512)
    el = np.array([lowe[(lt >= beats[i]) & (lt < (beats[i + 1] if i + 1 < len(beats) else beats[i] + 0.5))].mean()
                   for i in range(len(beats))])
    el = np.nan_to_num(el)

    def novelty(x):
        v = np.zeros(len(x))
        for i in range(8, len(x) - 8):
            v[i] = x[i:i + 8].mean() - x[i - 8:i].mean()
        return v / (np.abs(v).max() + 1e-9)
    nov = 0.7 * novelty(el) + 0.3 * novelty(e)
    lo, hi = 8, max(9, len(beats) - 16)
    drop = int(lo + np.argmax(nov[lo:hi]))
    phase = drop % 4
    period = float(np.median(np.diff(beats)))
    dur = float(len(y) / sr)
    bar = 4 * period
    nbars = max(2, int(round(a.target / bar)))

    # onset envelope weighted to the kick drum, for grid refinement
    hop2 = 256
    S = np.abs(librosa.stft(y, n_fft=2048, hop_length=hop2))
    freqs = librosa.fft_frequencies(sr=sr, n_fft=2048)
    low = np.log1p(S[freqs < 160]).sum(0)
    full = np.log1p(S).sum(0)
    def flux(x):
        d = np.maximum(0, np.diff(x, prepend=x[0]))
        return d / (d.max() + 1e-9)
    env = flux(low) + 0.5 * flux(full)
    env_t = np.arange(len(env)) * hop2 / sr

    kk = np.arange(len(beats))
    period_fit = float(np.polyfit(kk, beats, 1)[0])  # global tempo; steadier than librosa's tempo prior

    def refine(t0, nbeats):
        # best straight grid (period, phase) near the tracked beats, searched within +-4 % of the global tempo
        best = (-1, period_fit, t0)
        ks = np.arange(nbeats + 1)
        for p in np.linspace(period_fit * 0.96, period_fit * 1.04, 81):
            offs = np.arange(-p / 2, p / 2, 0.004)
            G = t0 + offs[:, None] + ks[None, :] * p
            sc = np.interp(G, env_t, env).sum(1)
            i = int(np.argmax(sc))
            if sc[i] > best[0]:
                best = (float(sc[i]), float(p), float(t0 + offs[i]))
        _, p, s0 = best
        g = s0 + ks * p
        alt = float(np.interp(g + p / 2, env_t, env).sum())
        refine.phase_conf = best[0] / (alt + 1e-9)  # ~1.0 = on-beat and off-beat look alike (off-beat bass)
        # how strongly the grid sits on onsets: onset strength on the grid vs. on average in the same stretch
        m = (env_t >= g[0]) & (env_t <= g[-1])
        hit = float(np.interp(g, env_t, env).mean() / (env[m].mean() + 1e-9))
        return g, p, hit

    # phase anchor: the drop's impact (kick + bass + crash together) lands on a downbeat. Open hi-hats on the
    # off-beat can otherwise pull the grid half a beat late, which is common in house music.
    def nflux(x):
        d = np.maximum(0, np.diff(x, prepend=x[0]))
        return d / (np.percentile(d, 99.5) + 1e-9)
    imp = (nflux(np.log1p(S[freqs < 120]).sum(0)) + nflux(np.log1p(S[(freqs > 150) & (freqs < 1500)]).sum(0))
           + nflux(np.log1p(S[freqs > 4000]).sum(0)))
    td = float(beats[drop])
    m_ = (env_t > td - 0.75 * period_fit) & (env_t < td + 0.75 * period_fit)
    t_anchor = float(env_t[m_][np.argmax(imp[m_])])
    m2 = (env_t > t_anchor - 2) & (env_t < t_anchor + 2)
    anchor_ok = float(imp[m_].max() / (np.median(imp[m2]) + 1e-9)) > 4.0

    def window(start_beat, label):
        start_beat = max(0, start_beat)
        nb = nbars * 4
        idx = list(range(start_beat, min(len(beats), start_beat + nb + 1)))
        bt = beats[idx]
        g, p, hit = refine(float(bt[0]), len(bt) - 1)
        steady = hit > 1.5
        conf = float(getattr(refine, 'phase_conf', 2.0))
        anchored = False
        if steady and anchor_ok:
            frac = ((t_anchor - g[0]) / p) % 1.0
            near = abs(t_anchor - g[0]) < 64 * p
            if near or 0.3 < frac < 0.7 or frac < 0.15 or frac > 0.85:  # far away: only clear cases
                g = g + (frac * p if frac < 0.5 else (frac - 1) * p)
                anchored = True
                # start the window on a downbeat (counted from the drop's impact)
                k0 = next(k for k in range(4) if int(round((g[k] - t_anchor) / p)) % 4 == 0)
                g = g[k0] + np.arange(len(g)) * p
        use = (g if steady else bt) + a.shift * period_fit
        t0 = float(use[0])
        end = float(use[-1]) if len(use) > nb else min(dur, t0 + nbars * bar)
        rel = [round(float(t - t0), 4) for t in use[:-1]]
        return {'label': label, 'start': round(t0, 3), 'duration': round(end - t0, 3), 'bars': nbars,
                'steady_grid': steady, 'grid_bpm': round(60 / p, 2), 'onset_hit': round(hit, 2),
                'phase_confidence': round(9.0 if anchored else conf, 2), 'beats': rel,
                'downbeat': ([int(round((t0 + r - t_anchor) / p)) % 4 == 0 for r in rel] if anchored
                             else [((start_beat + i) % 4 == phase) for i in range(len(rel))]),
                'energy': [round(float(en[min(start_beat + i, len(en) - 1)]), 3) for i in range(len(rel))]}

    cands = []
    first_down = drop - 4 if drop >= 4 else drop
    cands.append(window(first_down, 'pre-drop: 1 bar of build-up, the drop hits ~1 bar in'))
    cands.append(window(drop, 'on-drop: full energy from the first frame'))
    # most energetic window starting on a downbeat
    best, bi = -1, phase
    for s in range(phase, max(phase + 1, len(beats) - nbars * 4), 4):
        m = en[s:s + nbars * 4].mean()
        if m > best:
            best, bi = m, s
    if all(abs(bi - x) > 3 for x in (first_down, drop)):
        cands.append(window(bi, 'peak: the most energetic stretch of the track'))
    # calm / intro window (for emotional edits)
    cands.append(window(phase, 'intro: from the first downbeat of the track (calmer)'))
    if a.start is not None:  # a window from a chosen point (e.g. a chorus or a second drop), snapped to a downbeat
        si = int(np.argmin(np.abs(beats - a.start)))
        si = min((i for i in range(max(0, si - 3), si + 4) if i % 4 == phase), key=lambda i: abs(beats[i] - a.start))
        cands.append(window(si, f'custom: from {a.start:.2f}s'))
    out = {'track': os.path.abspath(a.track), 'duration': round(dur, 2), 'tempo': round(tempo, 2), 'beat_period': round(period, 4),
           'drop_time': cands[1]['start'], 'downbeat_phase': phase,
           'beats': [round(float(b), 3) for b in beats], 'windows': cands}
    jsave(out, a.out)
    shutil.rmtree(tmp, ignore_errors=True)
    print(f"tempo ~{60 / period_fit:.1f} BPM, drop at {out['drop_time']:.2f}s, track {dur:.1f}s -> {a.out}")
    for i, c in enumerate(cands):
        warn = '  [beat phase uncertain: check the preview, try --shift 0.5]' if c['phase_confidence'] < 1.15 else ''
        print(f"  window {i}: start {c['start']}s, {c['duration']}s ({c['bars']} bars) "
              f"{'grid %s BPM' % c['grid_bpm'] if c['steady_grid'] else 'raw beats'} - {c['label']}{warn}")


# ---------------------------------------------------------------- auto plan
def cmd_plan(a):
    fj = jload(a.footage)
    mj = jload(a.music)
    win = mj['windows'][a.window]
    beats, energy, down = win['beats'], win['energy'], win['downbeat']
    total = win['duration']
    nb = len(beats)
    card_beats = 8 if a.card else 0
    pace = {'calm': 2.0, 'normal': 1.0, 'hype': 0.5}[a.pace]
    W, H = map(int, a.size.lower().split('x'))
    # cut points (beat indices): rhythm patterns by energy, a forced cut on the drop and on every 8-bar phrase
    drop_rel = mj['drop_time'] - win['start']
    drop_i = min(range(nb), key=lambda k: abs(beats[k] - drop_rel)) if nb else 0
    if abs(beats[drop_i] - drop_rel) > 0.1:
        drop_i = None
    forced = {k for k in range(1, nb) if down[k] and k % 32 == 0}
    if drop_i:
        forced.add(drop_i)
    patterns = {'high': [2, 2, 4, 2, 1, 1, 4, 2], 'mid': [4, 4, 2, 2, 8], 'low': [8, 4, 8]}
    pi = {'high': 0, 'mid': 0, 'low': 0}
    end_video = nb - card_beats
    cuts, i = [0], 0
    while True:
        e = float(np.mean(energy[i:i + 4])) if i < nb else 0
        lvl = 'high' if e > 0.66 else ('mid' if e > 0.33 else 'low')
        if i == 0:  # the hook: short, so the first change comes fast
            step = 4 if (drop_i and drop_i <= 4) or e > 0.33 else 8
        else:
            step = patterns[lvl][pi[lvl] % len(patterns[lvl])]
            pi[lvl] += 1
        step = max(1, int(round(step * pace)))
        nxt = i + step
        if step >= 4:  # long shots land on a downbeat
            while nxt < nb and not down[nxt]:
                nxt += 1
        f_next = min([k for k in forced if i < k < nxt], default=None)
        if f_next:
            nxt = f_next
        if nxt >= end_video:
            break
        cuts.append(nxt)
        i = nxt
    clips = [c for c in fj['clips'] if c.get('moments')]
    if not clips:
        sys.exit('no usable clips in footage.json')
    pool = []
    for ci, c in enumerate(clips):
        for m in c['moments']:
            pool.append((m['score'], ci, m))
    pool.sort(key=lambda x: -x[0])
    used, segs, prev_clip = [], [], None

    def bt(k):
        return beats[k] if k < nb else total

    for si, b0 in enumerate(cuts):
        b1 = cuts[si + 1] if si + 1 < len(cuts) else end_video
        dur = bt(b1) - bt(b0)
        e = float(np.mean(energy[b0:b1])) if b1 > b0 else 0.5
        want_motion = e > 0.5
        best = None
        for sc, ci, m in pool:
            c = clips[ci]
            if ci == prev_clip and len(clips) > 1:
                continue
            speed = 1.0
            if c['kind'] == 'video' and e < 0.35 and c.get('fps', 30) >= 48 and a.pace != 'hype':
                speed = 0.5
            need = dur * speed
            if c['kind'] == 'video' and c['duration'] < need + 0.2:
                continue
            src = 0.0 if c['kind'] == 'photo' else min(max(0.0, m['t'] - need / 2), c['duration'] - need - 0.1)
            if any(u[0] == ci and src < u[2] and src + need > u[1] for u in used):
                continue
            fit = sc + (0.25 * m['motion'] if want_motion else 0.15 * (1 - m['motion']))
            if best is None or fit > best[0]:
                best = (fit, ci, src, need, speed)
        if best is None:  # allow reuse when material is short
            sc, ci, m = pool[si % len(pool)]
            c = clips[ci]
            best = (sc, ci, 0.0 if c['kind'] == 'photo' else max(0.0, min(m['t'], c['duration'] - dur - 0.1)), dur, 1.0)
        _, ci, src, need, speed = best
        c = clips[ci]
        used.append((ci, src, src + need))
        prev_clip = ci
        seg = {'clip': c['path'], 'src': round(src, 3), 'beats': [b0, b1], 'dur': round(dur, 4)}
        if speed != 1.0:
            seg['speed'] = speed
        horizontal = c['w'] / c['h'] > W / H + 0.05
        if c['kind'] == 'photo':
            small = min(c['w'], c['h']) < 1000
            seg['frame'] = 'fit-blur' if small else ('face' if horizontal else 'center')
            seg['drift'] = 0.06
        else:
            seg['frame'] = 'face' if horizontal else 'center'
        on_drop = drop_i is not None and b0 == drop_i
        # calm by default: hard cuts + a gentle push-in; the only hit is a flash on the drop
        if c['kind'] == 'video':
            seg['drift'] = 0.03
        if on_drop and a.pace != 'calm':
            seg['flash'] = True
        if on_drop and a.pace == 'hype':
            seg['punch'] = True
        if a.pace == 'calm' and si > 0:
            seg['xfade'] = round(min(0.4, dur / 4), 3)
        segs.append(seg)
    if card_beats:
        segs.append({'card': {'title': a.card_title or '', 'sub': a.card_sub or ''}, 'beats': [end_video, nb],
                     'dur': round(total - bt(end_video), 4), 'xfade': 0.12})
    brand = jload(a.brand) if a.brand else {'name': '', 'dark': '#111111', 'light': '#FFFFFF', 'accent': '#E8B04B',
                                            'font': 'Inter', 'font_heading': 'Inter Black'}
    plan = {
        'output': a.output, 'size': [W, H], 'fps': 30,
        'brand': brand,
        'look': {'preset': a.look or brand.get('look', 'clean')},
        'music': {'file': mj['track'], 'start': win['start'], 'fade_in': 0.0, 'fade_out': 1.2},
        'ambience': 0.0,
        'beats': beats, 'beat_pulse': False,
        'segments': segs,
        'texts': [],
        'watermark': None,
        'sharpen': 0.3,
    }
    jsave(plan, a.out)
    print(f"plan: {len(segs)} shots over {total:.2f}s ({win['bars']} bars) -> {a.out}")
    for s in segs:
        if 'card' in s:
            print(f"  [{s['beats'][0]:>3}-{s['beats'][1]:>3}] {s['dur']:.2f}s  END CARD")
        else:
            fx = ' '.join(k for k in ('punch', 'flash', 'xfade', 'drift', 'speed') if s.get(k))
            print(f"  [{s['beats'][0]:>3}-{s['beats'][1]:>3}] {s['dur']:.2f}s  {os.path.basename(s['clip'])} @{s['src']}s {fx}")


# ---------------------------------------------------------------- render
class Source:
    """Streams graded frames of one clip, monotonic in time."""

    def __init__(self, info, start, length, size, grade):
        self.info = info
        self.W, self.H = size
        self.still = None
        if info.get('image'):
            from PIL import Image, ImageOps
            tmp = tempfile.mktemp(suffix='.png')
            ImageOps.exif_transpose(Image.open(info['path'])).convert('RGB').save(tmp)
            vf = (grade + ',' if grade else '') + f'scale={self.W}:{self.H},format=bgr24'
            r = subprocess.run(['ffmpeg', '-v', 'error', '-i', tmp, '-vf', vf, '-frames:v', '1', '-f', 'rawvideo', '-'],
                               capture_output=True)
            os.remove(tmp)
            self.still = np.frombuffer(r.stdout, np.uint8).reshape(self.H, self.W, 3)
            return
        self.fps = info['fps']
        self.start = max(0.0, start)
        vf = (grade + ',' if grade else '') + f'fps={self.fps},scale={self.W}:{self.H}:flags=lanczos,format=bgr24'
        cmd = ['ffmpeg', '-v', 'error', '-ss', f'{self.start:.3f}', '-i', info['path'], '-t', f'{length + 0.3:.3f}',
               '-an', '-vf', vf, '-f', 'rawvideo', '-']
        self.p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        self.k, self.cur, self.prev = -1, None, None
        self._flow = {}

    def _advance(self, idx):
        n = self.W * self.H * 3
        while self.k < idx:
            b = self.p.stdout.read(n)
            if len(b) < n:
                break
            self.prev = self.cur
            self.cur = np.frombuffer(b, np.uint8).reshape(self.H, self.W, 3)
            self.k += 1

    def at(self, t, smooth=False):
        """Frame at source time t. smooth=True builds in-between frames with optical flow, so slow motion
        from 25/30 fps footage stays fluid instead of repeating frames."""
        if self.still is not None:
            return self.still
        x = (t - self.start) * self.fps
        if not smooth:
            self._advance(int(round(x)))
        else:
            i0 = int(math.floor(x))
            a = x - i0
            if a < 0.12 or a > 0.88:
                self._advance(i0 + (1 if a > 0.88 else 0))
            else:
                self._advance(i0 + 1)
                if self.prev is not None and self.k == i0 + 1:
                    return flow_inbetween(self.prev, self.cur, a, self._flow, i0)
        if self.cur is None:
            sys.exit(f"no frames from {self.info['path']} at {t:.2f}s (past the end?)")
        return self.cur

    def close(self):
        if self.still is None:
            self.p.stdout.close()
            self.p.kill()


def flow_inbetween(f0, f1, a, cache, key):
    """Frame at fraction a between f0 and f1 (both BGR), from bidirectional optical flow at quarter size."""
    import cv2
    h, w = f0.shape[:2]
    if key not in cache:
        cache.clear()
        q = 4
        g0 = cv2.cvtColor(cv2.resize(f0, (w // q, h // q), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
        g1 = cv2.cvtColor(cv2.resize(f1, (w // q, h // q), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
        dis = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
        F01 = dis.calc(g0, g1, None)
        F10 = dis.calc(g1, g0, None)
        F01 = cv2.resize(F01, (w, h), interpolation=cv2.INTER_LINEAR) * q
        F10 = cv2.resize(F10, (w, h), interpolation=cv2.INTER_LINEAR) * q
        gx, gy = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
        cache[key] = (F01, F10, gx, gy)
    F01, F10, gx, gy = cache[key]
    Ft0 = -(1 - a) * a * F01 + a * a * F10  # flow from the in-between frame back to f0 / on to f1
    Ft1 = (1 - a) * (1 - a) * F01 - a * (1 - a) * F10
    w0 = cv2.remap(f0, gx + Ft0[..., 0], gy + Ft0[..., 1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    w1 = cv2.remap(f1, gx + Ft1[..., 0], gy + Ft1[..., 1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    return cv2.addWeighted(w0, 1 - a, w1, a, 0)


def face_path(info, t0, length, rot_size):
    """Normalised (t, cx, cy, size) of the main face, sampled at 4 fps."""
    w0 = 480
    h0 = even(w0 * info['h'] / info['w'])
    pts = []
    if info.get('image'):
        from PIL import Image, ImageOps
        g = np.array(ImageOps.exif_transpose(Image.open(info['path'])).convert('L').resize((w0, h0)))
        frames = [g]
    else:
        hdr = HDR_TONEMAP + ',' if info.get('hdr') else ''
        frames = read_frames(info['path'], f'{hdr}fps=4', w0, h0, start=t0, length=max(0.3, length))
    for k, g in enumerate(frames):
        fs = faces_in(g)
        if len(fs):
            # main face: big and near the centre
            x, y, fw, fh = max(fs, key=lambda r: r[2] * r[3] * (1.2 - abs((r[0] + r[2] / 2) / w0 - 0.5)))
            pts.append((k / 4.0, (x + fw / 2) / w0, (y + fh / 2) / h0, fh / h0))
    return pts


def interp_path(pts, t, default):
    if not pts:
        return default
    ts = [p[0] for p in pts]
    if t <= ts[0]:
        return pts[0][1:3]
    if t >= ts[-1]:
        return pts[-1][1:3]
    i = next(i for i in range(len(ts)) if ts[i] >= t)
    u = (t - ts[i - 1]) / (ts[i] - ts[i - 1] + 1e-9)
    return (pts[i - 1][1] * (1 - u) + pts[i][1] * u, pts[i - 1][2] * (1 - u) + pts[i][2] * u)


def smooth_pts(pts):
    if len(pts) < 3:
        return pts
    xs = np.array([p[1] for p in pts])
    ys = np.array([p[2] for p in pts])
    xm = np.array([np.median(xs[max(0, i - 2):i + 3]) for i in range(len(xs))])
    ym = np.array([np.median(ys[max(0, i - 2):i + 3]) for i in range(len(ys))])
    if xm.max() - xm.min() < 0.06:  # nearly still: lock the frame
        xm[:] = np.median(xm)
    if ym.max() - ym.min() < 0.06:
        ym[:] = np.median(ym)
    return [(p[0], float(x), float(y), p[3]) for p, x, y in zip(pts, xm, ym)]


def seg_frames(seg, n, pre, ctx, t_abs0):
    """Yield pre+n frames (pre = pre-roll for a crossfade into this shot)."""
    import cv2
    Wo, Ho, fps = ctx['W'], ctx['H'], ctx['fps']
    if 'card' in seg:
        yield from card_frames(seg, n, pre, ctx)
        return
    if 'stack' in seg:  # split screen: sub-shots stacked top to bottom, divided by a thin line
        parts = seg['stack']
        k = len(parts)
        gap = max(2, int(6 * Wo / 1080))
        hs = [(Ho - gap * (k - 1)) // k] * k
        hs[-1] = Ho - gap * (k - 1) - sum(hs[:-1])
        gens = []
        for p, hh in zip(parts, hs):
            sub = dict(p)
            sub.setdefault('dur', seg.get('dur'))
            c2 = dict(ctx, H=hh)
            gens.append(seg_frames(sub, n, pre, c2, t_abs0))
        line = hex_rgb(ctx['brand'].get('accent', '#FFFFFF'))[::-1]
        for _ in range(pre + n):
            fr = [next(g) for g in gens]
            out = np.empty((Ho, Wo, 3), np.uint8)
            out[:] = line
            y = 0
            for f in fr:
                out[y:y + f.shape[0]] = f
                y += f.shape[0] + gap
            yield out
        return
    info = ctx['probe'](seg['clip'])
    A = Wo / Ho
    # source time for every output frame
    times = []
    speed = float(seg.get('speed', 1.0))
    ramp = seg.get('ramp')
    s = float(seg.get('src', 0.0)) - pre * speed / fps
    for j in range(-pre, n):
        times.append(s)
        if ramp:
            u = max(0.0, j / max(1, n - 1))
            pts = ramp
            k = next((i for i in range(1, len(pts)) if pts[i][0] >= u), len(pts) - 1)
            u0, s0 = pts[k - 1]
            u1, s1 = pts[k]
            sp = s0 + (s1 - s0) * ((u - u0) / (u1 - u0 + 1e-9))
        else:
            sp = speed
        s += sp / fps
    if seg.get('loop'):
        L = float(seg['loop'])
        base = float(seg.get('src', 0.0))
        times = [base + ((t - base) % L) for t in times]
    times = [max(0.0, t) for t in times]
    mode = seg.get('frame', 'center')
    w, h = info['w'], info['h']
    fit = (mode == 'fit-blur')
    if fit:
        f = min(1.0, 1.25 * Wo / w)
    else:
        cw = h * A if w / h > A else w
        f = min(1.0, 1.25 * Wo / cw)
    dw, dh = even(w * f), even(h * f)
    t_lo, t_hi = min(times), max(times)
    looped = bool(seg.get('loop')) and not info.get('image')
    src = Source(info, t_lo, t_hi - t_lo + 0.1, (dw, dh), ctx['grade'](info))
    loop_buf = None
    if looped:  # decode the short loop range once
        fr_t = sorted(set(round(t * info['fps']) for t in times))
        loop_buf = {k: src.at(k / info['fps']).copy() for k in fr_t}
    # framing
    cw = dh * A if dw / dh > A else dw
    ch = cw / A
    z0 = float(seg.get('zoom', 1.0))
    track = None
    if mode == 'face':
        track = smooth_pts(face_path(info, t_lo, t_hi - t_lo + 0.1, (dw, dh)))
    fixed_x = None
    m = re.match(r'^(?:x=)?([0-9.]+)$', str(mode))
    if m:
        fixed_x = float(m.group(1))
    pan = re.match(r'^pan:([0-9.]+)-([0-9.]+)$', str(mode))
    drift = float(seg.get('drift', 0.0))
    punch = seg.get('punch')
    flash = seg.get('flash')
    shake = seg.get('shake')
    rng = np.random.default_rng(7)
    sx_s = sy_s = None
    smooth = bool(seg.get('smooth', speed < 0.95 or bool(ramp)))
    for jj, st in enumerate(times):
        j = jj - pre
        frame = loop_buf[round(st * info['fps'])] if looped else src.at(st, smooth)
        t_rel = st - t_lo
        z = z0 * (1 + drift * max(0, j) / max(1, n))
        if punch and j >= 0:
            z *= 1 + 0.13 * (1 - ease_out(j / 8.0))
        if ctx['pulse']:
            ta = t_abs0 + j / fps
            for b in ctx['beat_abs']:
                if 0 <= ta - b < 0.25:
                    z *= 1 + 0.035 * math.exp(-(ta - b) / 0.07)
        if fit:
            out = fit_blur(frame, Wo, Ho, z)
        else:
            if track:
                fx, fy = interp_path(track, t_rel, (0.5, 0.4))
            elif fixed_x is not None:
                fx, fy = fixed_x, 0.45
            elif pan:
                u = max(0, j) / max(1, n - 1)
                fx, fy = float(pan.group(1)) + (float(pan.group(2)) - float(pan.group(1))) * u, 0.45
            else:
                fx, fy = 0.5, 0.45
            vw, vh = cw / z, ch / z
            cx = fx * dw
            cy = fy * dh + vh * 0.10  # keep faces in the upper part of the frame
            if sx_s is None or not track:
                sx_s, sy_s = cx, cy
            else:
                sx_s += (cx - sx_s) * 0.12
                sy_s += (cy - sy_s) * 0.12
            ox = oy = 0.0
            if shake and j >= 0:
                amp = 14 * math.exp(-j / 6.0)
                ox, oy = rng.normal(0, amp), rng.normal(0, amp)
            x0 = min(max(sx_s - vw / 2 + ox, 0), dw - vw)
            y0 = min(max(sy_s - vh / 2 + oy, 0), dh - vh)
            sc = Wo / vw
            M = np.float32([[sc, 0, -sc * x0], [0, sc, -sc * y0]])
            out = cv2.warpAffine(frame, M, (Wo, Ho), flags=cv2.INTER_CUBIC if sc > 1 else cv2.INTER_AREA,
                                 borderMode=cv2.BORDER_REPLICATE)
        if flash and 0 <= j < 6:
            a = 0.85 * math.exp(-j / 1.6)
            out = cv2.addWeighted(out, 1 - a, np.full_like(out, 255), a, 0)
        yield out
    src.close()


def fit_blur(frame, Wo, Ho, z=1.0):
    import cv2
    h, w = frame.shape[:2]
    A = Wo / Ho
    # background: cover crop, blurred and darkened
    cw = h * A if w / h > A else w
    ch = cw / A
    x0, y0 = int((w - cw) / 2), int((h - ch) / 2)
    bg = cv2.resize(frame[y0:y0 + int(ch), x0:x0 + int(cw)], (Wo // 10, Ho // 10), interpolation=cv2.INTER_AREA)
    bg = cv2.GaussianBlur(bg, (0, 0), 3)
    bg = cv2.resize(bg, (Wo, Ho), interpolation=cv2.INTER_LINEAR)
    bg = (bg * 0.5).astype(np.uint8)
    s = Wo / w * z
    fw, fh = int(round(w * s)), int(round(h * s))
    fg = cv2.resize(frame, (fw, fh), interpolation=cv2.INTER_CUBIC if s > 1 else cv2.INTER_AREA)
    ox, oy = (Wo - fw) // 2, (Ho - fh) // 2
    sx0, sy0 = max(0, -ox), max(0, -oy)
    dx0, dy0 = max(0, ox), max(0, oy)
    ww, hh = min(fw - sx0, Wo - dx0), min(fh - sy0, Ho - dy0)
    bg[dy0:dy0 + hh, dx0:dx0 + ww] = fg[sy0:sy0 + hh, sx0:sx0 + ww]
    return bg


def card_layout(brand, card, W, H):
    """Logo box and text rows of the end card (shared by the picture and the text layer)."""
    k = W / 1080.0
    logo = card.get('logo', True)
    path = brand.get('logo') if logo is True else (logo or None)
    lw = lh = 0
    if path and os.path.exists(path):
        from PIL import Image
        iw, ih = Image.open(path).size
        sc = min(W * float(card.get('logo_width', 0.72)) / iw, H * 0.24 / ih)
        lw, lh = int(iw * sc), int(ih * sc)
    has_title = bool(card.get('title'))
    block = lh + (110 * k if has_title else 0) + (80 * k if card.get('sub') else 0)
    top = H * 0.45 - block / 2
    ly = top
    title_y = ly + lh + (70 * k if lh else 0) + 40 * k
    sub_y = (title_y + 80 * k) if has_title else (ly + lh + 70 * k)
    return {'path': path, 'x': (W - lw) // 2, 'y': int(ly), 'w': lw, 'h': lh, 'title_y': title_y, 'sub_y': sub_y}


def card_frames(seg, n, pre, ctx):
    import cv2
    Wo, Ho = ctx['W'], ctx['H']
    brand = ctx['brand']
    card = seg['card']
    base = np.zeros((Ho, Wo, 3), np.uint8)
    r, g, b = hex_rgb(card.get('bg') or brand.get('card_bg') or brand.get('dark', '#111111'))
    base[:] = (b, g, r)
    # soft vignette
    yy, xx = np.mgrid[0:Ho, 0:Wo]
    d = np.sqrt(((xx - Wo / 2) / Wo) ** 2 + ((yy - Ho * 0.42) / Ho) ** 2)
    bright = (r * 0.3 + g * 0.59 + b * 0.11) > 160
    vig = np.clip(1.04 - d * 0.35, 0.86, 1.04) if bright else np.clip(1.15 - d * 0.9, 0.55, 1.15)
    base = (base * vig[..., None]).clip(0, 255).astype(np.uint8)
    lay = card_layout(brand, card, Wo, Ho)
    lg = None
    if lay['path'] and lay['w']:
        from PIL import Image
        lg = np.array(Image.open(lay['path']).convert('RGBA').resize((lay['w'], lay['h']), Image.LANCZOS))
    for jj in range(pre + n):
        j = jj
        out = base.copy()
        if lg is not None:
            p = ease_out(j / (0.6 * ctx['fps']))
            sc = 0.92 + 0.08 * p
            lw, lh = int(lg.shape[1] * sc), int(lg.shape[0] * sc)
            im = cv2.resize(lg, (lw, lh), interpolation=cv2.INTER_AREA)
            x0, y0 = (Wo - lw) // 2, lay['y'] + (lay['h'] - lh) // 2
            a = (im[..., 3:4] / 255.0) * p
            rgb = im[..., :3][..., ::-1]
            roi = out[y0:y0 + lh, x0:x0 + lw]
            out[y0:y0 + lh, x0:x0 + lw] = (roi * (1 - a) + rgb * a).astype(np.uint8)
        yield out


# ---------------------------------------------------------------- text (ASS)
STYLE_DEF = {
    # name: (font key, size, bold, box)
    'hook': ('font_heading', 104, 0, False),
    'title': ('font_heading', 86, 0, False),
    'big': ('font_heading', 150, 0, False),
    'lower': ('font', 50, 1, True),
    'lower_sub': ('font', 36, 0, True),
    'cta': ('font_heading', 76, 0, False),
    'caption': ('font', 56, 1, True),
    'card': ('font_heading', 76, 0, False),
    'card_sub': ('font', 46, 0, False),
    'small': ('font', 38, 1, False),
}


_EM = {}


def em_ratio(ff):
    """libass sizes text by the font's line height (OS/2 win ascent + descent), not by its em: em px = size * ratio."""
    if ff not in _EM:
        r = 1.0
        try:
            from fontTools.ttLib import TTFont
            t = TTFont(ff, lazy=True)
            os2 = t['OS/2']
            r = t['head'].unitsPerEm / float(os2.usWinAscent + os2.usWinDescent)
        except Exception:
            try:
                from PIL import ImageFont
                a_, d_ = ImageFont.truetype(ff, 1000).getmetrics()
                r = 1000.0 / (a_ + d_)
            except Exception:
                pass
        _EM[ff] = r
    return _EM[ff]


def text_width(txt, fam, size):
    from PIL import ImageFont
    ff = font_file(fam)
    try:
        f = ImageFont.truetype(ff, max(1, int(round(size * em_ratio(ff)))))
        return f.getlength(txt)
    except Exception:
        return len(txt) * size * 0.5


SHORT_WORDS = {'ΚΑΙ', 'ΣΕ', 'ΤΟ', 'ΤΑ', 'ΤΗ', 'ΤΗΝ', 'ΤΟΝ', 'ΤΟΥ', 'ΤΗΣ', 'ΤΩΝ', 'Ο', 'Η', 'ΟΙ', 'ΜΕ', 'ΓΙΑ', 'ΑΠΟ',
               'ΣΤΟ', 'ΣΤΗ', 'ΣΤΗΝ', 'ΣΤΑ', 'ΘΑ', 'ΝΑ', 'ΔΕΝ', 'ΕΝΑ', 'ΜΙΑ', '&', 'A', 'AN', 'THE', 'AND', 'OF', 'TO',
               'IN', 'ON', 'FOR', 'WITH', 'AT', 'BY', 'OR', '-', '·'}


def wrap(txt, fam, size, maxw):
    """Fewest lines that fit, with balanced widths; short function words never end a line.
    Returns lines as lists of (word, accented)."""
    out = []
    for para in txt.split('\n'):
        toks = parse_markup(para)
        if not toks:
            continue
        words = [t[0] for t in toks]
        W_ = [text_width(w, fam, size) for w in words]
        sp = text_width(' ', fam, size)
        n = len(words)

        def width(i, j):
            return sum(W_[i:j]) + sp * (j - i - 1)

        best = None
        for lines_n in range(1, n + 1):
            dp = {(0, 0): (0.0, 0.0, [])}
            for k in range(lines_n):
                nd = {}
                for (i, kk), (mx, rag, br) in dp.items():
                    for j in range(i + 1, n + 1):
                        wdt = width(i, j)
                        if wdt > maxw and j - i > 1:
                            break
                        pen = maxw * 0.6 if (j < n and words[j - 1].upper() in SHORT_WORDS) else 0
                        cand = (max(mx, wdt), rag + (maxw - wdt) ** 2 + pen ** 2, br + [j])
                        key = (j, kk + 1)
                        if key not in nd or cand[:2] < nd[key][:2]:
                            nd[key] = cand
                dp = nd
            fin = dp.get((n, lines_n))
            if fin and fin[0] <= maxw + 1:
                best = fin
                break
        if best is None:
            best = (0, 0, list(range(1, n + 1)))
        i = 0
        for j in best[2]:
            out.append(toks[i:j])
            i = j
    return out


def fit_size(txt, fam, size, maxw):
    """Shrink the font until the longest word fits the safe width."""
    longest = max((text_width(w.strip('*'), fam, size) for w in re.split(r'\s+', txt) if w), default=0)
    return size if longest <= maxw else int(size * maxw / longest * 0.98)


def ass_time(t):
    t = max(0, t)
    h = int(t // 3600)
    m = int(t % 3600 // 60)
    s = t % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def build_ass(plan, segs_abs, path):
    W, H = plan['size']
    brand = plan.get('brand', {})
    k = W / 1080.0
    fonts = {'font': brand.get('font', 'Inter'), 'font_heading': brand.get('font_heading', 'Inter Black')}
    light = brand.get('light', '#FFFFFF')
    accent = brand.get('accent', '#E8B04B')
    dark = brand.get('dark', '#111111')
    lines = ['[Script Info]', 'ScriptType: v4.00+', f'PlayResX: {W}', f'PlayResY: {H}', 'WrapStyle: 2',
             'ScaledBorderAndShadow: yes', '', '[V4+ Styles]',
             'Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, '
             'Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, '
             'MarginR, MarginV, Encoding']
    for name, (fk, size, bold, box) in STYLE_DEF.items():
        if box:
            lines.append(f"Style: {name},{fonts[fk]},{int(size * k)},{ass_color(light)},{ass_color(accent)},"
                         f"{ass_color(dark, 0x40)},{ass_color(dark, 0x40)},{-1 if bold else 0},0,0,0,100,100,0,0,3,"
                         f"{int(14 * k)},0,5,0,0,0,1")
        else:
            lines.append(f"Style: {name},{fonts[fk]},{int(size * k)},{ass_color(light)},{ass_color(accent)},"
                         f"{ass_color(dark, 0x60)},{ass_color('#000000', 0xA8)},{-1 if bold else 0},0,0,0,100,100,1,0,1,"
                         f"0,{max(1, int(3 * k))},5,0,0,0,1")
    lines += ['', '[Events]', 'Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text']
    texts = list(plan.get('texts', []))
    for s, t0, t1 in segs_abs:  # end-card text
        if 'card' in s:
            c = s['card']
            col = c.get('text') or brand.get('card_text')
            if c.get('title'):
                texts.append({'text': c['title'], 'start': t0 + 0.25, 'end': t1, 'style': 'card', 'pos': 'card',
                              'anim': 'rise', 'color': col, '_card': c})
            if c.get('sub'):
                texts.append({'text': c['sub'], 'start': t0 + 0.45, 'end': t1, 'style': 'card_sub', 'pos': 'card_sub',
                              'anim': 'rise', 'color': col, '_card': c})
    if plan.get('srt'):
        texts += srt_texts(plan['srt'])
    beats_abs = plan.get('_beat_abs', [])
    left, right = SAFE['left'] * k, W - SAFE['right'] * k
    maxw = right - left
    card_bottom = None
    for tx in texts:
        st = tx.get('style', 'title')
        fk, size, bold, box = STYLE_DEF.get(st, STYLE_DEF['title'])
        if fk == 'font_heading' and 'size' not in tx:
            size = size * float(brand.get('heading_scale', 1.0))  # serif faces with small caps height need more
        size = int(tx.get('size', size) * k)
        fam = fonts[fk] + (':bold' if bold else '')
        txt = tx['text']
        if tx.get('caps'):
            txt = greek_upper(txt)
        elif brand.get('greek_caps_no_accents', True) and txt.upper() == txt:
            txt = greek_upper(txt)
        lim = maxw - (28 * k if box else 0)
        size = fit_size(txt, fam, size, lim)
        ls = wrap(txt, fam, size, lim)
        lh = size * em_ratio(font_file(fam)) * 1.32  # line pitch from the visible glyph size, not the ASS size
        pos = tx.get('pos', 'top')
        align = tx.get('align', 'left' if pos == 'bottom-left' else 'center')
        if pos == 'top':
            y = SAFE['top'] * k + 60 * k + lh * len(ls) / 2
        elif pos == 'middle':
            y = H * 0.46
        elif pos in ('bottom', 'bottom-left'):
            y = H - SAFE['bottom'] * k - 30 * k - lh * len(ls) / 2
        elif pos in ('card', 'card_sub'):
            lb = card_layout(plan.get('brand', {}), tx.get('_card', {}), W, H)
            if pos == 'card':
                y = lb['title_y'] + lh * (len(ls) - 1) / 2
                card_bottom = y + lh * len(ls) / 2
            else:  # below the title, however many lines it took
                top = max(lb['sub_y'] - lh / 2, card_bottom + 22 * k) if card_bottom else lb['sub_y'] - lh / 2
                y = top + lh * len(ls) / 2
        else:
            y = float(pos)
        cxm = (left + right) / 2
        t0, t1 = float(tx['start']), float(tx['end'])
        tx['_band'] = (y - lh * len(ls) / 2, y + lh * len(ls) / 2)
        anim = tx.get('anim', 'pop')
        wb = [b for b in beats_abs if t0 - 0.03 <= b < t1 - 0.2][::max(1, int(tx.get('every', 1)))]  # every: beats per word
        widx = 0
        base = tx.get('color') or light
        for li, toks in enumerate(ls):
            ly = y - lh * (len(ls) - 1) / 2 + li * lh
            an = 5 if align == 'center' else 4
            x = cxm if align == 'center' else left
            col = ('\\1c' + ass_color(tx['color']) + '\\4a&HFF&') if tx.get('color') else ''
            if anim in ('beat-words', 'words'):
                # every word lands on its own beat (or every 0.18 s); the full line is laid out in each event,
                # later words transparent, so word positions never shift
                times_w = []
                for _ in toks:
                    times_w.append(wb[widx] if anim == 'beat-words' and widx < len(wb) else t0 + widx * 0.18)
                    widx += 1
                for wi in range(len(toks)):
                    parts = []
                    for wj, (wd, acc) in enumerate(toks):
                        if wj < wi:
                            parts.append(word_tag(wd, acc, accent, base))
                        elif wj == wi:
                            parts.append('{\\alpha&HFF&\\blur6\\t(0,140,\\alpha&H00&\\blur0)}' + word_tag(wd, acc, accent, base)
                                         + '{\\alpha&H00&\\blur0}')
                        else:
                            parts.append('{\\alpha&HFF&}' + wd + '{\\alpha&H00&}')
                    e_end = times_w[wi + 1] if wi + 1 < len(toks) else t1
                    fade = '\\fad(0,160)' if wi == len(toks) - 1 else ''
                    lines.append(f"Dialogue: 1,{ass_time(times_w[wi])},{ass_time(e_end)},{st},,0,0,0,,"
                                 f"{{\\an{an}\\pos({x:.0f},{ly:.0f})\\fs{size}{fade}{col}}}{' '.join(parts)}")
                continue
            tag = f"\\an{an}\\pos({x:.0f},{ly:.0f})"
            if anim == 'pop':
                tag += '\\fad(60,160)\\fscx82\\fscy82\\t(0,170,\\fscx100\\fscy100)'
            elif anim == 'rise':
                tag = f"\\an{an}\\move({x:.0f},{ly + 36 * k:.0f},{x:.0f},{ly:.0f},0,260)\\fad(200,200)"
            elif anim == 'fade':
                tag += '\\fad(250,250)'
            tag += f"\\fs{size}" + col  # the size computed above (custom size, heading_scale, fit) — not the style's default
            body = ' '.join(word_tag(wd, acc, accent, base) for wd, acc in toks)
            lines.append(f"Dialogue: 1,{ass_time(t0)},{ass_time(t1)},{st},,0,0,0,,{{{tag}}}{body}")
    with open(path, 'w', encoding='utf8') as f:
        f.write('\n'.join(lines) + '\n')
    return texts


def accentize(s, accent, light):
    return re.sub(r'\*([^*]+)\*', lambda m: '{\\1c' + ass_color(accent) + '}' + m.group(1) + '{\\1c' + ass_color(light) + '}', s)


def parse_markup(txt):
    """'Ο γάμος *σας, όπως* τον' -> [(word, accented), ...]; *...* may span several words."""
    out, on = [], False
    for w in txt.split(' '):
        if not w:
            continue
        starts, ends = w.startswith('*'), w.endswith('*') and len(w) > 1
        acc = on or starts
        if starts and not ends:
            on = True
        if ends:
            on = False
        out.append((w.strip('*'), acc))
    return out


def word_tag(w, acc, accent, base):
    return ('{\\1c' + ass_color(accent) + '}' + w + '{\\1c' + ass_color(base) + '}') if acc else w


def greek_upper(s):
    """Upper-case with Greek rules: no tonos on capitals; a stressed vowel before ι/υ gives Ϊ/Ϋ (ρολόι -> ΡΟΛΟΪ)."""
    import unicodedata
    d = unicodedata.normalize('NFD', s.upper())
    out, i, pending = [], 0, False
    while i < len(d):
        base = d[i]
        i += 1
        marks = ''
        while i < len(d) and unicodedata.category(d[i]) == 'Mn':
            marks += d[i]
            i += 1
        if 'Ͱ' <= base <= 'Ͽ':
            stressed = any(m in '́͂' for m in marks)
            keep = '̈' if '̈' in marks else ''
            if pending and base in 'ΙΥ' and not keep:
                keep = '̈'
            pending = stressed and base in 'ΑΕΟ' and not keep
            out.append(base + keep)
        else:
            pending = False
            out.append(base + marks)
    return unicodedata.normalize('NFC', ''.join(out))


def srt_texts(path):
    txt = open(path, encoding='utf8-sig').read()
    out = []
    for blk in re.split(r'\n\s*\n', txt.strip()):
        m = re.search(r'(\d+):(\d+):(\d+)[,.](\d+)\s*-->\s*(\d+):(\d+):(\d+)[,.](\d+)', blk)
        if not m:
            continue
        g = list(map(int, m.groups()))
        t0 = g[0] * 3600 + g[1] * 60 + g[2] + g[3] / 1000
        t1 = g[4] * 3600 + g[5] * 60 + g[6] + g[7] / 1000
        body = ' '.join(l.strip() for l in blk[m.end():].strip().splitlines())
        out.append({'text': body, 'start': t0, 'end': t1, 'style': 'caption', 'pos': 'bottom', 'anim': 'fade'})
    return out


# ---------------------------------------------------------------- audio
def read_audio(path, start, length, tempo=1.0):
    af = []
    t = tempo
    while t < 0.5:
        af.append('atempo=0.5')
        t /= 0.5
    while t > 2.0:
        af.append('atempo=2.0')
        t /= 2.0
    if abs(t - 1) > 1e-3:
        af.append(f'atempo={t:.5f}')
    cmd = ['ffmpeg', '-v', 'error', '-ss', f'{max(0, start):.4f}', '-i', path, '-t', f'{length * tempo + 0.1:.4f}', '-vn']
    if af:
        cmd += ['-af', ','.join(af)]
    cmd += ['-ac', '2', '-ar', str(SR), '-f', 'f32le', '-']
    r = subprocess.run(cmd, capture_output=True)
    a = np.frombuffer(r.stdout, np.float32).reshape(-1, 2) if r.stdout else np.zeros((0, 2), np.float32)
    n = int(round(length * SR))
    if len(a) < n:
        a = np.vstack([a, np.zeros((n - len(a), 2), np.float32)])
    return a[:n].copy()


def build_audio(plan, segs_abs, total, work):
    n = int(round(total * SR))
    mix = np.zeros((n, 2), np.float32)
    duck = np.ones(n, np.float32)
    amb_default = float(plan.get('ambience', 0.0))
    ramp = int(0.12 * SR)
    for s, t0, t1 in segs_abs:
        if 'card' in s:
            continue
        if 'stack' in s:  # split screen: sound from the sub-shot marked with "audio", if any
            sub = next((p for p in s['stack'] if 'audio' in p), None)
            if sub is None:
                continue
            s = dict(sub, dur=s['dur'])
        gain = float(s.get('audio', amb_default))
        info = PROBE_CACHE.get(s['clip'])
        if gain <= 0 or not info or not info.get('has_audio') or s.get('ramp') or s.get('loop'):
            continue
        L = t1 - t0
        a = read_audio(s['clip'], float(s.get('src', 0)), L, float(s.get('speed', 1.0))) * gain
        f = min(int(0.015 * SR), len(a) // 2)
        if f:
            env = np.linspace(0, 1, f, dtype=np.float32)[:, None]
            a[:f] *= env
            a[-f:] *= env[::-1]
        i0 = int(round(t0 * SR))
        m = min(len(a), n - i0)
        mix[i0:i0 + m] += a[:m]
        if gain >= 0.6 and 'audio' in s:  # a voice moment: duck the music
            lvl = float(plan.get('duck', 0.3))
            i1 = i0 + m
            duck[i0:i1] = np.minimum(duck[i0:i1], lvl)
            for i in range(ramp):
                u = i / ramp
                if i0 - ramp + i >= 0:
                    duck[i0 - ramp + i] = min(duck[i0 - ramp + i], 1 - (1 - lvl) * u)
                if i1 + i < n:
                    duck[i1 + i] = min(duck[i1 + i], lvl + (1 - lvl) * u)
    mu = plan.get('music')
    if mu and mu.get('file'):
        m = read_audio(mu['file'], float(mu.get('start', 0)), total)
        fi, fo = float(mu.get('fade_in', 0)), float(mu.get('fade_out', 1.0))
        if fi > 0:
            k = int(fi * SR)
            m[:k] *= np.linspace(0, 1, k, dtype=np.float32)[:, None]
        if fo > 0:
            k = min(len(m), int(fo * SR))
            m[-k:] *= (np.linspace(1, 0, k, dtype=np.float32) ** 1.5)[:, None]
        mix += m * float(mu.get('gain', 1.0)) * duck[:, None]
    raw = os.path.join(work, 'mix.f32')
    mix.astype(np.float32).tofile(raw)
    target = float(plan.get('lufs', -14))
    base = ['ffmpeg', '-v', 'info', '-f', 'f32le', '-ar', str(SR), '-ac', '2', '-i', raw]
    if np.abs(mix).max() < 1e-4:
        out = os.path.join(work, 'master.wav')
        sh(base[:2] + ['error', '-y'] + base[3:] + ['-c:a', 'pcm_s16le', out])
        return out
    ln = f'loudnorm=I={target}:TP=-2:LRA=11'
    r = subprocess.run(base + ['-af', ln + ':print_format=json', '-f', 'null', '-'], capture_output=True, text=True)
    js = json.loads(r.stderr[r.stderr.rfind('{'):r.stderr.rfind('}') + 1])
    ln2 = (f"{ln}:measured_I={js['input_i']}:measured_TP={js['input_tp']}:measured_LRA={js['input_lra']}:"
           f"measured_thresh={js['input_thresh']}:offset={js['target_offset']}:linear=true")
    out = os.path.join(work, 'master.wav')
    sh(['ffmpeg', '-v', 'error', '-y', '-f', 'f32le', '-ar', str(SR), '-ac', '2', '-i', raw, '-af',
        ln2 + f',aresample=192000,alimiter=limit=0.8:level=false:attack=1:release=60,aresample={SR},apad', '-t', f'{total:.4f}', '-c:a', 'pcm_s16le', out])
    return out


# ---------------------------------------------------------------- render command
PROBE_CACHE = {}


def cached_probe(p):
    if p not in PROBE_CACHE:
        PROBE_CACHE[p] = probe(p)
    return PROBE_CACHE[p]


def cmd_render(a):
    plan = jload(a.plan)
    base_dir = os.path.dirname(os.path.abspath(a.plan))
    os.chdir(base_dir)
    W, H = plan['size']
    fps = int(plan.get('fps', 30))
    scale = float(a.scale)
    Wr, Hr = even(W * scale), even(H * scale)
    segs = plan['segments']
    # absolute timeline (frame exact, no drift)
    T, segs_abs = 0.0, []
    bounds = [0]
    for s in segs:
        T += float(s['dur'])
        bounds.append(int(round(T * fps)))
    for i, s in enumerate(segs):
        segs_abs.append((s, bounds[i] / fps, bounds[i + 1] / fps))
    total = bounds[-1] / fps
    for s in segs:
        for c in ([s] + list(s.get('stack', []))):
            if 'clip' in c:
                cached_probe(c['clip'])
    beat_abs = [float(b) for b in plan.get('beats', [])]
    plan['_beat_abs'] = beat_abs
    work = tempfile.mkdtemp(prefix='beatreel_')
    ass = os.path.join(work, 'texts.ass')
    texts = build_ass(plan, segs_abs, ass)
    print(f"render {len(segs)} shots, {total:.2f}s, {W}x{H}@{fps}{' (preview x%.2f)' % scale if scale != 1 else ''}")
    audio = build_audio(plan, segs_abs, total, work)
    look = plan.get('look', {})
    ctx = {'W': Wr, 'H': Hr, 'fps': fps, 'probe': cached_probe, 'brand': plan.get('brand', {}),
           'grade': lambda info: grade_chain(look, info), 'pulse': bool(plan.get('beat_pulse')),
           'beat_abs': beat_abs}
    # soft darkening behind each text block (no outlines): a smooth band centred on the text
    shade = []
    yy = np.arange(Hr, dtype=np.float32)
    for tx in texts:
        if tx.get('style') in ('card', 'card_sub') or tx.get('shade') is False or '_band' not in tx:
            continue
        if STYLE_DEF.get(tx.get('style', 'title'), (0, 0, 0, False))[3]:
            continue  # boxed styles carry their own background
        y0, y1 = (v * Hr / H for v in tx['_band'])
        yc, hb = (y0 + y1) / 2, (y1 - y0) / 2 + 0.09 * Hr
        m = np.exp(-((yy - yc) / hb) ** 4)
        shade.append((float(tx['start']), float(tx['end']), m, float(tx.get('shade', 0.5))))
    out_path = os.path.abspath(a.out or plan.get('output', 'reel.mp4'))
    if scale != 1 and not a.out:
        out_path = out_path.replace('.mp4', '_preview.mp4')
    vf = []
    sharpen = float(plan.get('sharpen', 0.3))
    if sharpen > 0:
        vf.append(f'unsharp=5:5:{sharpen:.2f}:5:5:0')
    fontsdir = plan.get('brand', {}).get('fonts_dir')
    vf.append('ass=texts.ass' + (f":fontsdir='{os.path.abspath(fontsdir)}'" if fontsdir else ''))
    inputs = ['-f', 'rawvideo', '-pix_fmt', 'bgr24', '-s', f'{Wr}x{Hr}', '-r', str(fps), '-i', '-', '-i', audio]
    fc = f"[0:v]{','.join(vf)}[v0]"
    last = 'v0'
    wm = plan.get('watermark')
    if wm and wm.get('logo') and os.path.exists(wm['logo']):
        inputs += ['-loop', '1', '-i', os.path.abspath(wm['logo'])]
        ww = int(float(wm.get('width', 170)) * Wr / 1080)
        op = float(wm.get('opacity', 0.85))
        mk = int(SAFE['left'] * Wr / 1080)
        posd = {'top-left': (f'{mk}', f'{int(SAFE["top"] * Hr / 1920)}'),
                'top-right': (f'W-w-{int(SAFE["right"] * Wr / 1080)}', f'{int(SAFE["top"] * Hr / 1920)}'),
                'bottom-left': (f'{mk}', f'H-h-{int(SAFE["bottom"] * Hr / 1920)}'),
                'center': ('(W-w)/2', '(H-h)/2')}
        px, py = posd.get(wm.get('pos', 'top-left'), posd['top-left'])
        t_end = total - (segs[-1]['dur'] if 'card' in segs[-1] else 0)
        fc += (f";[2:v]scale={ww}:-1,format=rgba,colorchannelmixer=aa={op}[lg];"
               f"[v0][lg]overlay={px}:{py}:shortest=1:enable='between(t,{float(wm.get('from', 0))},{t_end})'[v1]")
        last = 'v1'
    cmd = ['ffmpeg', '-v', 'error', '-y'] + inputs + ['-filter_complex', fc, '-map', f'[{last}]', '-map', '1:a',
                                                      '-c:v', 'libx264', '-preset', a.preset, '-crf', str(a.crf),
                                                      '-pix_fmt', 'yuv420p', '-profile:v', 'high', '-r', str(fps),
                                                      '-c:a', 'aac', '-b:a', '256k', '-ar', str(SR),
                                                      '-movflags', '+faststart', '-t', f'{total:.4f}', out_path]
    enc = subprocess.Popen(cmd, stdin=subprocess.PIPE, cwd=work, stderr=subprocess.PIPE)
    gens = {}

    def gen(i):
        if i not in gens:
            pre = int(round(float(segs[i].get('xfade', 0)) * fps)) if i > 0 else 0
            pre = min(pre, bounds[i] - bounds[i - 1] - 1) if i > 0 else 0
            gens[i] = (seg_frames(segs[i], bounds[i + 1] - bounds[i], max(0, pre), ctx, bounds[i] / fps), max(0, pre))
        return gens[i]

    import cv2
    grain = None
    if float(plan.get('grain', 0)) > 0:
        rng = np.random.default_rng(3)
        amp = float(plan['grain']) * 40
        grain = [np.repeat(rng.normal(0, amp, (Hr, Wr, 1)).astype(np.int16), 3, axis=2) for _ in range(4)]
    fno = 0
    try:
        for i in range(len(segs)):
            g, _ = gen(i)
            n = bounds[i + 1] - bounds[i]
            nxt_pre = gen(i + 1)[1] if i + 1 < len(segs) else 0
            for j in range(n):
                f = next(g)
                if nxt_pre and j >= n - nxt_pre:
                    k = j - (n - nxt_pre)
                    f2 = next(gen(i + 1)[0])
                    al = (k + 1) / (nxt_pre + 1)
                    f = cv2.addWeighted(f, 1 - al, f2, al, 0)
                t = fno / fps
                mult = None
                for (s0, s1, m, stg) in shade:
                    if s0 - 0.2 <= t <= s1 + 0.2:
                        al = min(1, (t - s0 + 0.2) / 0.2, (s1 + 0.2 - t) / 0.2) * stg
                        mm = 1 - al * m
                        mult = mm if mult is None else np.minimum(mult, mm)
                if mult is not None:
                    f = (f.astype(np.float32) * mult[:, None, None]).astype(np.uint8)
                if grain is not None:
                    f = np.clip(f.astype(np.int16) + grain[fno % 4], 0, 255).astype(np.uint8)
                if plan.get('fade_in') and t < float(plan['fade_in']):
                    f = (f * (t / float(plan['fade_in']))).astype(np.uint8)
                enc.stdin.write(np.ascontiguousarray(f).tobytes())
                fno += 1
            print(f"  shot {i + 1}/{len(segs)}  {fno}/{bounds[-1]} frames", flush=True)
        enc.stdin.close()
    except BrokenPipeError:
        pass
    err = enc.stderr.read().decode('utf8', 'replace')
    rc = enc.wait()
    if rc:
        sys.exit('encoder failed:\n' + err[-2000:])
    lufs, tp = loudness(out_path)
    if tp is not None and tp > -1.0:  # AAC overshoot: pull the audio down a little, video untouched
        red = tp + 1.2
        fixed = out_path + '.tp.mp4'
        sh(['ffmpeg', '-v', 'error', '-y', '-i', out_path, '-i', audio, '-map', '0:v', '-map', '1:a', '-c:v', 'copy',
            '-af', f'volume=-{red:.2f}dB', '-c:a', 'aac', '-b:a', '256k', '-ar', str(SR), '-movflags', '+faststart',
            '-t', f'{total:.4f}', fixed])
        os.replace(fixed, out_path)
        lufs, tp = loudness(out_path)
    shutil.rmtree(work, ignore_errors=True)
    print(f"done -> {out_path}  ({total:.2f}s, {lufs} LUFS, true peak {tp} dBFS)")


def loudness(path):
    r = subprocess.run(['ffmpeg', '-v', 'info', '-i', path, '-af', 'ebur128=peak=true', '-f', 'null', '-'],
                       capture_output=True, text=True)
    tail = r.stderr[r.stderr.rfind('Summary'):]
    I = re.search(r'I:\s+(-?[\d.]+) LUFS', tail)
    P = re.search(r'Peak:\s+(-?[\d.]+) dBFS', tail)
    return (float(I.group(1)) if I else None), (float(P.group(1)) if P else None)


# ---------------------------------------------------------------- check & cover
def cmd_check(a):
    from PIL import Image, ImageDraw
    info = probe(a.video)
    r = subprocess.run(['ffmpeg', '-v', 'info', '-i', a.video, '-af', 'ebur128=peak=true', '-f', 'null', '-'],
                       capture_output=True, text=True)
    tail = r.stderr[r.stderr.rfind('Summary'):]
    I = re.search(r'I:\s+(-?[\d.]+) LUFS', tail)
    P = re.search(r'Peak:\s+(-?[\d.]+) dBFS', tail)
    lufs = float(I.group(1)) if I else None
    peak = float(P.group(1)) if P else None
    dur = info['duration']
    print(f"{info['w']}x{info['h']} {info['fps']}fps {dur:.2f}s audio={info['has_audio']} "
          f"loudness={lufs} LUFS true-peak={peak} dBFS")
    problems = []
    if (info['w'], info['h']) not in ((1080, 1920), (1080, 1350), (1080, 1080), (1920, 1080)):
        problems.append('unusual size')
    if lufs is not None and abs(lufs + 14) > 1.0:
        problems.append(f'loudness {lufs} (target -14)')
    if peak is not None and peak > -0.9:
        problems.append(f'true peak {peak} > -1 dBFS')
    base = os.path.splitext(a.video)[0]
    n = 12
    tw = 270
    th = int(tw * info['h'] / info['w'])
    sheet = Image.new('RGB', (6 * tw, 2 * th), (0, 0, 0))
    for i in range(n):
        t = dur * (i + 0.5) / n
        fr = next(read_frames(a.video, 'null', tw, even(th), start=t, length=0.2, pix='rgb24'), None)
        if fr is not None:
            sheet.paste(Image.fromarray(fr), ((i % 6) * tw, (i // 6) * th))
    sheet.save(base + '_sheet.jpg', quality=85)
    # safe-zone preview at text moments (or 3 even points)
    ts = []
    if a.plan:
        plan = jload(a.plan)
        ts = [(float(t['start']) + float(t['end'])) / 2 for t in plan.get('texts', [])][:4]
        segs = plan['segments']
        cut_t, acc = [], 0.0
        for s in segs[:-1]:
            acc += float(s['dur'])
            cut_t.append(acc)
        beats = plan.get('beats', [])
        if beats and cut_t:
            dev = [min(abs(c - b) for b in beats) * 1000 for c in cut_t]
            print(f"cuts on beats: max deviation {max(dev):.0f} ms over {len(cut_t)} cuts")
            if max(dev) > 1000 / plan.get('fps', 30) + 1:
                problems.append('a cut is off the beat grid')
        # faces under text
        tmpd = tempfile.mkdtemp()
        tl = build_ass(dict(plan, _beat_abs=[]), [], os.path.join(tmpd, 'x.ass'))
        shutil.rmtree(tmpd, ignore_errors=True)
        k_ = info['w'] / 1080.0
        for tx in tl:
            if 'card' in str(tx.get('style')) or '_band' not in tx:
                continue
            y0, y1 = tx['_band']
            hits = []
            for tt in np.linspace(float(tx['start']) + 0.15, float(tx['end']) - 0.15, 4):
                fr = next(read_frames(a.video, 'null', 540, 960, start=tt, length=0.1), None)
                if fr is None:
                    continue
                if any((fy + fh) * 2 * k_ > y0 - 20 and fy * 2 * k_ < y1 + 20 for (fx, fy, fw, fh) in faces_in(fr)):
                    hits.append(tt)
            if len(hits) >= 2:  # one stray detection is usually a false positive
                problems.append(f"text '{tx['text'][:24]}' covers a face around {hits[0]:.1f}s (move it or pick another shot)")
    ts = ts or [dur * 0.15, dur * 0.5, dur * 0.85]
    W, H = info['w'], info['h']
    k = W / 1080
    tiles = []
    for t in ts:
        fr = next(read_frames(a.video, 'null', W, H, start=t, length=0.2, pix='rgb24'), None)
        if fr is None:
            continue
        im = Image.fromarray(fr).convert('RGBA')
        ov = Image.new('RGBA', im.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(ov)
        red = (255, 40, 40, 90)
        d.rectangle([0, 0, W, SAFE['top'] * k], fill=red)
        d.rectangle([0, H - SAFE['bottom'] * k, W, H], fill=red)
        d.rectangle([W - SAFE['right'] * k, 0, W, H], fill=red)
        im = Image.alpha_composite(im, ov).convert('RGB').resize((360, int(360 * H / W)))
        tiles.append(im)
    if tiles:
        z = Image.new('RGB', (360 * len(tiles), tiles[0].height))
        for i, t in enumerate(tiles):
            z.paste(t, (i * 360, 0))
        z.save(base + '_zones.jpg', quality=85)
    print(f"contact sheet: {base}_sheet.jpg   safe zones: {base}_zones.jpg")
    print('OK' if not problems else 'CHECK: ' + '; '.join(problems))


def cmd_cover(a):
    """Cover image from any clip or photo (cropped to the reel size around the main face) with an optional title."""
    import cv2
    from PIL import Image
    info = probe(os.path.abspath(a.video))
    W, H = map(int, a.size.lower().split('x'))
    if info.get('image'):
        from PIL import ImageOps
        fr = np.array(ImageOps.exif_transpose(Image.open(a.video)).convert('RGB'))
    else:
        hdr = HDR_TONEMAP + ',' if info.get('hdr') else ''
        fr = next(read_frames(os.path.abspath(a.video), hdr + 'null', info['w'], info['h'], start=a.t, length=0.2, pix='rgb24'))
    h, w = fr.shape[:2]
    A = W / H
    cw = h * A if w / h > A else w
    ch = cw / A
    fs = faces_in(cv2.cvtColor(cv2.resize(fr, (480, even(480 * h / w))), cv2.COLOR_RGB2GRAY))
    cx, cy = w / 2, h * 0.45
    if len(fs):
        x, y, fw, fh = max(fs, key=lambda r: r[2] * r[3])
        sc = w / 480
        cx, cy = (x + fw / 2) * sc, (y + fh / 2) * sc + ch * 0.1
    x0 = int(min(max(cx - cw / 2, 0), w - cw))
    y0 = int(min(max(cy - ch / 2, 0), h - ch))
    img = np.array(Image.fromarray(fr[y0:y0 + int(ch), x0:x0 + int(cw)]).resize((W, H), Image.LANCZOS))
    work = tempfile.mkdtemp()
    out = os.path.abspath(a.out or os.path.splitext(a.video)[0] + '_cover.jpg')
    vf = 'null'
    if a.title:
        plan = {'size': [W, H], 'brand': jload(a.brand) if a.brand else {},
                'texts': [{'text': a.title, 'start': 0, 'end': 10, 'style': 'hook', 'pos': a.pos, 'anim': 'none'}],
                'segments': []}
        tl = build_ass(plan, [], os.path.join(work, 'c.ass'))
        b0, b1 = tl[0]['_band']
        yy = np.arange(H, dtype=np.float32)
        m = np.exp(-((yy - (b0 + b1) / 2) / ((b1 - b0) / 2 + 0.09 * H)) ** 4)
        img = (img * (1 - 0.5 * m)[:, None, None]).astype(np.uint8)
        vf = 'ass=c.ass'
    Image.fromarray(img).save(os.path.join(work, 'base.png'))
    sh(['ffmpeg', '-v', 'error', '-y', '-i', 'base.png', '-frames:v', '1', '-vf', vf, '-q:v', '2', out], cwd=work)
    shutil.rmtree(work, ignore_errors=True)
    print('cover ->', out)


FONTS = {  # Greek-capable brand fonts from github.com/google/fonts (static instances made locally)
    'EB Garamond Medium': ('ofl/ebgaramond/EBGaramond%5Bwght%5D.ttf', {'wght': 500}),
    'EB Garamond SemiBold': ('ofl/ebgaramond/EBGaramond%5Bwght%5D.ttf', {'wght': 600}),
    'Fira Sans Extra Condensed ExtraBold': ('ofl/firasansextracondensed/FiraSansExtraCondensed-ExtraBold.ttf', None),
    'GFS Didot': ('ofl/gfsdidot/GFSDidot-Regular.ttf', None),
    'Manrope ExtraBold': ('ofl/manrope/Manrope%5Bwght%5D.ttf', {'wght': 800}),
    'Manrope Medium': ('ofl/manrope/Manrope%5Bwght%5D.ttf', {'wght': 500}),
    'Noto Serif Display SemiBold': ('ofl/notoserifdisplay/NotoSerifDisplay%5Bwdth,wght%5D.ttf', {'wght': 600, 'wdth': 100}),
}


def cmd_fonts(a):
    """Install the brand fonts into ~/.fonts (once per session)."""
    dest = os.path.expanduser('~/.fonts')
    os.makedirs(dest, exist_ok=True)
    for fam, (path, axes) in FONTS.items():
        out = os.path.join(dest, fam.replace(' ', '') + '.ttf')
        if os.path.exists(out):
            continue
        tmp = out + '.src'
        if not os.path.exists(tmp):
            subprocess.run(['curl', '-s', '-L', '-m', '60', '-o', tmp,
                            'https://raw.githubusercontent.com/google/fonts/main/' + path], check=True)
        if axes is None:
            shutil.copy(tmp, out)
        else:
            try:
                from fontTools.ttLib import TTFont
                from fontTools.varLib import instancer
            except ImportError:
                subprocess.run([sys.executable, '-m', 'pip', 'install', '-q', '--break-system-packages', 'fonttools'])
                from fontTools.ttLib import TTFont
                from fontTools.varLib import instancer
            f = instancer.instantiateVariableFont(TTFont(tmp), axes)
            nm = f['name']
            for rid in (1, 2, 3, 4, 6, 16, 17):
                nm.removeNames(nameID=rid)
            for rid, val in ((1, fam), (2, 'Regular'), (3, fam + ';beatreel'), (4, fam), (6, fam.replace(' ', '') + '-Regular')):
                nm.setName(val, rid, 3, 1, 0x409)
            f['OS/2'].usWeightClass = 400
            f['OS/2'].fsSelection = (f['OS/2'].fsSelection & ~0b1100001) | 0b1000000
            f.save(out)
    for f in os.listdir(dest):
        if f.endswith('.src'):
            os.remove(os.path.join(dest, f))
    subprocess.run(['fc-cache', '-f'], capture_output=True)
    for fam in FONTS:
        print(f"  {fam}: {font_file(fam)}")


def cmd_logo(a):
    """Clean a logo for video: key out a flat background (navy, white, black or #hex), crop to the artwork."""
    from PIL import Image
    im = Image.open(a.src)
    if a.key == 'none':
        out = im.convert('RGBA')
    else:
        rgb = np.array(im.convert('RGB')).astype(np.float32)
        if a.key.startswith('#'):
            bgc = np.array(hex_rgb(a.key), np.float32)
        else:  # sample the corners
            c = np.concatenate([rgb[:8, :8].reshape(-1, 3), rgb[-8:, -8:].reshape(-1, 3)])
            bgc = np.median(c, 0)
        dist = np.sqrt(((rgb - bgc) ** 2).sum(2))
        al = np.clip((dist - 10) / 110, 0, 1)
        col = np.clip((rgb - bgc * (1 - al[..., None])) / np.maximum(al[..., None], 1e-3), 0, 255)
        out = Image.fromarray(np.dstack([col, al * 255]).astype(np.uint8), 'RGBA')
    al = np.array(out)[..., 3]
    ys, xs = np.where(al > 8)
    if len(xs):
        out = out.crop((max(0, xs.min() - 6), max(0, ys.min() - 6), xs.max() + 6, ys.max() + 6))
    out.thumbnail((2400, 2400))
    out.save(a.out)
    print(f"logo -> {a.out} {out.size}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest='cmd', required=True)
    p = sp.add_parser('footage')
    p.add_argument('clips', nargs='+')
    p.add_argument('--out', default='analysis')
    p = sp.add_parser('music')
    p.add_argument('track')
    p.add_argument('--target', type=float, default=20)
    p.add_argument('--bpm', type=float)
    p.add_argument('--start', type=float, help='extra window starting at this second (snapped to a downbeat)')
    p.add_argument('--shift', type=float, default=0.0, help='move the beat grid by this many beats (0.5 if cuts feel off-beat)')
    p.add_argument('--out', default='music.json')
    p = sp.add_parser('plan')
    p.add_argument('--footage', required=True)
    p.add_argument('--music', required=True)
    p.add_argument('--window', type=int, default=0)
    p.add_argument('--pace', choices=['calm', 'normal', 'hype'], default='normal')
    p.add_argument('--look', choices=list(LOOKS), help='default: the brand look, else clean')
    p.add_argument('--size', default='1080x1920')
    p.add_argument('--brand')
    p.add_argument('--card', action='store_true', help='end card over the last 2 bars')
    p.add_argument('--card-title')
    p.add_argument('--card-sub')
    p.add_argument('--output', default='reel.mp4')
    p.add_argument('--out', default='plan.json')
    p = sp.add_parser('render')
    p.add_argument('plan')
    p.add_argument('--scale', default='1')
    p.add_argument('--out')
    p.add_argument('--crf', type=int, default=18)
    p.add_argument('--preset', default='veryfast')
    p = sp.add_parser('check')
    p.add_argument('video')
    p.add_argument('--plan')
    p = sp.add_parser('cover')
    p.add_argument('video')
    p.add_argument('--t', type=float, default=0.0)
    p.add_argument('--title')
    p.add_argument('--pos', default='middle')
    p.add_argument('--size', default='1080x1920')
    p.add_argument('--brand')
    p.add_argument('--out')
    p = sp.add_parser('fonts')
    p = sp.add_parser('logo')
    p.add_argument('src')
    p.add_argument('--key', default='auto', help='auto (corner colour), #hex, or none')
    p.add_argument('--out', required=True)
    a = ap.parse_args()
    {'footage': cmd_footage, 'music': cmd_music, 'plan': cmd_plan, 'render': cmd_render, 'check': cmd_check,
     'cover': cmd_cover, 'fonts': cmd_fonts, 'logo': cmd_logo}[a.cmd](a)


if __name__ == '__main__':
    main()
