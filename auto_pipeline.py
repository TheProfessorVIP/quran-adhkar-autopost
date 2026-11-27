"""المحرك الرئيسي للتوليد والنشر التلقائي وإدارة مهام الجدولة اليومية في ويندوز.

أمثلة الاستخدام:
    py -3.11 auto_pipeline.py --login                         ← فتح المتصفح لتسجيل الدخول بالمنصات الـ3 (أول مرة)
    py -3.11 auto_pipeline.py --slot morning                  ← تشغيل نشرة الصباح (أو afternoon / evening)
    py -3.11 auto_pipeline.py --slot afternoon --dry          ← توليد الفيديو والنص فقط بدون رفع (للتجربة)
    py -3.11 auto_pipeline.py --retry                         ← إعادة محاولة المنصات التي فشلت بآخر فيديو فقط
    py -3.11 auto_pipeline.py --retry --platform instagram    ← إعادة نشر آخر فيديو على إنستغرام فقط (أو youtube / tiktok)
    py -3.11 auto_pipeline.py --video output/x.mp4 --platform youtube ← نشر فيديو محدد على منصة محددة فقط
    py -3.11 auto_pipeline.py --install-tasks                 ← تثبيت/تحديث المواعيد اليومية في مجدول مهام ويندوز
    py -3.11 auto_pipeline.py --remove-tasks                  ← إيقاف وحذف المواعيد التلقائية من ويندوز
"""
import argparse
import datetime as dt
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT))

# حماية عند التشغيل بالخلفية عبر pythonw.exe (حيث يكون stdout/stderr فارغاً None)
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")

from content_maker import generate_for_slot, parse_meta_txt
from publishers import open_login_session, publish_all
from settings import LOGS_DIR, load_config, load_publish_log, save_publish_log

TASK_PREFIX = "QuranAutoPost_"
LOCK_FILE = LOGS_DIR / "pipeline.lock"


def make_logger():
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    day = dt.datetime.now().strftime("%Y-%m-%d")
    log_file = LOGS_DIR / f"autopost_{day}.log"

    def _log(msg: str):
        stamp = dt.datetime.now().strftime("%H:%M:%S")
        line = f"[{stamp}] {msg}"
        try:
            print(line, flush=True)
        except Exception:
            pass
        with log_file.open("a", encoding="utf-8") as f:
            f.write(line + "\n")

    return _log


class SingleInstanceLock:
    """يمنع تداخل مهمتين بنفس اللحظة."""
    def __init__(self, log=print, wait_seconds=900):
        self.log = log
        self.wait_seconds = wait_seconds

    def __enter__(self):
        LOGS_DIR.mkdir(parents=True, exist_ok=True)
        deadline = time.time() + self.wait_seconds
        while LOCK_FILE.exists():
            try:
                age = time.time() - LOCK_FILE.stat().st_mtime
                if age > 3600:
                    LOCK_FILE.unlink(missing_ok=True)
                    break
            except Exception:
                break
            if time.time() > deadline:
                raise RuntimeError("توجد عملية نشر أخرى قيد التشغيل حالياً.")
            self.log("⏳ بانتظار انتهاء عملية النشر الجارية...")
            time.sleep(10)
        LOCK_FILE.write_text(str(os.getpid()), encoding="utf-8")
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        LOCK_FILE.unlink(missing_ok=True)


def run_slot(slot_id: str, dry_run: bool = False, only_platform: str = None, log=None):
    log = log or make_logger()
    cfg = load_config()
    slot = next((s for s in cfg.get("slots", []) if s["id"] == slot_id), None)
    if not slot:
        raise ValueError(f"لا يوجد موعد بالمعرّف: {slot_id}")

    with SingleInstanceLock(log=log):
        log(f"═══ بدء {slot.get('label', slot_id)} ({slot.get('content_type')}) ═══")
        video_path, meta = generate_for_slot(slot["content_type"], cfg, log=log)
        log(f"✓ الفيديو جاهز: {video_path}")
        log(f"✓ عنوان يوتيوب: {meta['yt_title']}")

        entry = {
            "timestamp": dt.datetime.now().isoformat(timespec="seconds"),
            "slot": slot_id,
            "content_type": slot["content_type"],
            "video": str(video_path),
            "yt_title": meta["yt_title"],
            "results": {},
        }

        if dry_run:
            log("ℹ وضع التجربة (--dry): تم توليد الفيديو والنص بنجاح بدون رفع للمنصات.")
            entry["results"] = {"dry_run": "ok"}
        else:
            res = publish_all(video_path, meta, cfg, only_platform=only_platform, log=log)
            entry["results"] = res

        history = load_publish_log()
        history.append(entry)
        save_publish_log(history[-300:])
        log(f"═══ انتهت العملية: {entry['results']} ═══")
        return video_path, entry["results"]


def run_existing_video(video_file: Path, only_platform: str = None, log=None):
    log = log or make_logger()
    cfg = load_config()
    video_file = Path(video_file).resolve()
    if not video_file.exists():
        raise FileNotFoundError(f"الملف غير موجود: {video_file}")
    with SingleInstanceLock(log=log):
        meta = parse_meta_txt(video_file.with_suffix(".txt"), fallback_stem=video_file.stem)
        res = publish_all(video_file, meta, cfg, only_platform=only_platform, log=log)
        history = load_publish_log()
        history.append({
            "timestamp": dt.datetime.now().isoformat(timespec="seconds"),
            "slot": f"manual_{only_platform or 'all'}",
            "content_type": "manual",
            "video": str(video_file),
            "yt_title": meta["yt_title"],
            "results": res,
        })
        save_publish_log(history[-300:])
        return res


def retry_last(only_platform: str = None, log=None):
    """يعيد نشر آخر فيديو: إما على المنصات التي فشلت فقط (only_platform=None)، أو على منصة واحدة محددة فقط."""
    log = log or make_logger()
    cfg = load_config()
    history = load_publish_log()
    if not history:
        raise RuntimeError("سجل النشر فارغ — لا يوجد فيديو سابق لإعادة نشره.")
    last = history[-1]
    video_path = Path(last["video"])
    if not video_path.exists():
        raise FileNotFoundError(f"ملف الفيديو غير موجود: {video_path}")
    with SingleInstanceLock(log=log):
        meta = parse_meta_txt(video_path.with_suffix(".txt"), fallback_stem=video_path.stem)
        res = publish_all(
            video_path,
            meta,
            cfg,
            already_done=last.get("results", {}),
            only_platform=only_platform,
            log=log,
        )
        last["results"] = res
        last["retried_at"] = dt.datetime.now().isoformat(timespec="seconds")
        save_publish_log(history)
        log(f"═══ نتيجة إعادة النشر ({only_platform or 'الفاشل فقط'}): {res} ═══")
        return video_path, res


def install_windows_tasks(log=print) -> list[str]:
    """ينشئ/يحدّث المهام اليومية في Windows Task Scheduler حسب الأوقات المحددة في config.json."""
    cfg = load_config()
    py_exe = Path(sys.executable)
    pyw_exe = py_exe.with_name("pythonw.exe")
    runner = pyw_exe if pyw_exe.exists() else py_exe
    script = ROOT / "auto_pipeline.py"

    installed = []
    for slot in cfg.get("slots", []):
        task_name = f"{TASK_PREFIX}{slot['id']}"
        t_str = slot.get("time", "08:00").strip()
        if not slot.get("enabled", True):
            subprocess.run(["schtasks", "/Delete", "/TN", task_name, "/F"],
                           capture_output=True, text=True)
            log(f"⏸ تم إيقاف مهمة {slot.get('label', slot['id'])} ({task_name})")
            continue

        ps_cmd = f"""
$Action = New-ScheduledTaskAction -Execute '{runner}' -Argument '"{script}" --slot {slot["id"]}' -WorkingDirectory '{ROOT}'
$Trigger = New-ScheduledTaskTrigger -Daily -At '{t_str}'
$Settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Hours 2)
Register-ScheduledTask -TaskName '{task_name}' -Action $Action -Trigger $Trigger -Settings $Settings -Description '{slot.get("label", slot["id"])} - Quran AutoPost' -Force | Out-Null
"""
        r = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_cmd],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="ignore",
        )
        if r.returncode != 0:
            raise RuntimeError(f"فشل تسجيل المهمة {task_name}: {r.stderr.strip()}")
        installed.append(f"{slot.get('label', slot['id'])} الساعة {t_str}")
        log(f"✓ تم تفعيل جدولة «{slot.get('label', slot['id'])}» يومياً الساعة {t_str}")
    return installed


def remove_windows_tasks(log=print):
    cfg = load_config()
    for slot in cfg.get("slots", []):
        task_name = f"{TASK_PREFIX}{slot['id']}"
        subprocess.run(["schtasks", "/Delete", "/TN", task_name, "/F"], capture_output=True, text=True)
        log(f"🗑 تم حذف المهمة المجدولة: {task_name}")


def query_tasks_status() -> dict[str, str]:
    cfg = load_config()
    out = {}
    for slot in cfg.get("slots", []):
        task_name = f"{TASK_PREFIX}{slot['id']}"
        r = subprocess.run(["schtasks", "/Query", "/TN", task_name, "/FO", "CSV", "/NH"],
                           capture_output=True, text=True, encoding="utf-8", errors="ignore")
        if r.returncode == 0 and task_name in r.stdout:
            parts = [p.strip('"') for p in r.stdout.strip().splitlines()[0].split('","')]
            nxt = parts[1] if len(parts) > 1 else "مفعّل"
            out[slot["id"]] = f"مفعّل (الموعد القادم: {nxt})"
        else:
            out[slot["id"]] = "غير مفعّل في ويندوز"
    return out


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    p = argparse.ArgumentParser(description="نظام توليد ونشر فيديوهات القرآن والأذكار التلقائي")
    p.add_argument("--login", action="store_true", help="فتح المتصفح لتسجيل الدخول بالمنصات الـ3")
    p.add_argument("--slot", choices=["morning", "afternoon", "evening"], help="تشغيل نشرة محددة")
    p.add_argument("--dry", action="store_true", help="توليد الفيديو والنص فقط بدون رفع")
    p.add_argument("--video", type=str, help="نشر ملف فيديو .mp4 موجود مسبقاً")
    p.add_argument("--retry", action="store_true", help="إعادة محاولة آخر فيديو")
    p.add_argument("--platform", choices=["youtube", "tiktok", "instagram"], help="نشر على منصة واحدة محددة فقط")
    p.add_argument("--install-tasks", action="store_true", help="تثبيت/تحديث المهام اليومية في ويندوز")
    p.add_argument("--remove-tasks", action="store_true", help="إيقاف وحذف المهام اليومية من ويندوز")
    args = p.parse_args()

    log = make_logger()
    cfg = load_config()

    if args.login:
        open_login_session(browser_channel=cfg.get("browser", "chrome"), log=log)
    elif args.install_tasks:
        install_windows_tasks(log=log)
    elif args.remove_tasks:
        remove_windows_tasks(log=log)
    elif args.retry:
        retry_last(only_platform=args.platform, log=log)
    elif args.video:
        run_existing_video(Path(args.video), only_platform=args.platform, log=log)
    elif args.slot:
        run_slot(args.slot, dry_run=args.dry, only_platform=args.platform, log=log)
    else:
        p.print_help()


if __name__ == "__main__":
    main()
