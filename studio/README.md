# Studio: παραγωγή αναρτήσεων NDT & Amaze DJs

Τα εργαλεία με τα οποία ο Claude φτιάχνει posts, stories και reels. Οι κανόνες, οι αποφάσεις και η κατάσταση βρίσκονται στο Project «Social Media» του claude.ai (`claude/instagram-production.md`). Διάβασέ το πριν από κάθε παραγωγή.

Το repo είναι **δημόσιο**: εδώ μπαίνουν μόνο κώδικας, γραμματοσειρές (μέσω npm) και λογότυπα. Φωτογραφίες και βίντεο ΔΕΝ ανεβαίνουν εδώ αυτούσια. Πηγή υλικού είναι πάντα ο φάκελος Drive «ΥΛΙΚΟ SOCIAL MEDIA». Τα IDs των αρχείων του Drive δεν γράφονται εδώ, γιατί ο φάκελος είναι κοινόχρηστος με σύνδεσμο.

## Στήσιμο σε καθαρή συνεδρία
```bash
cd studio
pip install playwright imagehash --break-system-packages && python3 -m playwright install chromium
(cd fonts && npm install)
mkdir -p assets && cp logos/*.png assets/
```
Το `engine.py` βρίσκει μόνο του τον φάκελό του (ή `IG_ROOT`).

## Ροή μιας εβδομάδας / ενός μήνα
1. Υλικό από το Drive (Drive connector για αναζήτηση, κατέβασμα από `drive.usercontent.google.com/download?id=…&export=download&confirm=t`) → επιλεγμένες φωτογραφίες/stills στο `assets/` με περιγραφικό όνομα (`ndt_…`, `amaze_…`). Δες το `used_assets.txt` για να μην επαναλαμβάνονται.
2. Script περιεχομένου (πρότυπο: `examples/week4.py`) → `python3 weekN.py` → `out/weekN/{NDT,AMAZE}/` + `captions.json`.
3. Reels (πρότυπο: `examples/reel_week4.py`): ffmpeg, 1080×1920, ~20″, μουσική ΜΟΝΟ χωρίς πνευματικά δικαιώματα, όχι Παρασκευή.
4. Προεπισκόπηση: `python3 build_preview.py out/weekN previewN "<τίτλος>" "<υπότιτλος>" notes.html` → artifact για έγκριση.
5. Μετά την έγκριση: `python3 make_queue.py out/weekN .. auto` (με `noreels` αν τα reels περιμένουν) → commit & push του repo → έλεγχος ότι τα raw URLs απαντούν 200.
6. Ενημέρωση Sheet (artifact «Instagram 60 ημέρες») και του `claude/instagram-production.md`.

## Διπλότυπες φωτογραφίες
`python3 dedupe_check.py <φάκελος με τα κατεβασμένα>` βρίσκει την ίδια φωτογραφία ανεβασμένη δύο φορές, μετονομασμένη ή ξανασυμπιεσμένη (WhatsApp, εξαγωγή Instagram), και όσες μοιάζουν με ήδη χρησιμοποιημένες (`used_assets.txt`, πεδίο `phash=`). Κάθε νέα γραμμή στο `used_assets.txt`: `<παρτίδα> <όνομα asset> phash=<hash της πηγής>`. Τα ακριβή διπλότυπα στο ίδιο το Drive τα καθαρίζει κάθε βράδυ το `dedupeMaterial` του Apps Script (publisher/Tidy.gs).

## Stories με μουσική (απόφαση 20/11)
Κάθε στατικό story γίνεται σύντομο βίντεο με μουσική από το `music_library.json`:
`python3 story_video.py out/<φάκελος>/<BRAND>/<ημ/νία>_story_01.jpg <track_id> out/<φάκελος>/<BRAND>/<ημ/νία>_story_01.mp4 [12|15]`
(12″, ή 15″ για stories με πολύ κείμενο / λίστες / κριτικές). Το mp4 μπαίνει δίπλα στο jpg με το ίδιο όνομα· το `make_queue.py` το βάζει στο `video` του story (το jpg μένει για δοκιμές). Προαιρετικά `captions.json` '<BRAND>|<ημ/νία>|story_music' = «Τίτλος — Καλλιτέχνης». Ταίριαξε κομμάτι με ύφος (NDT house/chill/corporate· Amaze romantic/cocktail για γάμους και κριτικές, party για πάρτι) και μην επαναλαμβάνεις το ίδιο σε κοντινές μέρες. Ο ήχος κατεβαίνει σε cache εκτός repo (`MUSIC_CACHE`, προεπιλογή /tmp/music_cache)· ποτέ mp3 στο repo.

## LinkedIn (απόφαση 21/11)
Posts για το προσωπικό προφίλ του Πέτρου, μόνο για την NDT (το εταιρικό κοινό είναι εκεί· η Amaze όχι). 3 την εβδομάδα, Τρίτη–Πέμπτη 08:45.
1. Γράψε `studio/linkedin/<ημ/νία πρώτου>.json`: λίστα `{"date", "time", "from": "<id post Instagram της ουράς>", "text"}` (πρότυπο: `studio/linkedin/2026-11-24.json`). Χωρίς `from` = μόνο κείμενο· `slides` για υποσύνολο εικόνων· reel → βίντεο.
2. `python3 linkedin_queue.py linkedin/<αρχείο>.json ..` → γράφει στο `linkedin.json` (ποτέ στο `queue.json`) → commit & push.
Κείμενα: πρώτο πρόσωπο (ο Πέτρος, Event Director της NDT), πληθυντικός ευγενείας, άγκιστρο στις 2 πρώτες γραμμές, σύντομες παράγραφοι, λίστες με αριθμούς ή →, CTA ΠΑΝΤΑ με email («στείλτε μας email…»), ΠΟΤΕ «στείλτε μου μήνυμα» (ο Πέτρος δεν παρακολουθεί τα εισερχόμενα του LinkedIn, 21/11), 3–5 hashtags στο τέλος, χωρίς links και χωρίς @ στο κείμενο. Το `linkedin_queue.py` βάζει μόνο του την υπογραφή πριν τα hashtags: email info@newdjsteam.gr και link της σελίδας https://www.linkedin.com/company/newdjsteam. Όχι αντιγραφή της λεζάντας Instagram: πρακτική γνώση για HR / marketing / γραμματείες / agencies, case studies με κριτικές ΑΥΤΟΥΣΙΕΣ. Ποτέ τιμές, προσφορές ή «τελευταίες ημερομηνίες» που δεν έχει πει ο Πέτρος. Όριο 3000 χαρακτήρες (στόχος < 1300).

## Reels του social media manager (απόφαση 21/11)
Ο SMM ανεβάζει τελικά reels στο Drive «ΥΛΙΚΟ SOCIAL MEDIA/ΝΕΑ REELS SMM/NDT» ή «…/AMAZE» (9:16, μουσική χωρίς πνευματικά δικαιώματα μέσα στο αρχείο). Από 17/12/2026 (απόφαση Πέτρου): ΚΑΘΕ Παρασκευή, κάθε brand παίρνει το επόμενο βίντεο του SMM που περιμένει (το παλιότερο πρώτα) — κάθε εβδομάδα όσο υπάρχουν, και τα δύο brands την ίδια Παρασκευή αν έχουν και τα δύο· στόχος τουλάχιστον ένα ανά brand κάθε 15 μέρες (αν δεν υπάρχει βίντεο, ο εβδομαδιαίος έλεγχος το λέει στον Πέτρο). Πριν (21/11–17/12) οι Παρασκευές ήταν εναλλάξ ανά brand. Το reel του SMM παίρνει τη θέση του post της ημέρας για εκείνο το brand και βγαίνει ΠΑΝΤΑ στις 15:00 (απόφαση Πέτρου 21/11· το make_queue.py βάζει μόνο του την ώρα για "source": "smm")· το story της ημέρας μένει στην κανονική του ώρα· σε γιορτή το story είναι η ευχή. Brand χωρίς βίντεο του SMM εκείνη την Παρασκευή (απόφαση Πέτρου 17/12): δικό μας reel ~20″ από τα clips του Drive, στις 15:00 (το make_queue.py βάζει 15:00 σε κάθε reel Παρασκευής), ώστε κάθε brand να έχει βίντεο κάθε εβδομάδα· αν δεν υπάρχουν καλά clips, κανονικό post. Σε γιορτινή Παρασκευή (25/12, 1/1) χωρίς reel του SMM: post-ευχή, όχι δικό μας reel. Αν αργότερα έρθει βίντεο του SMM για εκείνη την Παρασκευή, αντικαθιστά το δικό μας reel. Άλλες μέρες: δικά μας reels όπως πριν.
1. Κατέβασμα από το Drive → `python3 smm_reel.py <mp4> <NDT|AMAZE> .. <out> [--from ΗΗ] [--date ΗΗ]`: διαλέγει την επόμενη Παρασκευή χωρίς reel SMM αυτού του brand, ξανακωδικοποιεί μόνο αν χρειάζεται (H.264/AAC, 1080×1920, ≤45 MB, -14 LUFS) και βγάζει cover.
2. `captions.json` στο `<out>`: '<BRAND>|<ημ/νία>' = λεζάντα (γραμμένη από εμάς, με βάση το βίντεο και το .txt του SMM αν υπάρχει) και '<BRAND>|<ημ/νία>|reel' = {"source": "smm", title, yt_title, yt_description, tiktok_caption, yt_tags} (+ "story": false αν > 60″· τότε το smm_reel.py φτιάχνει και `<ημ/νία>_reelstory.mp4`).
3. Στην ουρά (χωρίς έγκριση, απόφαση 21/11 «α»· στο μηνιαίο πακέτο μαζί με την έγκρισή του): `python3 make_queue.py <out> .. auto` (αντικαθιστά το post <BRAND>-<ημ/νία>-post) → η γραμμή `used_assets_line` που τύπωσε το smm_reel.py στο `used_assets.txt` → commit & push. Η πηγή ΜΕΝΕΙ στο «ΝΕΑ REELS SMM» (απόφαση Πέτρου 1/12/2026: δεν μετακινούμε χρησιμοποιημένα αρχεία)· το smm_reel.py τη σταματά με «ΗΔΗ ΣΤΗΝ ΟΥΡΑ» (md5 στο `used_assets.txt`), οπότε δεν ξαναμπαίνει. Το ίδιο για φωτογραφίες (phash) και clips (`reelclip_<όνομα> md5=`): μένουν στον κύριο φάκελο, η σήμανση στο `used_assets.txt` αρκεί.
Το Apps Script κάνει τα υπόλοιπα όπως σε κάθε reel: Facebook, story 15′ μετά, αντίγραφο με κείμενα/ετικέτες στο «REELS» για YouTube/TikTok (τα προγραμματίζει ο SMM).

## Ώρες κοινού (απόφαση Πέτρου 26/11)
Το Apps Script γράφει κάθε μέρα στην καρτέλα «Ώρες κοινού» του Sheet «IG Publisher» την καλύτερη ώρα ανά brand και μέρα της εβδομάδας. Στο μηνιαίο πακέτο: Google Sheets connector → `get_values` στο «Ώρες κοινού»!A1:G15 → σώσε το αποτέλεσμα ως JSON → `python3 audience_times.py <values.json> <out_dir>/times.json`. Το `make_queue.py` και το `build_preview.py` διαβάζουν μόνα τους το `<out_dir>/times.json`: post στην ώρα της μέρας, story 5′ μετά· ό,τι λείπει → σταθερές ώρες (`TIMES`). Τα reels του SMM μένουν 15:00. Αν δεν υπάρχει η καρτέλα ή είναι κενή, συνέχισε χωρίς `times.json` και γράψε το στις σημειώσεις της προεπισκόπησης.

## Reels: κανονικά (όχι trial) και πάντα και σε story (απόφαση Πέτρου 18/12/2026)
- Όλα τα reels βγαίνουν ΚΑΝΟΝΙΚΑ, όχι trial reels: το make_queue.py γράφει `"trial": false` σε κάθε REEL (το Apps Script το σέβεται χωρίς αλλαγή κώδικα· η 16/11–18/12 ήταν trial).
- Κάθε reel βγαίνει και σε story, 15′ μετά. Έως 60″: το ίδιο βίντεο, αυτόματα από το Apps Script. Πάνω από 60″ (όριο story του API): `python3 reel_story.py <reel.mp4> <BRAND> <ημ/νία>_reelstory.mp4` → πρώτα 56″ + στα τελευταία 5″ κάρτα «Δες ολόκληρο το βίντεο στο προφίλ μας» (NDT πορτοκαλί/μαύρο, Amaze navy/χρυσό, δίγλωσσο)· το make_queue.py το βάζει ως STORY `<BRAND>-<ημ/νία>-reelstory` (και `"story": false` στο reel). Το smm_reel.py το φτιάχνει μόνο του.

