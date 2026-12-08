"""在 AstrBot 环境里自测退群处理器。

用真实的 group_decrease 通知结构构造替身事件，调用插件的过滤器与处理器，
确认「过滤 → 渲染 → 出图」这条链路可用。测试完由调用方删除本文件。
"""

from __future__ import annotations

import asyncio
import importlib
import sys
from pathlib import Path

ROOT = Path(r"D:\Astrbot-4.6.1")
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

mod = importlib.import_module("data.plugins.astrbot_plugin_boxdeterrence.main")
PLUGIN_DIR = ROOT / "data" / "plugins" / "astrbot_plugin_boxdeterrence"
PLUGIN_DATA = ROOT / "data" / "plugin_data" / "astrbot_plugin_boxdeterrence"


class MessageObj:
    def __init__(self, raw: dict) -> None:
        self.raw_message = raw


class StubEvent:
    def __init__(self, raw: dict, group: str = "10001") -> None:
        self.message_obj = MessageObj(raw)
        self._group = group
        self.bot = None

    def get_group_id(self) -> str:
        return self._group

    def get_sender_id(self) -> str:
        return str(self.message_obj.raw_message.get("user_id", ""))

    def plain_result(self, text: str):
        return ("text", text)

    def image_result(self, path: str):
        return ("image", path)


def build_plugin():
    plugin = mod.BoxDeterrence.__new__(mod.BoxDeterrence)
    plugin.config = {}
    plugin.data_dir = PLUGIN_DATA
    plugin.card_dir = PLUGIN_DATA / "cards"
    plugin.card_dir.mkdir(parents=True, exist_ok=True)
    plugin.ip_db = mod.IpDatabase.load(PLUGIN_DIR / "data" / "ip_ranges.json")
    plugin._renderer = None
    plugin._render_lock = asyncio.Lock()
    plugin._cooldowns = {}
    plugin._leave_cooldowns = {}
    plugin._warm_task = None
    return plugin


async def main() -> None:
    notice = {
        "post_type": "notice",
        "notice_type": "group_decrease",
        "sub_type": "leave",
        "user_id": 123456789,
        "group_id": 10001,
    }
    normal = {"post_type": "message", "message_type": "group", "user_id": 1, "group_id": 10001}

    print("leave filter:", mod.GroupDecreaseFilter().filter(StubEvent(notice), {}))
    print("normal filter:", mod.GroupDecreaseFilter().filter(StubEvent(normal), {}))
    print("decrease info:", mod._decrease_info(StubEvent(notice)))

    plugin = build_plugin()
    try:
        started = asyncio.get_event_loop().time()
        results = []
        async for item in plugin.on_group_decrease(StubEvent(notice)):
            results.append(item)
        elapsed = (asyncio.get_event_loop().time() - started) * 1000
        for kind, value in results:
            if kind == "image":
                path = Path(value)
                print(f"IMAGE {path.name} exists={path.is_file()} "
                      f"size={path.stat().st_size if path.is_file() else 0} ({elapsed:.0f} ms)")
            else:
                print(f"TEXT  {value[:80]}")
    finally:
        if plugin._renderer is not None:
            await plugin._renderer.close()


asyncio.run(main())
