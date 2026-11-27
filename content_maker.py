"""توليد الفيديو والنصوص المرافقة حسب نوع المحتوى المختار للموعد، بدون تعديل السكربتات الأصلية."""
import json
import random
import re
import shutil
from pathlib import Path

import adhkar
import make_video as mv
from settings import READY_DIR, ROOT

DUA_KEYWORDS = ("دعاء", "أدعية", "الاستغفار", "الكرب", "الهم", "الحزن", "الدين", "المريض", "صلاة الاستخارة", "قنوت")


def parse_meta_txt(txt_path: Path, fallback_stem: str = "", channel: str = "القرآن الكريم") -> dict:
    """يستخرج عنوان ووصف يوتيوب + وصف تيكتوك/إنستغرام من ملف .txt المرافق للفيديو."""
    if not txt_path.exists():
        clean_name = fallback_stem.replace("_", " ").strip() or "تلاوة وذكر"
        short = (f"{clean_name} 🤍\n"
                 "تابعنا لآيات وأذكار كل يوم 🌙 ولا تنسونا من دعائكم 🤲\n\n"
                 "#قرآن #ذكر #دعاء #راحة_نفسية #اسلام #shorts")
        return {
            "yt_title": f"{clean_name} | {channel} #Shorts"[:100],
            "yt_desc": short,
            "short_caption": short,
        }

    raw = txt_path.read_text(encoding="utf-8").strip()
    if "════════ تيكتوك" in raw or "════════ يوتيوب" in raw:
        parts = re.split(r"═+\s*تيكتوك[^\n]*\n", raw, maxsplit=1)
        yt_part = parts[0]
        short_part = parts[1].strip() if len(parts) > 1 else ""

        m_title = re.search(r"العنوان:\s*\n(.+)", yt_part)
        yt_title = m_title.group(1).strip() if m_title else fallback_stem
        yt_desc = yt_part.split("الوصف:\n", 1)[1].strip() if "الوصف:\n" in yt_part else yt_part.strip()
        if "#Shorts" not in yt_title and "#shorts" not in yt_title.lower() and len(yt_title) <= 91:
            yt_title = f"{yt_title} #Shorts"
        if not short_part:
            short_part = f"{yt_title}\n\n{yt_desc[:400]}"
        return {
            "yt_title": yt_title[:100],
            "yt_desc": yt_desc[:4900],
            "short_caption": short_part[:2100],
        }

    # ملف نصي بسيط يحطه المستخدم مع فيديو جاهز بمجلد ready_videos
    lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
    first_line = lines[0] if lines else (fallback_stem or "مقطع إسلامي")
    yt_title = first_line if "#shorts" in first_line.lower() else f"{first_line[:90]} #Shorts"
    return {
        "yt_title": yt_title[:100],
        "yt_desc": raw[:4900],
        "short_caption": raw[:2100],
    }


def write_adhkar_meta(video_path: Path, dhikr_id: int, handle: str, channel: str) -> Path:
    """يكتب ملف .txt بجانب فيديو الذكر/الدعاء بنفس تنسيق make_video.py الدقيق."""
    rows = adhkar.load()
    d = next((x for x in rows if x["id"] == dhikr_id), None)
    chapter = d["chapter"] if d else "أذكار وأدعية المسلم"
    text_body, note = adhkar.clean(d) if d else ("", "")
    snippet = text_body[:65] + ("…" if len(text_body) > 65 else "")
    ch_tag = re.sub(r"[^\w\u0600-\u06FF]+", "_", chapter).strip("_")

    yt_title = f"{chapter} | حصن المسلم 🤍 #Shorts"
    if len(yt_title) > 100:
        yt_title = f"{chapter[:78]} 🤍 #Shorts"

    footer = (f"قناة {channel}: قرآن، أذكار، وأدعية صحيحة من المصادر الموثوقة.\n"
              "🔔 اشترك في القناة وفعّل الجرس ليصلك كل جديد\n"
              "📤 شارك المقطع، فالدال على الخير كفاعله\n"
              f"🤲 لا تنسونا من صالح دعائكم\n\nTikTok: {handle}")

    yt_desc = (f"{chapter}\n\n"
               f"«{text_body}»\n"
               + (f"({note})\n\n" if note else "\n")
               + "📖 المصدر: كتاب حصن المسلم من أذكار الكتاب والسنة\n\n"
               + footer
               + f"\n\n#ذكر #دعاء #حصن_المسلم #{ch_tag} #أذكار #اسلام #Shorts")

    short_caption = (f"{chapter} 🤍\n"
                     f"«{snippet}»\n"
                     "تابعنا لآيات وأذكار وأدعية كل يوم 🌙 ولا تنسونا من دعائكم 🤲\n\n"
                     f"#ذكر #دعاء #حصن_المسلم #{ch_tag} #راحة_نفسية #اسلام")

    txt = ("════════ يوتيوب ════════\n"
           f"العنوان:\n{yt_title}\n\nالوصف:\n{yt_desc}\n\n"
           "════════ تيكتوك / إنستا / فيسبوك ════════\n"
           f"{short_caption}\n")
    txt_path = video_path.with_suffix(".txt")
    txt_path.write_text(txt, encoding="utf-8")
    return txt_path


def pick_dua_only(log=print) -> int:
    done = {e[1] for e in mv.history() if isinstance(e, list) and len(e) >= 2 and e[0] == "dhikr"}
    all_items = [d for d in adhkar.load(log) if adhkar.usable(d) and d["id"] not in done]
    duas = [d for d in all_items if any(k in d["chapter"] or k in d["text"] for k in DUA_KEYWORDS)]
    pool = duas or all_items
    if not pool:
        raise ValueError("خلصت كل الأدعية والأذكار المتاحة! ما في شي جديد.")
    return random.choice(pool)["id"]


def take_ready_video(log=print):
    """يفحص مجلد ready_videos؛ إذا لقي ملف .mp4 جاهز بينقله لمجلد output/ready مع ملفه الـ.txt."""
    READY_DIR.mkdir(parents=True, exist_ok=True)
    mp4s = sorted(READY_DIR.glob("*.mp4"), key=lambda p: p.stat().st_mtime)
    if not mp4s:
        return None
    src_vid = mp4s[0]
    src_txt = src_vid.with_suffix(".txt")
    dest_dir = mv.OUT / "ready"
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest_vid = dest_dir / src_vid.name
    if dest_vid.exists():
        import time
        dest_vid = dest_dir / f"{src_vid.stem}_{int(time.time())}.mp4"
    shutil.move(str(src_vid), str(dest_vid))
    if src_txt.exists():
        shutil.move(str(src_txt), str(dest_vid.with_suffix(".txt")))
    log(f"✓ تم سحب فيديو جاهز من ready_videos: {dest_vid.name}")
    return dest_vid


def generate_for_slot(content_type: str, cfg: dict, log=print) -> tuple[Path, dict]:
    """يولّد الفيديو حسب نوع المحتوى ويرجّع (مسار_الفيديو, قاموس_النصوص)."""
    reciter = cfg.get("reciter", "alafasy")
    if reciter == "random" or reciter not in mv.RECITERS:
        reciter = random.choice(list(mv.RECITERS.keys()))
    ayah_mode = cfg.get("audio_mode", "continuous") == "ayah"
    handle = cfg.get("handle", "@your_account")
    channel = cfg.get("channel", "القرآن الكريم")

    video_path = None

    if content_type in ("ready_or_adhkar", "ready_only"):
        video_path = take_ready_video(log)
        if video_path is None and content_type == "ready_only":
            raise RuntimeError("مجلد ready_videos فاضي حالياً وما فيه أي فيديو .mp4 جاهز للنشر.")
        if video_path is None:
            content_type = "adhkar_or_dua"

    if video_path is None:
        if content_type == "quran_random":
            s, a, b = mv.pick_random(log)
            log(f"📖 تم اختيار سورة رقم {s} (الآيات {a}–{b}) بصوت {mv.RECITERS[reciter][1]}")
            video_path = mv.make(s, a, b, reciter=reciter, handle=handle, channel=channel, log=log, ayah=ayah_mode)
        elif content_type == "adhkar_morning_evening":
            did = adhkar.pick(adhkar.MORNING_EVENING, log)
            log(f"🌅 تم اختيار ذكر رقم {did} من أذكار الصباح والمساء")
            video_path = adhkar.make(did, handle=handle, channel=channel, log=log)
            write_adhkar_meta(video_path, did, handle, channel)
        elif content_type == "dua_only":
            did = pick_dua_only(log)
            log(f"🤲 تم اختيار دعاء رقم {did} من حصن المسلم")
            video_path = adhkar.make(did, handle=handle, channel=channel, log=log)
            write_adhkar_meta(video_path, did, handle, channel)
        else:  # adhkar_or_dua
            did = adhkar.pick(None, log)
            log(f"🤲 تم اختيار ذكر/دعاء رقم {did} من حصن المسلم")
            video_path = adhkar.make(did, handle=handle, channel=channel, log=log)
            write_adhkar_meta(video_path, did, handle, channel)

    meta = parse_meta_txt(video_path.with_suffix(".txt"), fallback_stem=video_path.stem)
    return video_path, meta
