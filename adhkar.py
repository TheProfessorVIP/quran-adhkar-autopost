"""فيديوهات الأذكار والأدعية من «حصن المسلم» (نص + صوت كل ذكر من hisnmuslim.com).

    py -3.11 adhkar.py            ← ذكر عشوائي ما انعمل قبل
    py -3.11 adhkar.py 77         ← ذكر محدد برقمه
"""
import json, random, re, sys, tempfile
from pathlib import Path

import requests

import make_video as mv

API = "https://www.hisnmuslim.com/api/ar/husn_ar.json"
DATA = mv.ROOT / "data" / "adhkar.json"  # برا الكاش: لما ينمسح الكاش ما بيرجع ينزل بأول فتحة للبرنامج
MORNING_EVENING = 27  # رقم باب «أذكار الصباح والمساء»


def load(log=print):
    """كل الأذكار: [{id, chapter_id, chapter, text, repeat, audio}] — بتنجاب مرة وحدة."""
    if not DATA.exists():
        DATA.parent.mkdir(exist_ok=True)
        chapters = json.loads(requests.get(API, timeout=60).content.decode("utf-8-sig"))["العربية"]
        rows = []
        for i, c in enumerate(chapters, 1):
            log(f"عم جيب الأذكار (مرة وحدة بس)... {i}/{len(chapters)}")
            url = c["TEXT"].replace("http://", "https://")
            for x in list(json.loads(requests.get(url, timeout=60).content.decode("utf-8-sig")).values())[0]:
                rows.append({"id": x["ID"], "chapter_id": c["ID"], "chapter": c["TITLE"].strip(),
                             "text": x["ARABIC_TEXT"], "repeat": int(x.get("REPEAT") or 1), "audio": x["AUDIO"]})
        DATA.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    return json.loads(DATA.read_text(encoding="utf-8"))


def times(n):
    return "" if n <= 1 else "مرتين" if n == 2 else f"{mv.ar_num(n)} مرات" if n <= 10 else f"{mv.ar_num(n)} مرة"


def clean(d):
    """يفصل نص الذكر عن الملاحظات: [..] و(..) بتصير سطر صغير تحت، والنص الأساسي بالنص."""
    t = d["text"]
    notes = [n.strip() for n in re.findall(r"\[([^\]]*)\]", t)]
    t = re.sub(r"\[[^\]]*\]", " ", t).strip()
    # نص الذكر بين (( )) أو ( ): منلاقي القوس اللي بيسكّره بالعدّ، والملاحظات اللي جوّاته
    # (مثل «ثلاثاً وثلاثين») بتضل بمكانها، واللي بعده بتنزل سطر تحت
    i = t.find("((") if "((" in t else (0 if t.startswith("(") else -1)
    if i >= 0:
        depth, j = 0, len(t)
        for k in range(i, len(t)):
            depth += {"(": 1, ")": -1}.get(t[k], 0)
            if depth == 0:
                j = k; break
        lead, after, t = t[:i].strip(" .،:-"), t[j + 1:], t[i + 1:j].strip()
        if t.startswith("(") and t.endswith(")"):
            t = t[1:-1].strip()
        if lead:  # مثل «قال النبي ﷺ:» أو «يقول:»
            t = f"{lead}: {t}"
        notes = re.findall(r"\(([^()]*)\)", after) + [re.sub(r"\([^()]*\)", " ", after).strip(" .،-")] + notes
    t = t.replace("*", " ۝ ")
    t = re.sub(r"\s+", " ", t).strip(" .،")
    t = re.sub(r"\s+([،.؛])", r"\1", t)
    notes = [n for n in notes if n]
    if d["repeat"] > 1 and not any("مر" in mv.skeleton(n) for n in notes):
        notes.append(times(d["repeat"]))
    return t, " — ".join(notes)


def usable(d):
    """بعض الأذكار تنسيقها بالمصدر ملخبط — منتركها بدل ما نعرضها غلط."""
    t, n = clean(d)
    bad = ("((", "))", "[", "]", "( )")
    # النص كامل بيضل على الشاشة طول الذكر (بلا تقسيم = ما في تخمين توقيت)، فالطويل كتير منتركه
    return (6 <= len(t) <= 460 and not t.startswith("(") and t.count("(") == t.count(")")
            and not any(b in t or b in n for b in bad))


def pick(chapter_id=None, log=print):
    done = {e[1] for e in mv.history() if e[0] == "dhikr"}
    fresh = [d for d in load(log) if d["id"] not in done and usable(d)
             and (chapter_id is None or d["chapter_id"] == chapter_id)]
    if not fresh:
        raise ValueError("خلصت كل الأذكار بهالقسم! ما في شي جديد")
    return random.choice(fresh)["id"]


def make(dhikr_id, handle="@your_account", channel="القرآن الكريم", log=print):
    d = next((x for x in load(log) if x["id"] == dhikr_id), None)
    if not d:
        raise ValueError(f"ما في ذكر رقمه {dhikr_id}")
    text, note = clean(d)
    log("عم جيب الصوت...")
    mp3 = mv.fetch(d["audio"].replace("http://", "https://"), mv.CACHE / f"dhikr_{dhikr_id}.mp3")
    with tempfile.TemporaryDirectory() as tmp:  # ملفات الشغل بتنمسح بعد التركيب
        work = Path(tmp)
        log("عم ارسم الذكر...")
        title = d["chapter"]
        frame = mv.frame_png(title, "من كتاب حصن المسلم", handle, channel, work,
                             title_size=80 if len(title) < 22 else 64 if len(title) < 34 else 50)
        slides, wavs, total = mv.build_slides([(text, mp3, None, note, None)], work, font="'Amiri',serif")
        out = mv.OUT / "adhkar" / f"dhikr{dhikr_id}.mp4"
        mv.compose(frame, slides, wavs, total, out, log)
    mv.remember(["dhikr", dhikr_id])
    log(f"تم ✓ {out.name}")
    return out


if __name__ == "__main__":
    try:
        make(int(sys.argv[1]) if len(sys.argv) > 1 else pick())
    except (ValueError, RuntimeError) as e:
        sys.exit(f"⚠ {e}")
