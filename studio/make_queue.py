"""Build queue.json entries for a rendered week and copy media into the repo working tree."""
import json, glob, os, shutil, sys
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
ATH = ZoneInfo('Europe/Athens')
REPO_RAW = 'https://raw.githubusercontent.com/malamaspe/social-media-assets/main/'
TIMES = {'NDT': ('20:00', '20:05'), 'AMAZE': ('21:00', '21:05')}
# Reels του SMM ("source": "smm"): ΠΑΝΤΑ Παρασκευή 15:00 και στα δύο brands (απόφαση Πέτρου 21/11).
# Από 17/12: και δικό μας reel Παρασκευής (όταν ο SMM δεν έχει βίντεο για εκείνο το brand) βγαίνει 15:00.
# Παίρνουν τη θέση του post της ημέρας του brand· το story της ημέρας μένει στις :05 του κανονικού ωραρίου.
SMM_TIME = '15:00'
# Ώρες κοινού (απόφαση Πέτρου 26/11): αν υπάρχει <week_dir>/times.json (από το studio/audience_times.py, με βάση την
# καρτέλα «Ώρες κοινού» του Sheet), το post μπαίνει στην καλύτερη ώρα του brand για εκείνη τη μέρα της εβδομάδας και
# το story 5′ μετά. Ό,τι λείπει → TIMES. Τα reels του SMM μένουν πάντα 15:00.
STORY_AFTER_MIN = 5

def load_times(week_dir):
    p = f'{week_dir}/times.json'
    if not os.path.exists(p):
        return {}
    t = json.load(open(p))
    for brand, days in t.items():
        for k, v in days.items():
            h, m = map(int, v.split(':'))
            assert k in '1234567' and len(k) == 1 and 8 <= h <= 23 and 0 <= m < 60, f'times.json: {brand} {k}={v}'
    return t

def times_for(times, brand, d):
    """(ώρα post, ώρα story) για brand και ημέρα YYYY-MM-DD."""
    t = (times.get(brand) or {}).get(str(date.fromisoformat(d).isoweekday()))
    if not t:
        return TIMES[brand]
    s = (datetime.strptime(t, '%H:%M') + timedelta(minutes=STORY_AFTER_MIN)).strftime('%H:%M')
    return t, s
# Προαιρετικά κείμενα για YouTube Shorts / TikTok ανά reel, στο captions.json με κλειδί '<BRAND>|<YYYY-MM-DD>|reel'.
# Το Apps Script τα γράφει σε .txt δίπλα στο mp4, στον φάκελο Drive «ΥΛΙΚΟ SOCIAL MEDIA/REELS».
REEL_META = ('title', 'yt_title', 'yt_description', 'tiktok_caption', 'yt_tags', 'source')
# source: "smm" για reel του social media manager (studio/smm_reel.py)· "story": false αν είναι πάνω από 60″.
# yt_tags: ετικέτες για το πεδίο «Ετικέτες» (Tags) του YouTube Studio, ΟΧΙ για την περιγραφή
# (πολλές λέξεις-κλειδιά στην περιγραφή = spam κατά τους κανόνες του YouTube).
# Όριο YouTube: 500 χαρακτήρες συνολικά· μετράνε τα κόμματα και +2 για κάθε ετικέτα με κενό.
YT_TAGS_MAX = 500

def yt_tags_len(tags):
    return sum(len(t) + (2 if ' ' in t else 0) for t in tags) + max(len(tags) - 1, 0)

def clean_tags(v, where):
    tags = [t.strip() for t in (v if isinstance(v, list) else str(v).split(',')) if t.strip()]
    seen, out = set(), []
    for t in tags:
        if t.lower() not in seen:
            seen.add(t.lower()); out.append(t)
    n = yt_tags_len(out)
    assert n <= YT_TAGS_MAX, f'{where}: yt_tags {n} χαρακτήρες (όριο YouTube {YT_TAGS_MAX})'
    return ', '.join(out)

def at(d, hm):
    """Ώρα Αθήνας με τη σωστή μετατόπιση (χειμερινή/θερινή ώρα)."""
    return datetime.fromisoformat(f'{d}T{hm}:00').replace(tzinfo=ATH).isoformat()

def clean_people(v, where, n_slides):
    """Tags σε posts μόνο σε όσους φαίνονται: captions.json '<BRAND>|<YYYY-MM-DD>|people' =
    [{"name": "Κώστας", "slide": 0, "x": 0.6, "y": 0.3}, ...]. Μόνο μικρά ονόματα (τα usernames είναι
    στο CREW_MAP του Apps Script, όχι στο δημόσιο repo). slide: 0 = πρώτη εικόνα· x/y 0–1 πάνω στο άτομο."""
    assert isinstance(v, list), f'{where}: people πρέπει να είναι λίστα'
    out = []
    for p in v:
        assert isinstance(p, dict) and str(p.get('name', '')).strip(), f'{where}: λείπει name σε {p}'
        assert '@' not in p['name'] and '.' not in p['name'] and '_' not in p['name'], f'{where}: μόνο μικρό όνομα, όχι username ({p["name"]})'
        s = int(p.get('slide', 0)); assert 0 <= s < n_slides, f'{where}: slide {s} εκτός ορίων (0–{n_slides - 1})'
        q = {'name': p['name'].strip(), 'slide': s}
        for k in ('x', 'y'):
            if k in p:
                val = float(p[k]); assert 0 <= val <= 1, f'{where}: {k}={val} εκτός 0–1'; q[k] = round(val, 3)
        out.append(q)
    return out

def build(week_dir, repo_dir, month_folder, skip_reels=False):
    """month_folder: e.g. 2026-11, or 'auto' to use each day's own month."""
    caps = json.load(open(f'{week_dir}/captions.json'))
    times = load_times(week_dir)
    items = []
    for brand in ['NDT', 'AMAZE']:
        files = glob.glob(f'{week_dir}/{brand}/*.jpg') + glob.glob(f'{week_dir}/{brand}/*.mp4')
        days = sorted({os.path.basename(f)[:10] for f in files})
        for d in days:
            month = d[:7] if month_folder == 'auto' else month_folder
            dst = f'{repo_dir}/media/{month}/{brand}'
            os.makedirs(dst, exist_ok=True)
            url = lambda f: f'{REPO_RAW}media/{month}/{brand}/{os.path.basename(f)}'
            tp, ts = times_for(times, brand, d)
            reel = f'{week_dir}/{brand}/{d}_reel.mp4'
            posts = sorted(glob.glob(f'{week_dir}/{brand}/{d}_post_*.jpg'))
            stories = sorted(glob.glob(f'{week_dir}/{brand}/{d}_story_*.jpg'))
            if os.path.exists(reel) and skip_reels:
                pass  # το reel μπαίνει αργότερα (π.χ. περιμένει μουσική)
            elif os.path.exists(reel):
                shutil.copy(reel, dst)
                meta = caps.get(f'{brand}|{d}|reel') or {}
                # 17/12: κάθε reel Παρασκευής βγαίνει 15:00 — του SMM ή δικό μας όταν ο SMM δεν έχει βίντεο (απόφαση Πέτρου)
                t_reel = SMM_TIME if (meta.get('source') == 'smm' or date.fromisoformat(d).weekday() == 4) else tp
                # 18/12: ΟΧΙ trial reels (απόφαση Πέτρου) — όλα κανονικά, και στους followers
                it = {'id': f'{brand}-{d}-post', 'account': brand, 'type': 'REEL', 'publish_at': at(d, t_reel),
                      'video': url(reel), 'caption': caps[f'{brand}|{d}'], 'trial': False}
                it.update({k: meta[k] for k in REEL_META if meta.get(k)})
                if meta.get('story') is False:
                    it['story'] = False
                if it.get('yt_tags'):
                    it['yt_tags'] = clean_tags(it['yt_tags'], f'{brand}|{d}|reel')
                if caps.get(f'{brand}|{d}|people'):
                    it['people'] = clean_people(caps[f'{brand}|{d}|people'], f'{brand}|{d}|people', 1)
                cover = f'{week_dir}/{brand}/{d}_reel_cover.jpg'
                if os.path.exists(cover):
                    shutil.copy(cover, dst); it['cover'] = url(cover)
                items.append(it)
                # 18/12: reel πάνω από 60″ → story από το reel_story.py (πρώτα 56″ + κάρτα), 15′ μετά το reel.
                # Τα reels έως 60″ τα βάζει σε story μόνο του το Apps Script (ίδιο id «-reelstory»).
                rs = f'{week_dir}/{brand}/{d}_reelstory.mp4'
                if os.path.exists(rs):
                    shutil.copy(rs, dst)
                    t_rs = (datetime.fromisoformat(it['publish_at']) + timedelta(minutes=15)).isoformat()
                    items.append({'id': f'{brand}-{d}-reelstory', 'account': brand, 'type': 'STORY', 'publish_at': t_rs,
                                  'video': url(rs), 'from_reel': it['id'],
                                  'caption': f"(story από το reel {it['id']}, πρώτα 56″ + κάρτα «ολόκληρο στο προφίλ»)"})
                    it['story'] = False
            elif posts:
                for p in posts:
                    shutil.copy(p, dst)
                items.append({'id': f'{brand}-{d}-post', 'account': brand, 'type': 'CAROUSEL' if len(posts) > 1 else 'IMAGE',
                              'publish_at': at(d, tp), 'images': [url(p) for p in posts], 'caption': caps[f'{brand}|{d}']})
                if caps.get(f'{brand}|{d}|people'):
                    items[-1]['people'] = clean_people(caps[f'{brand}|{d}|people'], f'{brand}|{d}|people', len(posts))
            for s in stories:
                shutil.copy(s, dst)
                it = {'id': f'{brand}-{d}-story', 'account': brand, 'type': 'STORY',
                      'publish_at': at(d, ts), 'images': [url(s)]}
                # Στατικό story με μουσική (απόφαση 20/11): το story_video.py φτιάχνει <ίδιο όνομα>.mp4 δίπλα στο jpg.
                # Το Apps Script δημοσιεύει το video αν υπάρχει· το jpg μένει για δοκιμές (dryRun, checkCrewTags).
                mp4 = s[:-4] + '.mp4'
                if os.path.exists(mp4):
                    shutil.copy(mp4, dst); it['video'] = url(mp4)
                    if caps.get(f'{brand}|{d}|story_music'):
                        it['music'] = caps[f'{brand}|{d}|story_music']
                items.append(it)
    return items

if __name__ == '__main__':
    week_dir, repo_dir, month = sys.argv[1], sys.argv[2], sys.argv[3]
    qpath = f'{repo_dir}/queue.json'
    q = json.load(open(qpath)) if os.path.exists(qpath) else {'version': 1, 'timezone': 'Europe/Athens', 'items': []}
    new = build(week_dir, repo_dir, month, skip_reels=len(sys.argv) > 4 and sys.argv[4] == 'noreels')
    ids = {i['id'] for i in new}
    q['items'] = [i for i in q['items'] if i['id'] not in ids] + new
    q['items'].sort(key=lambda i: i['publish_at'])
    json.dump(q, open(qpath, 'w'), ensure_ascii=False, indent=1)
    print(len(new), 'items added;', len(q['items']), 'total')
