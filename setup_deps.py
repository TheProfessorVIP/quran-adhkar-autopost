"""مثبت تلقائي لجميع متطلبات بايثون (يعمل بدون مشاكل ترميز cmd في ويندوز)."""
import subprocess
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

ROOT = Path(__file__).parent
REQ = ROOT / "requirements.txt"

print("=" * 56)
print("  تثبيت متطلبات برنامج النشر التلقائي للقرآن والأذكار")
print("=" * 56)
print(f"Python: {sys.version.split()[0]} ({sys.executable})\n")

print("[1/2] جاري تحديث أداة التثبيت pip...")
subprocess.run([sys.executable, "-m", "pip", "install", "--upgrade", "pip"], check=False)

print("\n[2/2] جاري تثبيت المكتبات المطلوبة...")
r = subprocess.run([sys.executable, "-m", "pip", "install", "-r", str(REQ)])

if r.returncode != 0:
    print("\n[!] حدث خطأ أثناء التثبيت — تأكد من الاتصال بالإنترنت ثم أعد المحاولة.")
    sys.exit(1)

print("\n✓ تم تثبيت جميع المتطلبات بنجاح ١٠٠٪!")
print("الخطوة التالية: شغّل (2- تسجيل الدخول أول مرة.bat) ثم (3- لوحة التحكم والجدولة.bat).")
