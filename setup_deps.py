"""مثبت تلقائي ذكي لجميع متطلبات بايثون (يتعامل تلقائياً مع تعدد إصدارات بايثون وصلاحيات Program Files)."""
import subprocess
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT))

from py_resolver import CORE_PACKAGES, OPTIONAL_PACKAGES, discover_python_executables, install_packages_for

print("=" * 60)
print("  التجهيز الذكي لمتطلبات برنامج النشر التلقائي (لكل إصدارات بايثون)")
print("=" * 60)

pys = discover_python_executables()
print(f"تم اكتشاف {len(pys)} إصدار بايثون على هذا الجهاز:")
for p in pys:
    print(f"  • {p}")
print()

target = pys[0] if pys else Path(sys.executable)
print(f"▶ جاري تثبيت وتأكيد المكتبات على الإصدار الأساسي: {target}\n")

ok = install_packages_for(target, log=print)
if not ok:
    print("\n[!] حدث خطأ أثناء التثبيت — تأكد من الاتصال بالإنترنت ثم أعد المحاولة.")
    sys.exit(1)

print("\n✓ تم تجهيز بايثون والمكتبات بنجاح ١٠٠٪! البرنامج جاهز للعمل على هذا الجهاز.")
