"""المؤقّت الخلفي الدائم (Background Scheduler Daemon):
- يعمل تلقائياً فور إعادة تشغيل اللابتوب (عبر سجل بدء تشغيل ويندوز HKCU\\...\\Run).
- ينتظر اتصال الـ Wi-Fi تلقائياً بعد الإقلاع قبل بدء أي نشرة حتى لا تفشل بسبب تأخر الشبكة!
- يختار نسخة بايثون الجاهزة بالمكتبات تلقائياً (حتى بوجود عدة إصدارات بايثون على الجهاز).
"""
import ctypes
import datetime as dt
import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT))

if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")

from settings import LOGS_DIR, load_config

PID_FILE = LOGS_DIR / "daemon.pid"
DAEMON_LOG = LOGS_DIR / "daemon.log"
HEARTBEAT_FILE = LOGS_DIR / "heartbeat.json"
DAILY_STATE_FILE = ROOT / "data" / "daily_runs.json"
MUTEX_NAME = "Local\\QuranAutoPostSchedulerMutex_v2"


def _dlog(msg: str):
    try:
        LOGS_DIR.mkdir(parents=True, exist_ok=True)
        stamp = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with DAEMON_LOG.open("a", encoding="utf-8") as f:
            f.write(f"[{stamp}] {msg}\n")
    except Exception:
        pass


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


def _parse_hhmm(t_str: str) -> int | None:
    clean = str(t_str).strip().translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789"))
    try:
        hh, mm = [int(x) for x in clean.split(":")[:2]]
        if 0 <= hh <= 23 and 0 <= mm <= 59:
            return hh * 60 + mm
    except Exception:
        pass
    return None


def mark_past_slots_on_save(cfg: dict) -> None:
    """عند حفظ الإعدادات: أي موعد يساوي الدقيقة الحالية أو بعدها يُفعّل فوراً لليوم، والماضي فقط يُؤجل للغد."""
    now = dt.datetime.now()
    today = now.strftime("%Y-%m-%d")
    now_mins = now.hour * 60 + now.minute

    state = load_daily_state()
    day_map = state.setdefault(today, {})

    for s in cfg.get("slots", []):
        sid = s["id"]
        slot_mins = _parse_hhmm(s.get("time", "08:00"))
        if slot_mins is None:
            continue

        if slot_mins >= now_mins:
            day_map.pop(sid, None)
        elif slot_mins < now_mins and sid not in day_map:
            day_map[sid] = "skipped_before_save"

    keep_keys = sorted(state.keys())[-7:]
    save_daily_state({k: state[k] for k in keep_keys})
    _dlog(f"Updated schedule state on save (now={now.strftime('%H:%M')}): {day_map}")


def is_pid_running(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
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


def _wait_for_internet(max_wait_sec: int = 180) -> bool:
    """ينتظر اتصال الـ Wi-Fi بعد إعادة تشغيل اللابتوب (حتى ٣ دقائق) قبل بدء التوليد والنشر."""
    deadline = time.time() + max_wait_sec
    while time.time() < deadline:
        for url in ("https://api.quran.com/api/v4/chapters/1", "https://www.google.com"):
            try:
                with urllib.request.urlopen(url, timeout=5) as resp:
                    if resp.status < 500:
                        return True
            except Exception:
                pass
        time.sleep(5)
    return False


def _find_console_python() -> str:
    """يرجّع مسار python.exe الجاهز بالمكتبات تلقائياً مهما تعددت إصدارات بايثون على الجهاز."""
    try:
        from py_resolver import resolve_python
        py_c, _ = resolve_python(auto_install=True)
        return str(py_c)
    except Exception:
        py_exe = Path(sys.executable)
        if py_exe.name.lower() == "pythonw.exe":
            cand = py_exe.with_name("python.exe")
            if cand.exists():
                return str(cand)
        return str(py_exe)


def run_daemon_loop():
    LOGS_DIR.mkdir(parents=True, exist_ok=True)

    # قفل نواة ويندوز (Kernel Mutex) لمنع تشغيل نسختين من المؤقّت في نفس اللحظة حتى بعد إعادة التشغيل
    mutex = ctypes.windll.kernel32.CreateMutexW(None, False, MUTEX_NAME)
    if ctypes.windll.kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
        return

    running, old_pid = daemon_status()
    if running and old_pid != os.getpid():
        return

    PID_FILE.write_text(str(os.getpid()), encoding="utf-8")
    _dlog(f"Daemon started (PID={os.getpid()}, Python={sys.executable})")
    retry_cooldown: dict[str, float] = {}

    try:
        while True:
            try:
                cfg = load_config()
                now = dt.datetime.now()
                today = now.strftime("%Y-%m-%d")
                now_mins = now.hour * 60 + now.minute

                state = load_daily_state()
                day_map = state.setdefault(today, {})

                upcoming = []
                for s in cfg.get("slots", []):
                    if not s.get("enabled", True):
                        continue
                    sm = _parse_hhmm(s.get("time", "08:00"))
                    if sm is None:
                        continue
                    if s["id"] not in day_map and sm >= now_mins:
                        diff = sm - now_mins
                    else:
                        diff = (24 * 60 - now_mins) + sm
                    upcoming.append((diff, s.get("label", s["id"]), s.get("time", "08:00")))
                upcoming.sort(key=lambda x: x[0])
                if upcoming:
                    d_min, n_lbl, n_time = upcoming[0]
                    next_summary = f"{n_lbl} ({n_time}) — بعد {d_min // 60}س و {d_min % 60}د"
                else:
                    next_summary = "لا مواعيد مفعّلة"

                HEARTBEAT_FILE.write_text(json.dumps({
                    "pid": os.getpid(),
                    "timestamp": time.time(),
                    "alive_at": now.strftime("%H:%M:%S"),
                    "next_summary": next_summary,
                }, ensure_ascii=False), encoding="utf-8")

                for slot in cfg.get("slots", []):
                    if not slot.get("enabled", True):
                        continue
                    sid = slot["id"]
                    if sid in day_map:
                        continue
                    # إذا فشلت محاولة بسبب انقطاع النت، ننتظر 5 دقائق قبل إعادة المحاولة التلقائية
                    if time.time() < retry_cooldown.get(sid, 0):
                        continue

                    slot_mins = _parse_hhmm(slot.get("time", "08:00"))
                    if slot_mins is None:
                        continue

                    if slot_mins <= now_mins <= slot_mins + 180:
                        _dlog(f"Slot '{sid}' due — verifying internet connection after boot/wake...")
                        if not _wait_for_internet(max_wait_sec=180):
                            _dlog(f"No internet yet for '{sid}' — will retry in 5 minutes.")
                            retry_cooldown[sid] = time.time() + 300
                            continue

                        day_map[sid] = f"triggered_{now.strftime('%H:%M:%S')}"
                        save_daily_state(state)
                        _dlog(f"Launching slot '{sid}'...")

                        py_console = _find_console_python()
                        script = str(ROOT / "auto_pipeline.py")
                        CREATE_NEW_CONSOLE = getattr(subprocess, "CREATE_NEW_CONSOLE", 0x00000010)
                        proc = subprocess.Popen(
                            [py_console, script, "--slot", sid],
                            cwd=str(ROOT),
                            creationflags=CREATE_NEW_CONSOLE,
                        )
                        proc.wait()
                        if proc.returncode == 0:
                            day_map[sid] = f"done_{dt.datetime.now().strftime('%H:%M:%S')}"
                        else:
                            # إذا تعطل للمرة الأولى فقط نسمح بإعادة محاولة واحدة بعد 5 دقائق
                            retry_key = f"{today}_{sid}_retried"
                            if retry_key not in retry_cooldown:
                                retry_cooldown[retry_key] = 1
                                retry_cooldown[sid] = time.time() + 300
                                day_map.pop(sid, None)
                                _dlog(f"Slot '{sid}' exited rc={proc.returncode}, scheduling 1 auto-retry in 5m")
                            else:
                                day_map[sid] = f"err_rc{proc.returncode}"
                        save_daily_state(state)
            except Exception as e:
                _dlog(f"Loop error: {e}")

            time.sleep(10)
    finally:
        try:
            if PID_FILE.exists() and PID_FILE.read_text(encoding="utf-8").strip() == str(os.getpid()):
                PID_FILE.unlink(missing_ok=True)
        except Exception:
            pass
        if mutex:
            ctypes.windll.kernel32.CloseHandle(mutex)
        _dlog("Daemon exited")


if __name__ == "__main__":
    run_daemon_loop()
