"""验证自动撤回：桩 bot 记录 send/delete 调用。"""

from __future__ import annotations

import asyncio
import importlib
import sys
from pathlib import Path

ROOT = Path(r"D:\Astrbot-4.6.1")
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

mod = importlib.import_module("data.plugins.astrbot_plugin_boxdeterrence.main")


class FakeBot:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []

    async def call_action(self, action: str, **kwargs):
        self.calls.append((action, kwargs))
        if action == "send_group_msg":
            return {"message_id": 424242}
        return {}


class StubEvent:
    def __init__(self, bot: FakeBot) -> None:
        self.bot = bot

    def get_group_id(self) -> str:
        return "10001"

    def get_sender_id(self) -> str:
        return "1"


def build_plugin(config: dict):
    plugin = mod.BoxDeterrence.__new__(mod.BoxDeterrence)
    plugin.config = config
    plugin.data_dir = ROOT / "data" / "plugin_data" / "astrbot_plugin_boxdeterrence"
    plugin.card_dir = plugin.data_dir / "cards"
    plugin.card_dir.mkdir(parents=True, exist_ok=True)
    plugin._recall_tasks = set()
    return plugin


async def main() -> None:
    enabled = build_plugin({"recall": {"enabled": True, "delay": 1}})
    bot = FakeBot()
    event = StubEvent(bot)
    sent = await enabled._send_with_recall(
        event, [{"type": "text", "data": {"text": "测试"}}]
    )
    print("enabled send:", sent, "calls:", [c[0] for c in bot.calls])
    await asyncio.sleep(1.8)
    print("after delay:", [c[0] for c in bot.calls])
    print("delete params:", [c[1] for c in bot.calls if c[0] == "delete_msg"])

    disabled = build_plugin({"recall": {"enabled": False, "delay": 60}})
    bot2 = FakeBot()
    sent2 = await disabled._send_with_recall(
        StubEvent(bot2), [{"type": "text", "data": {"text": "x"}}]
    )
    print("disabled send:", sent2, "calls:", [c[0] for c in bot2.calls])

    print("image segment prefix:", end=" ")
    sample = sorted(enabled.card_dir.glob("*.jpg"))
    if sample:
        seg = enabled._image_segment(sample[0])
        print(seg["type"], seg["data"]["file"][:24] + "...")
    else:
        print("(no card file)")


asyncio.run(main())

