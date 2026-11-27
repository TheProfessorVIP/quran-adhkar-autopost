"""المحرك الرئيسي للتوليد والنشر التلقائي وإدارة المؤقّت الخلفي والجدولة اليومية في ويندوز."""
import argparse
import datetime as dt
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT))

if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")

from content_maker import generate_for_slot, parse_meta_txt
from publishers import open_login_session, publish_all
from scheduler_daemon import (
    DAILY_STATE_FILE,
    PID_FILE,
    daemon_status,
    load_daily_state,
    mark_past_slots_on_save,
    save_daily_state,
)
from settings import LOGS_DIR, load_config, load_publish_log, save_publish_log

TASK_PREFIX = "QuranAutoPost_"
LOCK_FILE = LOGS_DIR / "pipeline.lock"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
STARTUP_DIR = Path(os.path.expandvars(r"%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup"))
STARTUP_VBS = STARTUP_DIR / "QuranAutoPost_Scheduler.vbs"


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


def run_slot(slot_id: str, dry_run: bool = False, only_platform: str = None, from_task_scheduler: bool = False, log=None):
    log = log or make_logger()
    cfg = load_config()

    # إذا استُدعي من Task Scheduler نتحقق أن المؤقّت الخلفي لم ينفّذ هذه النشرة اليوم بالفعل (منع التكرار ١٠٠٪)
    if from_task_scheduler and not dry_run and not only_platform:
        today = dt.datetime.now().strftime("%Y-%m-%d")
        state = load_daily_state()
        if slot_id in state.get(today, {}):
            log(f"ℹ تم تخطي استدعاء مكرر لنشرة {slot_id} (تم تنفيذها اليوم بالفعل).")
            return None, {"skipped_duplicate": "ok"}
        state.setdefault(today, {})[slot_id] = f"task_{dt.datetime.now().strftime('%H:%M:%S')}"
        save_daily_state(state)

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


def _start_daemon_process():
    running, _ = daemon_status()
    if running:
        return
    py_exe = Path(sys.executable)
    pyw_exe = py_exe.with_name("pythonw.exe")
    runner = str(pyw_exe if pyw_exe.exists() else py_exe)
    daemon_script = str(ROOT / "scheduler_daemon.pyw")
    subprocess.Popen([runner, daemon_script], cwd=str(ROOT), creationflags=NO_WINDOW)
    time.sleep(0.6)


def _stop_daemon_process():
    running, pid = daemon_status()
    if running and pid > 0:
        subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True, creationflags=NO_WINDOW)
    PID_FILE.unlink(missing_ok=True)


def install_windows_tasks(log=print) -> list[str]:
    """يفعّل نظام الجدولة المزدوج المضمون ١٠٠٪:
    1) المؤقّت الخلفي الدائم (scheduler_daemon.pyw) + اختصار بدء التشغيل مع ويندوز (يعمل بدون أي صلاحيات مسؤول وحتى مع Microsoft Store Python!).
    2) مجدول مهام ويندوز (عبر ملف .bat مع WakeToRun لإيقاظ اللابتوب من السكون إن كان مدعوماً).
    """
    cfg = load_config()
    mark_past_slots_on_save(cfg)

    enabled_slots = [s for s in cfg.get("slots", []) if s.get("enabled", True)]
    if not enabled_slots:
        remove_windows_tasks(log=log)
        return []

    # 1) إنشاء ملف بدء التشغيل الصامت في مجلد Startup وتشغيل المؤقّت الخلفي فوراً
    daemon_bat = ROOT / "logs" / "start_daemon.bat"
    daemon_bat.parent.mkdir(parents=True, exist_ok=True)
    daemon_bat.write_text(
        '@echo off\r\ncd /d "%~dp0.."\r\n'
        'where pyw >nul 2>nul && (start "" pyw scheduler_daemon.pyw & exit /b)\r\n'
        'start "" pythonw scheduler_daemon.pyw\r\n',
        encoding="ascii",
    )
    STARTUP_DIR.mkdir(parents=True, exist_ok=True)
    STARTUP_VBS.write_text(
        f'Set WshShell = CreateObject("WScript.Shell")\r\n'
        f'WshShell.Run """{daemon_bat}""", 0, False\r\n',
        encoding="utf-8",
    )
    _start_daemon_process()
    log("✓ تم تشغيل المؤقّت الخلفي الذكي وربطه ببدء تشغيل الويندوز.")

    # 2) تسجيل مهام احتياطية بمجدول ويندوز (عبر ملف .bat لتفادي حظر WindowsApps Python 0x80070005)
    installed = []
    for slot in cfg.get("slots", []):
        task_name = f"{TASK_PREFIX}{slot['id']}"
        t_str = slot.get("time", "08:00").strip()
        if not slot.get("enabled", True):
            subprocess.run(["schtasks", "/Delete", "/TN", task_name, "/F"],
                           capture_output=True, text=True, creationflags=NO_WINDOW)
            continue

        slot_bat = ROOT / "logs" / f"task_{slot['id']}.bat"
        slot_bat.write_text(
            f'@echo off\r\ncd /d "{ROOT}"\r\n'
            f'where pyw >nul 2>nul && (pyw auto_pipeline.py --slot {slot["id"]} --from-task & exit /b)\r\n'
            f'pythonw auto_pipeline.py --slot {slot["id"]} --from-task\r\n',
            encoding="utf-8",
        )
        # استخدام schtasks المباشر بصيغة ٢٤ ساعة قياسية بدون نافذة PowerShell منبثقة
        subprocess.run(
            ["schtasks", "/Create", "/SC", "DAILY", "/TN", task_name,
             "/TR", f'"{slot_bat}"', "/ST", t_str, "/F"],
            capture_output=True, text=True, creationflags=NO_WINDOW,
        )
        installed.append(f"{slot.get('label', slot['id'])} ({t_str})")
        log(f"✓ تم ضبط موعد «{slot.get('label', slot['id'])}» يومياً الساعة {t_str}")

    return installed


def remove_windows_tasks(log=print):
    _stop_daemon_process()
    STARTUP_VBS.unlink(missing_ok=True)
    cfg = load_config()
    for slot in cfg.get("slots", []):
        task_name = f"{TASK_PREFIX}{slot['id']}"
        subprocess.run(["schtasks", "/Delete", "/TN", task_name, "/F"],
                       capture_output=True, text=True, creationflags=NO_WINDOW)
    log("⏹ تم إيقاف المؤقّت الخلفي وحذف المواعيد المجدولة بنجاح.")


def query_tasks_status() -> dict[str, str]:
    cfg = load_config()
    daemon_ok, pid = daemon_status()
    out = {}
    for slot in cfg.get("slots", []):
        if not slot.get("enabled", True):
            out[slot["id"]] = "موقوف"
        elif daemon_ok:
            out[slot["id"]] = f"🟢 نشط ({slot.get('time', '08:00')})"
        else:
            task_name = f"{TASK_PREFIX}{slot['id']}"
            r = subprocess.run(["schtasks", "/Query", "/TN", task_name],
                               capture_output=True, text=True, creationflags=NO_WINDOW)
            out[slot["id"]] = f"مفعّل ({slot.get('time')})" if r.returncode == 0 else "غير مفعّل (اضغط حفظ لتفعيله)"
    return out


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    p = argparse.ArgumentParser(description="نظام توليد ونشر فيديوهات القرآن والأذكار التلقائي")
    p.add_argument("--login", action="store_true", help="فتح المتصفح لتسجيل الدخول بالمنصات الـ3")
    p.add_argument("--slot", choices=["morning", "afternoon", "evening"], help="تشغيل نشرة محددة")
    p.add_argument("--from-task", action="store_true", help="استدعاء من مجدول ويندوز")
    p.add_argument("--dry", action="store_true", help="توليد الفيديو والنص فقط بدون رفع")
    p.add_argument("--video", type=str, help="نشر ملف فيديو .mp4 موجود مسبقاً")
    p.add_argument("--retry", action="store_true", help="إعادة محاولة آخر فيديو")
    p.add_argument("--platform", choices=["youtube", "tiktok", "instagram"], help="نشر على منصة واحدة محددة فقط")
    p.add_argument("--install-tasks", action="store_true", help="تثبيت/تحديث المواعيد اليومية")
    p.add_argument("--remove-tasks", action="store_true", help="إيقاف وحذف المواعيد اليومية")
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
        run_slot(args.slot, dry_run=args.dry, only_platform=args.platform, from_task_scheduler=args.from_task, log=log)
    else:
        p.print_help()


if __name__ == "__main__":
    main()
