"""إدارة الإعدادات المرنة لنظام النشر التلقائي (القارئ، المواعيد، نوع المحتوى لكل وقت، والمنصات)."""
import json
from pathlib import Path

ROOT = Path(__file__).parent
CONFIG_FILE = ROOT / "config.json"
PROFILE_DIR = ROOT / "browser_profile"
PUBLISH_LOG = ROOT / "data" / "autopost_log.json"
READY_DIR = ROOT / "ready_videos"
LOGS_DIR = ROOT / "logs"

# أنواع المحتوى المتاحة لكل موعد (عشان يقدر يغيّرها بسهولة من الإعدادات أو الواجهة)
CONTENT_TYPES = {
    "quran_random": "📖 قرآن — آيات عشوائية جديدة",
    "adhkar_or_dua": "🤲 ذكر أو دعاء عشوائي (شامل حصن المسلم)",
    "dua_only": "🤲 دعاء فقط (أدعية قرآنية ونبوية)",
    "adhkar_morning_evening": "🌅 أذكار الصباح والمساء",
    "ready_or_adhkar": "📂 فيديو جاهز من مجلد ready_videos (وإذا فاضي: ذكر/دعاء)",
    "ready_only": "📂 فيديو جاهز فقط من مجلد ready_videos",
}

DEFAULT_CONFIG = {
    "reciter": "alafasy",          # افتراضياً مشاري العفاسي إلا إذا غيّره المستخدم
    "audio_mode": "continuous",    # continuous = متواصل | ayah = آية آية
    "handle": "@your_account",
    "channel": "القرآن الكريم",
    "browser": "chrome",           # chrome أو msedge
    "ui_lang": "auto",             # auto = كشف تلقائي لأي لغة | ar = عربي | en = إنجليزي
    "auto_start_boot": True,       # التشغيل التلقائي فور إعادة تشغيل اللابتوب
    "headless": False,             # False أضمن بكثير لتفادي حظر تيكتوك وإنستا ويوتيوب
    "youtube_privacy": "public",   # public | unlisted | private
    "platforms": {
        "youtube": True,
        "tiktok": True,
        "instagram": True,
    },
    "slots": [
        {
            "id": "morning",
            "label": "نشرة الصباح",
            "time": "08:00",
            "enabled": True,
            "content_type": "quran_random",
        },
        {
            "id": "afternoon",
            "label": "نشرة الظهر",
            "time": "15:00",
            "enabled": True,
            "content_type": "ready_or_adhkar",
        },
        {
            "id": "evening",
            "label": "نشرة المساء",
            "time": "19:00",
            "enabled": True,
            "content_type": "quran_random",
        },
    ],
}


def load_config() -> dict:
    if not CONFIG_FILE.exists():
        save_config(DEFAULT_CONFIG)
        return json.loads(json.dumps(DEFAULT_CONFIG))
    try:
        data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
    except Exception:
        data = {}
    merged = json.loads(json.dumps(DEFAULT_CONFIG))
    for k, v in data.items():
        if isinstance(v, dict) and isinstance(merged.get(k), dict):
            merged[k].update(v)
        else:
            merged[k] = v
    return merged


def save_config(cfg: dict) -> None:
    CONFIG_FILE.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")


def load_publish_log() -> list:
    if not PUBLISH_LOG.exists():
        return []
    try:
        return json.loads(PUBLISH_LOG.read_text(encoding="utf-8"))
    except Exception:
        return []


def save_publish_log(entries: list) -> None:
    PUBLISH_LOG.parent.mkdir(parents=True, exist_ok=True)
    PUBLISH_LOG.write_text(json.dumps(entries, ensure_ascii=False, indent=2), encoding="utf-8")
