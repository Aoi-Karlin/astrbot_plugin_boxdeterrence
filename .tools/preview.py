"""本地预览：生成两张虚构档案（指令触发 / 退群触发）。

    python .tools/preview.py
"""

import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, r"D:\astrbot_plugin_azuresysinfo\.tools\pydeps")

from core.data import DEFAULT_DISCLAIMER, IpDatabase, build_dossier, build_text  # noqa: E402
from core.render import DossierRenderer, build_context  # noqa: E402

OUT = ROOT / ".tools" / "out"
OUT.mkdir(parents=True, exist_ok=True)


async def main() -> None:
    ip_db = IpDatabase.load(ROOT / "data" / "ip_ranges.json")
    print(f"IP 库：{len(ip_db.cities)} 个城市")

    cases = [
        (
            "preview_command",
            build_dossier(
                user_id="123456789",
                group_id="10001",
                display_name="测试群友",
                ip_db=ip_db,
                trigger="command",
                manner="尚未退群（提前建档）",
            ),
        ),
        (
            "preview_leave",
            build_dossier(
                user_id="987654321",
                group_id="10001",
                display_name="退群的那位",
                ip_db=ip_db,
                trigger="leave",
                manner="主动退群",
            ),
        ),
    ]

    renderer = DossierRenderer(ROOT / "templates", OUT, width=1080, scale=1.5)
    try:
        for name, dossier in cases:
            context = build_context(
                dossier,
                avatar="",
                disclaimer=DEFAULT_DISCLAIMER,
                width=1080,
            )
            path = OUT / f"{name}.jpg"
            await renderer.render(context, path)
            print(f"{name}: {path.stat().st_size // 1024} KB")
    finally:
        await renderer.close()

    print("\n" + build_text(cases[0][1], DEFAULT_DISCLAIMER))


if __name__ == "__main__":
    asyncio.run(main())
