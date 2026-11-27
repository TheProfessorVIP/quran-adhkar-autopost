"""المؤقّت الخلفي الدائم (Background Scheduler Daemon):
يعمل بصمت تام بالخلفية بدون أي نافذة سوداء، يفحص الساعة كل ١٥ ثانية،
ويشغّل النشرات في مواعيدها بدقة ١٠٠٪ على جميع نسخ ويندوز ١٠/١١ بدون مشاكل صلاحيات مجدول المهام!
"""
import datetime as dt
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT))

if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")

from settings import LOGS_DIR, load_config

PID_FILE = LOGS_DIR / "daemon.pid"
DAILY_STATE_FILE = ROOT / "data" / "daily_runs.json"


def load_daily_state() -> dict:
    if not DAILY_STATE_FILE.exists():
        return {}
    try:
        return json.loads(DAILY_STATE_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_daily_state(state: dict) -> None:
    DAILY_STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    DAILY_STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def mark_past_slots_on_save(cfg: dict) -> None:
    """عند حفظ الإعدادات: المواعيد التي مضى وقتها اليوم تُعتبر متخطاة لليوم فقط، بينما أي موعد قادم اليوم يعمل بوقته تماماً."""
    now = dt.datetime.now()
    today = now.strftime("%Y-%m-%d")
    now_mins = now.hour * 60 + now.minute

    state = load_daily_state()
    day_map = state.setdefault(today, {})

    for s in cfg.get("slots", []):
        sid = s["id"]
        t_str = s.get("time", "08:00")
        try:
            hh, mm = [int(x) for x in t_str.split(":")[:2]]
            slot_mins = hh * 60 + mm
        except Exception:
            continue

        if slot_mins > now_mins:
            # الموعد في المستقبل اليوم → نمسح أي علامة سابقة حتى يعمل في موعده الجديد اليوم بالتأكيد!
            day_map.pop(sid, None)
        elif slot_mins < now_mins and sid not in day_map:
            # الموعد فات اليوم قبل ضغط حفظ → لا نشغّله فجأة الآن، يبدأ من الغد
            day_map[sid] = "skipped_before_save"

    # الاحتفاظ بآخر 7 أيام فقط
    keep_keys = sorted(state.keys())[-7:]
    save_daily_state({k: state[k] for k in keep_keys})


def is_pid_running(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        import ctypes
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        STILL_ACTIVE = 259
        handle = ctypes.windll.kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            return False
        exit_code = ctypes.c_ulong()
        ok = ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code))
        ctypes.windll.kernel32.CloseHandle(handle)
        return bool(ok and exit_code.value == STILL_ACTIVE)
    except Exception:
        return False


def daemon_status() -> tuple[bool, int]:
    if not PID_FILE.exists():
        return False, 0
    try:
        pid = int(PID_FILE.read_text(encoding="utf-8").strip())
        if is_pid_running(pid):
            return True, pid
    except Exception:
        pass
    return False, 0


def run_daemon_loop():
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    running, old_pid = daemon_status()
    if running and old_pid != os.getpid():
        # يوجد مؤقّت شغّال مسبقاً، نخرج بهدوء لعدم التكرار
        return

    PID_FILE.write_text(str(os.getpid()), encoding="utf-8")
    try:
        while True:
            try:
                cfg = load_config()
                now = dt.datetime.now()
                today = now.strftime("%Y-%m-%d")
                now_mins = now.hour * 60 + now.minute

                state = load_daily_state()
                day_map = state.setdefault(today, {})

                for slot in cfg.get("slots", []):
                    if not slot.get("enabled", True):
                        continue
                    sid = slot["id"]
                    if sid in day_map:
                        continue

                    try:
                        hh, mm = [int(x) for x in slot.get("time", "08:00").split(":")[:2]]
                        slot_mins = hh * 60 + mm
                    except Exception:
                        continue

                    # حان وقت النشرة (أو فاتت خلال آخر ٣ ساعات لأن اللابتوب كان نائماً وفُتح للتو)
                    if slot_mins <= now_mins <= slot_mins + 180:
                        day_map[sid] = f"triggered_{now.strftime('%H:%M:%S')}"
                        save_daily_state(state)

                        import importlib
                        import publishers, content_maker, auto_pipeline
                        importlib.reload(publishers)
                        importlib.reload(content_maker)
                        importlib.reload(auto_pipeline)
                        try:
                            auto_pipeline.run_slot(sid)
                            day_map[sid] = f"done_{dt.datetime.now().strftime('%H:%M:%S')}"
                        except Exception as e:
                            day_map[sid] = f"err_{str(e)[:80]}"
                        save_daily_state(state)
            except Exception:
                pass

            time.sleep(15)
    finally:
        try:
            if PID_FILE.exists() and PID_FILE.read_text(encoding="utf-8").strip() == str(os.getpid()):
                PID_FILE.unlink(missing_ok=True)
        except Exception:
            pass


if __name__ == "__main__":
    run_daemon_loop()
