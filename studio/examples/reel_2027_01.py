"""Reels Παρασκευής Ιανουαρίου 2027 (15:00): NDT 8, 15, 22, 29/1 · AMAZE 22/1 (outro 1) και 29/1 (outro 2).
Τρέχει από το studio/:  python3 examples/reel_2027_01.py <φάκελος με τα clips> [r1|r2|r3|r4|a1|a2|all]
Μουσική ΜΟΝΟ από το music_library.json (cache εκτός repo), κοψίματα στα beats, -14 LUFS, 1080x1920 H.264/AAC.
Ήρεμο στυλ: σκληρά κοψίματα στο beat + απαλό push-in, χωρίς εφέ κάμερας. Τα clips iPhone HLG γίνονται tone-map σε SDR.
Τα clips δεν έχουν «ΗΧΟΣ» στο όνομα → μόνο μουσική. Τα αρχεία στο φάκελο έχουν όνομα <όνομα στο Drive>__<6 πρώτα του id>."""
import json, os, sys, subprocess, warnings
from pathlib import Path
import numpy as np, librosa
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from playwright.sync_api import sync_playwright
from engine import FONTS, NDT_CSS, AM_CSS, img, e
import story_video

warnings.filterwarnings('ignore')
HERE = Path(__file__).resolve().parent.parent
W, H, FPS = 1080, 1920, 30
V = Path(sys.argv[1]) if len(sys.argv) > 1 else Path('clips')
TMP = HERE / 'out' / 'reel_tmp_2027_01'; TMP.mkdir(parents=True, exist_ok=True)
OUTD = HERE / 'out' / '2027-01'
SHADOW = "text-shadow:0 4px 24px rgba(0,0,0,.55)"
ENC = ['-c:v', 'libx264', '-preset', 'veryfast', '-crf', '20', '-pix_fmt', 'yuv420p', '-r', str(FPS)]
LIB = {t['id']: t for t in json.load(open(HERE / 'music_library.json'))['tracks']}
OUTRO_1 = HERE / 'logos' / 'amaze_outro_1080x1920.mp4'
OUTRO_2 = HERE / 'logos' / 'amaze_outro2_1080x1920.mp4'
HLG = "zscale=tin=arib-std-b67:min=bt2020nc:pin=bt2020:t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,tonemap=tonemap=hable:desat=0,zscale=t=bt709:m=bt709:r=tv,format=yuv420p,"

def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode: raise SystemExit(r.stderr[-2000:])

def clip(prefix):
    m = sorted(p for p in V.iterdir() if p.name.startswith(prefix + '__') or p.name.startswith(prefix + '-'))
    if not m: raise SystemExit(f'λείπει το clip {prefix}')
    return m[0]

def is_hlg(path):
    r = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=color_transfer',
                        '-of', 'csv=p=0', str(path)], capture_output=True, text=True).stdout.strip()
    return r == 'arib-std-b67'

def page(css, inner, transparent=True):
    css = css % dict(w=W, h=H, pos='center')
    if transparent: css += 'body{background:transparent!important}'
    return f"<!doctype html><html lang='el'><head><meta charset='utf-8'><style>{FONTS}{css}</style></head><body>{inner}</body></html>"

def render(docs):
    with sync_playwright() as p:
        b = p.chromium.launch(); pg = b.new_page(viewport={'width': W, 'height': H})
        for name, doc, transparent in docs:
            hp = TMP / (name + '.html'); hp.write_text(doc, encoding='utf-8')
            pg.goto(f'file://{hp}'); pg.evaluate('document.fonts.ready'); pg.wait_for_timeout(200)
            pg.screenshot(path=str(TMP / name), omit_background=transparent, type='png' if name.endswith('.png') else 'jpeg',
                          **({} if name.endswith('.png') else {'quality': 93}))
        b.close()

def vbase(src):
    pre = HLG if is_hlg(src) else ''
    return (f"[0]{pre}scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1,fps={FPS},"
            f"tpad=stop_mode=clone:stop_duration=3,eq=saturation=1.06:contrast=1.03")

def frame(prefix, t, name):
    """Καρέ του clip (με tone-map αν είναι HLG) για εξώφυλλο."""
    src = clip(prefix)
    run(['ffmpeg', '-y', '-v', 'error', '-ss', str(t), '-i', str(src), '-filter_complex', vbase(src), '-frames:v', '1',
         '-q:v', '2', str(TMP / name)])
    return f"file://{TMP / name}"

def video_seg(name, prefix, start, dur, ov=None, push=0.04):
    """Clip από start για dur δευτ., με απαλό push-in (το ρυθμό τον δίνουν τα κοψίματα, όχι η κάμερα)."""
    src = clip(prefix); n = max(1, int(round(dur * FPS)))
    base = vbase(src) + (f",scale={2*W}:{2*H},zoompan=z='1+{push}*on/{n}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
                         f":d=1:s={W}x{H}:fps={FPS},setsar=1")
    ins = ['-ss', str(start), '-t', f'{dur + 0.5:.3f}', '-i', str(src)]
    if ov:
        fc = base + "[v];[1]format=rgba,fade=in:st=0.1:d=0.35:alpha=1[o];[v][o]overlay=0:0:shortest=1"
        ins += ['-loop', '1', '-t', f'{dur + 0.5:.3f}', '-i', str(TMP / ov)]
    else:
        fc = base
    run(['ffmpeg', '-y', '-v', 'error', *ins, '-filter_complex', fc, '-t', f'{dur:.3f}', *ENC, '-an', str(TMP / name)])

def still_seg(name, image, dur):
    run(['ffmpeg', '-y', '-v', 'error', '-loop', '1', '-i', str(TMP / image), '-vf', f'scale={W}:{H},setsar=1,fade=in:st=0:d=0.25',
         '-t', f'{dur:.3f}', *ENC, '-an', str(TMP / name)])

def outro_seg(name, src):
    run(['ffmpeg', '-y', '-v', 'error', '-i', str(src), '-vf', f'scale={W}:{H},setsar=1,fps={FPS}', *ENC, '-an', str(TMP / name)])
    return float(subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', str(TMP / name)],
                                capture_output=True, text=True).stdout)

def music_start_and_beats(tid, length):
    t, mp3 = story_video.track(tid)
    st = max(0.0, min(float(t['best_start']) - 4, float(t.get('dur', 9999)) - length - 6))
    y, sr = librosa.load(mp3, sr=22050, offset=st, duration=length + 8)
    _, bt = librosa.beat.beat_track(y=y, sr=sr, units='time')
    bt = bt[bt >= 2.0] if (bt >= 2.0).sum() > 8 else bt
    return mp3, st + float(bt[0]), [float(b - bt[0]) for b in bt]

def snap(durs, beats, min_len=1.2):
    out, prev = [], 0.0
    for d in durs:
        target = prev + d
        cands = [b for b in beats if b >= prev + min_len]
        cut = min(cands, key=lambda b: abs(b - target)) if cands else target
        out.append(round(cut - prev, 3)); prev = cut
    return out

def assemble(prefix, segs, mp3, t0, out, fade_out=2.0):
    total = sum(d for _, d in segs)
    lst = TMP / f'{prefix}_list.txt'
    lst.write_text(''.join(f"file '{TMP / n}'\n" for n, _ in segs))
    vid = TMP / f'{prefix}_video.mp4'
    run(['ffmpeg', '-y', '-v', 'error', '-f', 'concat', '-safe', '0', '-i', str(lst), '-c', 'copy', str(vid)])
    run(['ffmpeg', '-y', '-v', 'error', '-i', str(vid), '-ss', f'{t0:.3f}', '-i', str(mp3),
         '-filter_complex', f"[1:a]atrim=0:{total},asetpts=PTS-STARTPTS,apad=whole_dur={total},afade=t=in:st=0:d=0.25,afade=t=out:st={total-fade_out}:d={fade_out},loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[a]",
         '-map', '0:v', '-map', '[a]', '-c:v', 'copy', '-c:a', 'aac', '-b:a', '192k', '-ac', '2', '-t', f'{total:.3f}',
         '-movflags', '+faststart', str(out)])
    return total

# ---------------- NDT
def n_ov(tag, title, top=False):
    """Τίτλος πάνω στο πρώτο πλάνο· top=True όταν κάτω υπάρχει πρόσωπο."""
    if top:
        grad = "top:0;height:1000px;background:linear-gradient(0deg,rgba(13,13,15,0),rgba(13,13,15,.8))"
        box = "top:330px"
    else:
        grad = "bottom:0;height:900px;background:linear-gradient(180deg,rgba(13,13,15,0),rgba(13,13,15,.8))"
        box = "bottom:470px"
    return page(NDT_CSS, f"""
    <div style='position:absolute;left:0;right:0;{grad}'></div>
    <img class='logo' src='{img('ndt_logo_dark.png')}' style='top:150px;left:64px;height:130px'>
    <div style='position:absolute;left:72px;right:160px;{box}'>
      <div class='tag' style='font-size:40px;margin-bottom:18px;{SHADOW}'>{e(tag)}</div>
      <div class='h' style='font-size:140px;{SHADOW}'>{e(title)}</div>
      <div class='bar' style='margin-top:34px'></div>
    </div>""")

def n_end(q):
    return page(NDT_CSS, f"""<div style='position:absolute;inset:0;background:#FF6A00'></div>
  <div style='position:absolute;left:72px;right:120px;top:520px;color:#0D0D0F'>
    <div class='h' style='font-size:140px'>{e(q)}</div>
    <div style='width:90px;height:12px;background:#0D0D0F;margin:50px 0'></div>
    <div style='font-size:62px;font-weight:600'>Στείλε μας DM</div>
    <div style='font-size:46px;font-weight:500;margin-top:18px'>@newdjsteam</div>
  </div>
  <img class='logo' src='{img('ndt_logo_black.png')}' style='bottom:400px;left:72px;height:220px'>""", transparent=False)

def n_cover(bg, tag, title, pos='center 50%'):
    return page(NDT_CSS, f"""<div class='bg' style="background-image:url('{bg}');background-position:{pos}"></div>
  <div style='position:absolute;inset:0;background:linear-gradient(180deg,rgba(13,13,15,.25),rgba(13,13,15,.65) 40%,rgba(13,13,15,.65) 72%,rgba(13,13,15,.25))'></div>
  <img class='logo' src='{img('ndt_logo_dark.png')}' style='top:150px;left:64px;height:150px'>
  <div style='position:absolute;left:72px;right:72px;top:640px'>
    <div class='tag' style='font-size:40px;margin-bottom:22px'>{e(tag)}</div>
    <div class='h' style='font-size:160px;{SHADOW}'>{e(title)}</div>
    <div class='bar' style='margin-top:40px'></div>
  </div>""", transparent=False)

NDT_REELS = {
    # 8/1 street party, μέρα → νύχτα, στο ίδιο σημείο
    'r1': dict(date='2027-01-08', tid='ndt_06', tag='Street party', title='Από το μεσημέρι στα μεσάνυχτα',
               end='Ετοιμάζεις υπαίθριο event;', cover=('IMG_0632', 5.8), top=True,
               shots=[('IMG_0586', 13.2, 2.8), ('IMG_0593', 11.0, 2.2), ('IMG_0601', 0.3, 2.2), ('IMG_0605', 3.0, 2.2),
                      ('IMG_0614', 7.4, 2.2), ('IMG_1781', 6.6, 2.2), ('IMG_0632', 4.6, 2.4), ('IMG_0633', 4.0, 2.2),
                      ('IMG_0551', 6.0, 2.0)]),
    # 15/1 εταιρικό: η προετοιμασία πριν μπουν οι καλεσμένοι
    'r2': dict(date='2027-01-15', tid='ndt_18', tag='Εταιρικά events', title='Πριν μπει ο πρώτος καλεσμένος',
               end='Ετοιμάζεις εταιρικό event;', cover=('IMG_2670', 3.6),
               shots=[('6A0997A1', 8.6, 2.8), ('IMG_2712', 6.6, 2.0), ('8EC4544D', 14.2, 2.0), ('9ABF4E95', 7.9, 2.0),
                      ('IMG_0383', 1.4, 2.0), ('IMG_2671', 1.6, 2.0), ('IMG_0553', 3.4, 2.0), ('9ABF4E95', 18.4, 2.0),
                      ('IMG_2670', 3.0, 2.2)]),
    # 22/1 live: από το soundcheck στη σκηνή
    'r3': dict(date='2027-01-22', tid='ndt_14', tag='Live μουσική', title='Από το soundcheck στη σκηνή',
               end='Έχεις live στο επόμενο event;', cover=('IMG_0177', 20.9),
               shots=[('IMG_0090', 14.0, 2.8), ('IMG_0414', 1.0, 2.0), ('IMG_0419', 0.6, 2.0), ('IMG_0995', 8.4, 2.2),
                      ('IMG_0093', 5.8, 2.2), ('IMG_0177', 14.0, 2.2), ('IMG_0184', 10.4, 2.2), ('IMG_0186', 21.6, 2.2),
                      ('IMG_0188', 11.8, 2.4)]),
    # 29/1 εταιρικό πάρτι: DJ, live μουσικοί, φως
    'r4': dict(date='2027-01-29', tid='ndt_05', tag='Εταιρικό πάρτι', title='Όταν ανάβουν τα φώτα',
               end='Πότε είναι το πάρτι της εταιρείας σου;', cover=('IMG_2677', 10.5),
               shots=[('IMG_2677', 9.6, 2.8), ('IMG_2271', 0.3, 2.0), ('IMG_2277', 2.0, 2.2), ('VID_20261212_231612', 10.4, 2.2),
                      ('IMG_1227', 1.6, 2.2), ('IMG_2677', 3.0, 2.2), ('IMG_2271', 4.4, 2.2), ('IMG_1227', 7.6, 2.2),
                      ('VID_20261212_231612', 1.0, 2.4)]),
}

def ndt(key):
    R = NDT_REELS[key]; p = key
    bg = frame(R['cover'][0], R['cover'][1], f'{p}_coverbg.jpg')
    render([(f'{p}_ov.png', n_ov(R['tag'], R['title'], R.get('top', False)), True), (f'{p}_end.jpg', n_end(R['end']), False),
            (f'{p}_cover.jpg', n_cover(bg, R['tag'], R['title']), False)])
    plan = [d for *_, d in R['shots']] + [2.6]
    mp3, t0, beats = music_start_and_beats(R['tid'], sum(plan) + 1)
    d = snap(plan, beats)
    segs = []
    for i, ((clipname, st, _), dur) in enumerate(zip(R['shots'], d)):
        video_seg(f'{p}_s{i}.mp4', clipname, st, dur, f'{p}_ov.png' if i == 0 else None)
        segs.append((f'{p}_s{i}.mp4', dur))
    still_seg(f'{p}_send.mp4', f'{p}_end.jpg', d[-1]); segs.append((f'{p}_send.mp4', d[-1]))
    out = OUTD / 'NDT' / f"{R['date']}_reel.mp4"
    total = assemble(p, segs, mp3, t0, out)
    os.replace(TMP / f'{p}_cover.jpg', OUTD / 'NDT' / f"{R['date']}_reel_cover.jpg")
    print('NDT', R['date'], round(total, 2), 's', LIB[R['tid']]['title'], 'start', round(t0, 2), d)

# ---------------- AMAZE
def a_ov(gr, en, kicker=None):
    return page(AM_CSS, f"""
    <div style='position:absolute;left:0;right:0;bottom:0;height:1050px;background:linear-gradient(180deg,rgba(20,26,46,0),rgba(20,26,46,.6) 35%,rgba(20,26,46,.9))'></div>
    <img src='{img('amaze_ls_white.png')}' style='position:absolute;left:50%;transform:translateX(-50%);top:200px;height:80px'>
    <div style='position:absolute;left:90px;right:90px;bottom:440px;text-align:center'>
      {f"<div class='k' style='margin-bottom:26px;font-size:30px;{SHADOW}'>{e(kicker)}</div>" if kicker else ''}
      <div class='gr' style='font-size:112px;{SHADOW}'>{e(gr)}</div>
      <div class='en' style='font-size:62px;margin-top:14px;{SHADOW}'>{e(en)}</div>
    </div>""")

def a_cover(bg, gr, en, kicker, pos='center 45%'):
    return page(AM_CSS, f"""<div class='bg' style="background-image:url('{bg}');background-position:{pos}"></div>
  <div class='shade'></div><div class='frame'></div>
  <img src='{img('amaze_ls_white.png')}' style='position:absolute;left:50%;transform:translateX(-50%);top:240px;height:80px'>
  <div style='position:absolute;left:90px;right:90px;bottom:420px;text-align:center'>
    <div class='k' style='margin-bottom:26px;font-size:30px'>{e(kicker)}</div>
    <div class='gr' style='font-size:118px'>{e(gr)}</div>
    <div class='en' style='font-size:62px;margin-top:16px'>{e(en)}</div>
  </div>""", transparent=False)

AM_REELS = {
    # 22/1 γάμος δίπλα στην πισίνα — outro 1 (το 29/12 είχε το outro 2)
    'a1': dict(date='2027-01-22', tid='amaze_16', outro=OUTRO_1, kicker='Wedding night',
               gr='Γάμος δίπλα στην πισίνα', en='A wedding by the pool', cover=('IMG_1670', 10.0),
               shots=[('IMG_1670', 8.8, 2.8), ('IMG_1671', 0.8, 2.0), ('IMG_1672', 9.4, 2.4), ('IMG_1677', 0.4, 2.2),
                      ('IMG_1686', 6.2, 2.2), ('IMG_1661', 10.4, 2.2), ('IMG_1664', 0.4, 2.2), ('IMG_1665', 2.8, 2.2),
                      ('IMG_1667', 1.8, 2.2), ('IMG_1694', 3.0, 2.2)]),
    # 29/1 από το «ναι» ως την πίστα — outro 2
    'a2': dict(date='2027-01-29', tid='amaze_03', outro=OUTRO_2, kicker='Our weddings',
               gr='Από το «ναι» ως την πίστα', en='From “I do” to the dance floor', cover=('IMG_1917', 8.9),
               shots=[('IMG_1917', 7.8, 2.8), ('IMG_1056', 12.6, 2.2), ('IMG_1906', 0.0, 1.6), ('IMG_1910', 3.4, 2.2),
                      ('IMG_1919', 2.8, 2.2), ('IMG_1987', 11.0, 2.0), ('IMG_1967', 1.4, 2.2), ('IMG_1919', 7.0, 2.4)]),
}

def amaze(key):
    R = AM_REELS[key]; p = key
    bg = frame(R['cover'][0], R['cover'][1], f'{p}_coverbg.jpg')
    render([(f'{p}_ov.png', a_ov(R['gr'], R['en'], R['kicker']), True),
            (f'{p}_cover.jpg', a_cover(bg, R['gr'], R['en'], R['kicker']), False)])
    plan = [d for *_, d in R['shots']]
    od = outro_seg(f'{p}_outro.mp4', R['outro'])
    mp3, t0, beats = music_start_and_beats(R['tid'], sum(plan) + od + 1)
    d = snap(plan, beats)
    segs = []
    for i, ((clipname, st, _), dur) in enumerate(zip(R['shots'], d)):
        video_seg(f'{p}_s{i}.mp4', clipname, st, dur, f'{p}_ov.png' if i == 0 else None)
        segs.append((f'{p}_s{i}.mp4', dur))
    segs.append((f'{p}_outro.mp4', od))
    out = OUTD / 'AMAZE' / f"{R['date']}_reel.mp4"
    total = assemble(p, segs, mp3, t0, out, fade_out=2.4)
    os.replace(TMP / f'{p}_cover.jpg', OUTD / 'AMAZE' / f"{R['date']}_reel_cover.jpg")
    print('AMAZE', R['date'], round(total, 2), 's', LIB[R['tid']]['title'], 'start', round(t0, 2), d, '+ outro', round(od, 2))

if __name__ == '__main__':
    which = sys.argv[2] if len(sys.argv) > 2 else 'all'
    for k in NDT_REELS:
        if which in (k, 'all', 'ndt'): ndt(k)
    for k in AM_REELS:
        if which in (k, 'all', 'amaze'): amaze(k)
