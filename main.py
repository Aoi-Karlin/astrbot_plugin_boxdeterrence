"""盒威慑 —— 给群友发一份（纯虚构的）机密档案。

两个入口：
* ``开盒 @某人`` / ``开盒``：主动给人建档；
* 群成员退群（或被人踢出）时自动触发，把档案「归档」。

所有内容都由 QQ 号哈希派生，IP 用内置城市库随机拼出，不含任何真实数据。
"""

from __future__ import annotations

import asyncio
import base64
import random
import re
import time
import uuid
from pathlib import Path
from typing import Any

from astrbot.api import AstrBotConfig, logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.event.filter import CustomFilter
from astrbot.api.message_components import At, Reply
from astrbot.api.star import Context, Star, StarTools

from .core.data import (
    DEFAULT_DISCLAIMER,
    IpDatabase,
    build_dossier,
    build_text,
)
from .core.render import DossierRenderer, build_context

PLUGIN_NAME = "astrbot_plugin_boxdeterrence"
PLUGIN_VERSION = "1.1.0"
PLUGIN_DIR = Path(__file__).resolve().parent

CARD_WIDTH = 1080
CARD_SCALE = 1.5
MAX_CARD_FILES = 20

HELP_TEXT = (
    "📦 盒威慑 · BOX DETERRENCE\n"
    "· 开盒 @某人 —— 为他建立（虚构）档案\n"
    "· 开盒 —— 开自己\n"
    "· 开盒 12345678 —— 按 QQ 号开\n"
    "· 退群时自动触发（可在配置里关闭）\n"
    "所有数据均为随机虚构，请勿当真。"
)

LEAVE_ANNOUNCE = [
    "⚠️ 盒威慑已激活：{name} 已退群，档案自动归档。",
    "⚠️ 检测到退群行为：{name} 的档案已调出，正在盖章。",
    "⚠️ 盒威慑预警：{name} 走了，但档案留下了。",
]


def _raw_get(raw: Any, key: str, default: Any = None) -> Any:
    """兼容 dict / aiocqhttp Event / 任意对象的字段读取。"""
    if raw is None:
        return default
    try:
        if hasattr(raw, "get"):
            return raw.get(key, default)
        return getattr(raw, key, default)
    except Exception:  # noqa: BLE001
        return default


def _decrease_info(event: AstrMessageEvent) -> tuple[str, str, str] | None:
    """从事件里取出退群/踢人信息：(user_id, group_id, sub_type)。"""
    raw = getattr(event.message_obj, "raw_message", None)
    if _raw_get(raw, "post_type") != "notice":
        return None
    if _raw_get(raw, "notice_type") != "group_decrease":
        return None
    sub_type = str(_raw_get(raw, "sub_type") or "")
    if sub_type == "kick_me":  # 机器人自己被踢，不凑热闹
        return None
    user_id = _raw_get(raw, "user_id")
    group_id = _raw_get(raw, "group_id") or event.get_group_id()
    if not user_id or not group_id:
        return None
    return str(user_id), str(group_id), sub_type


class GroupDecreaseFilter(CustomFilter):
    """只让 group_decrease 通知进来，避免普通群消息被这个 handler 唤醒。"""

    def filter(self, event: AstrMessageEvent, cfg: AstrBotConfig) -> bool:  # noqa: ARG002
        return _decrease_info(event) is not None


class BoxDeterrence(Star):
    """盒威慑：虚构档案生成器。"""

    def __init__(self, context: Context, config: AstrBotConfig | None = None) -> None:
        super().__init__(context)
        self.config: dict[str, Any] = config if isinstance(config, dict) else {}

        try:
            self.data_dir = StarTools.get_data_dir(PLUGIN_NAME)
        except Exception:  # noqa: BLE001
            self.data_dir = PLUGIN_DIR / "data"
        self.card_dir = self.data_dir / "cards"
        self.card_dir.mkdir(parents=True, exist_ok=True)

        self.ip_db = IpDatabase.load(PLUGIN_DIR / "data" / "ip_ranges.json")
        self._renderer: DossierRenderer | None = None
        self._render_lock = asyncio.Lock()
        self._cooldowns: dict[str, float] = {}
        self._leave_cooldowns: dict[str, float] = {}
        self._recall_tasks: set[asyncio.Task] = set()
        self._warm_task: asyncio.Task | None = None
        try:
            self._warm_task = asyncio.get_running_loop().create_task(self._warm())
        except RuntimeError:
            self._warm_task = None
        logger.info(
            "盒威慑已加载：%s 个城市、%s 张底卡目录",
            len(self.ip_db.cities),
            self.card_dir,
        )

    # ------------------------------------------------------------------ 配置
    def _cfg(self, group: str, key: str, default: Any) -> Any:
        section = self.config.get(group) if isinstance(self.config, dict) else None
        if isinstance(section, dict):
            value = section.get(key, default)
            return default if value is None else value
        return default

    def _disclaimer(self) -> str:
        text = str(self._cfg("content", "disclaimer", "") or "").strip()
        return text or DEFAULT_DISCLAIMER

    def _cooldown_ok(self, key: str, seconds: float, store: dict[str, float]) -> bool:
        if seconds <= 0:
            return True
        now = time.monotonic()
        last = store.get(key, 0.0)
        if now - last < seconds:
            return False
        store[key] = now
        if len(store) > 512:  # 粗清理，避免长期运行越积越多
            cutoff = now - 3600
            for item, stamp in list(store.items()):
                if stamp < cutoff:
                    store.pop(item, None)
        return True

    # ------------------------------------------------------------------ 渲染
    def _ensure_renderer(self) -> DossierRenderer:
        if self._renderer is None:
            self._renderer = DossierRenderer(
                PLUGIN_DIR / "templates",
                self.card_dir,
                width=CARD_WIDTH,
                scale=CARD_SCALE,
            )
        return self._renderer

    async def _warm(self) -> None:
        await asyncio.sleep(4)
        if str(self._cfg("render", "mode", "auto")).lower() == "text":
            return
        try:
            await self._ensure_renderer().warm()
            logger.info("盒威慑档案渲染器已预热")
        except Exception as exc:  # noqa: BLE001
            logger.debug(f"盒威慑渲染器预热失败：{exc}")

    def _avatar_url(self, user_id: str) -> str:
        if not bool(self._cfg("content", "show_avatar", True)):
            return ""
        if not user_id.isdigit():
            return ""
        return f"https://q1.qlogo.cn/g?b=qq&nk={user_id}&s=640"

    async def _render_card(self, dossier: dict[str, Any]) -> Path | None:
        """渲染档案卡片；任何一步失败都返回 None，由调用方发文本。"""
        mode = str(self._cfg("render", "mode", "auto")).lower()
        if mode == "text":
            return None
        image_format = str(self._cfg("render", "format", "jpeg")).lower()
        quality = int(self._cfg("render", "quality", 92) or 92)
        suffix = "png" if image_format == "png" else "jpg"
        async with self._render_lock:
            try:
                renderer = self._ensure_renderer()
                context = build_context(
                    dossier,
                    avatar=self._avatar_url(dossier["qq"]),
                    disclaimer=self._disclaimer(),
                    width=CARD_WIDTH,
                )
                path = self.card_dir / (
                    f"dossier_{int(time.time())}_{uuid.uuid4().hex[:6]}.{suffix}"
                )
                await renderer.render(context, path, image_format, quality)
                self._cleanup_cards()
                return path
            except Exception as exc:  # noqa: BLE001
                logger.warning(f"盒威慑卡片渲染失败，改用文本：{exc}")
                return None

    def _cleanup_cards(self) -> None:
        try:
            files = sorted(
                self.card_dir.glob("dossier_*.*"),
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )
        except OSError:
            return
        for stale in files[MAX_CARD_FILES:]:
            try:
                stale.unlink()
            except OSError:
                continue

    # ------------------------------------------------------------------ 撤回
    def _recall_settings(self) -> tuple[bool, float]:
        enabled = bool(self._cfg("recall", "enabled", True))
        delay = float(self._cfg("recall", "delay", 60) or 60)
        return enabled, max(1.0, delay)

    @staticmethod
    def _text_segment(text: str) -> dict[str, Any]:
        return {"type": "text", "data": {"text": text}}

    @staticmethod
    def _image_segment(path: Path) -> dict[str, Any]:
        payload = base64.b64encode(path.read_bytes()).decode()
        return {"type": "image", "data": {"file": f"base64://{payload}"}}

    async def _send_qq(
        self, event: AstrMessageEvent, segments: list[dict[str, Any]]
    ) -> tuple[bool, list[str]]:
        """直接经 OneBot 发送，拿到 message_id 才能撤回。

        Returns:
            (是否已发出, message_id 列表)。已发出但拿不到 id 时第二个值为空。
        """
        bot = getattr(event, "bot", None)
        if bot is None or not hasattr(bot, "call_action") or not segments:
            return False, []

        group_id = str(event.get_group_id() or "")
        try:
            if group_id.isdigit():
                resp = await bot.call_action(
                    "send_group_msg", group_id=int(group_id), message=segments
                )
            else:
                user_id = str(event.get_sender_id() or "")
                if not user_id.isdigit():
                    return False, []
                resp = await bot.call_action(
                    "send_private_msg", user_id=int(user_id), message=segments
                )
        except Exception as exc:  # noqa: BLE001 - 失败就退回常规发送
            logger.warning(f"盒威慑直接发送失败，改走常规通道：{exc}")
            return False, []

        if isinstance(resp, dict):
            data = resp.get("data") if isinstance(resp.get("data"), dict) else resp
            message_id = data.get("message_id")
            if message_id is not None:
                return True, [str(message_id)]
        return True, []

    def _schedule_recall(
        self, event: AstrMessageEvent, message_ids: list[str], delay: float
    ) -> None:
        bot = getattr(event, "bot", None)
        if bot is None or not message_ids:
            return
        try:
            task = asyncio.get_running_loop().create_task(
                self._recall_after(bot, message_ids, delay)
            )
        except RuntimeError:
            return
        self._recall_tasks.add(task)
        task.add_done_callback(self._recall_tasks.discard)

    @staticmethod
    async def _recall_after(bot: Any, message_ids: list[str], delay: float) -> None:
        await asyncio.sleep(delay)
        for message_id in message_ids:
            try:
                await bot.call_action("delete_msg", message_id=int(message_id))
                logger.info(f"盒威慑已撤回消息 {message_id}（{delay:.0f}s 后）")
            except Exception as exc:  # noqa: BLE001
                logger.debug(f"盒威慑撤回失败 {message_id}：{exc}")

    async def _send_with_recall(
        self, event: AstrMessageEvent, segments: list[dict[str, Any]]
    ) -> bool:
        """按配置直发并定时撤回；返回 True 表示已经发完，调用方不要再 yield。"""
        enabled, delay = self._recall_settings()
        if not enabled:
            return False
        sent, message_ids = await self._send_qq(event, segments)
        if not sent:
            return False
        if message_ids:
            self._schedule_recall(event, message_ids, delay)
        return True

    # ------------------------------------------------------------------ 数据
    def _make_dossier(
        self,
        user_id: str,
        group_id: str,
        name: str,
        *,
        trigger: str,
        manner: str,
    ) -> dict[str, Any]:
        return build_dossier(
            user_id=user_id,
            group_id=group_id,
            display_name=name,
            ip_db=self.ip_db,
            salt=str(self._cfg("content", "salt", "") or ""),
            trigger=trigger,
            manner=manner,
        )

    async def _member_name(self, event: AstrMessageEvent, user_id: str) -> str:
        """尽量取群名片 / 昵称；取不到就用空字符串。"""
        bot = getattr(event, "bot", None)
        if bot is None or not hasattr(bot, "call_action"):
            return ""
        try:
            info = await bot.call_action(
                "get_group_member_info",
                group_id=int(event.get_group_id()),
                user_id=int(user_id),
            )
            return str(info.get("card") or info.get("nickname") or "")
        except Exception:  # noqa: BLE001
            return ""

    async def _stranger_name(self, event: AstrMessageEvent, user_id: str) -> str:
        bot = getattr(event, "bot", None)
        if bot is None or not hasattr(bot, "call_action"):
            return ""
        try:
            info = await bot.call_action("get_stranger_info", user_id=int(user_id))
            return str(info.get("nickname") or "")
        except Exception:  # noqa: BLE001
            return ""

    async def _resolve_target(self, event: AstrMessageEvent) -> tuple[str, str]:
        """返回 (QQ, 显示名)。优先级：@ > 引用 > 文本里的号 > 自己。"""
        self_id = str(event.get_self_id())
        for component in event.get_messages():
            if isinstance(component, At):
                qq = str(component.qq)
                if qq in ("all", self_id):
                    continue
                name = str(component.name or "")
                return qq, name or await self._member_name(event, qq)
        for component in event.get_messages():
            if isinstance(component, Reply) and component.sender_id:
                sender = str(component.sender_id)
                if sender != self_id:
                    return sender, str(component.sender_nickname or "")
        match = re.search(r"(?<!\d)(\d{5,12})(?!\d)", event.message_str)
        if match and match.group(1) != self_id:
            return match.group(1), ""
        return str(event.get_sender_id()), event.get_sender_name()

    # ------------------------------------------------------------------ 指令
    @filter.command("开盒", alias={"盒", "查成分"})
    async def open_box(self, event: AstrMessageEvent):
        """给群友（或自己）建一份虚构档案。"""
        tokens = [token.lower() for token in event.message_str.split()]
        if any(token in {"help", "帮助", "?", "-h"} for token in tokens):
            yield event.plain_result(HELP_TEXT)
            return

        if not bool(self._cfg("trigger", "command_enabled", True)):
            yield event.plain_result("盒威慑的主动开盒已被管理员关闭。")
            return
        if not bool(self._cfg("access", "allow_group", True)) and event.get_group_id():
            yield event.plain_result("该指令仅支持私聊使用。")
            return
        if bool(self._cfg("access", "admin_only", False)) and not event.is_admin():
            yield event.plain_result("该指令仅限管理员使用。")
            return

        group_id = event.get_group_id() or f"private:{event.get_sender_id()}"
        target_id, target_name = await self._resolve_target(event)
        if not target_name and target_id.isdigit() and event.get_group_id():
            target_name = await self._member_name(event, target_id)
        name = target_name

        seconds = float(self._cfg("trigger", "command_cooldown", 8) or 0)
        if not self._cooldown_ok(f"{group_id}:{target_id}", seconds, self._cooldowns):
            yield event.plain_result("盒威慑冷却中，稍后再开。")
            return

        dossier = self._make_dossier(
            target_id,
            group_id,
            name,
            trigger="command",
            manner="尚未退群（提前建档）",
        )
        path = await self._render_card(dossier)
        if path is not None:
            if await self._send_with_recall(event, [self._image_segment(path)]):
                event.stop_event()
                return
            yield event.image_result(str(path))
            return

        text = build_text(dossier, self._disclaimer())
        if await self._send_with_recall(event, [self._text_segment(text)]):
            event.stop_event()
            return
        yield event.plain_result(text)

    # ------------------------------------------------------------------ 退群
    @filter.custom_filter(GroupDecreaseFilter)
    async def on_group_decrease(self, event: AstrMessageEvent):
        """群成员退群 / 被踢时，自动归档一份档案。"""
        info = _decrease_info(event)
        if info is None:
            return
        if not bool(self._cfg("trigger", "leave_enabled", True)):
            return

        user_id, group_id, sub_type = info
        seconds = float(self._cfg("trigger", "leave_cooldown", 10) or 0)
        if not self._cooldown_ok(group_id, seconds, self._leave_cooldowns):
            return

        raw_name = await self._stranger_name(event, user_id)
        announce_name = raw_name or f"QQ {user_id}"
        manner = "被移出群聊" if sub_type == "kick" else "主动退群"
        announce_text = (
            random.choice(LEAVE_ANNOUNCE).format(name=announce_name)
            if bool(self._cfg("trigger", "leave_announce", True))
            else ""
        )

        dossier = self._make_dossier(
            user_id, group_id, raw_name, trigger="leave", manner=manner
        )
        path = await self._render_card(dossier)
        text = "" if path is not None else build_text(dossier, self._disclaimer())

        segments: list[dict[str, Any]] = []
        if announce_text:
            segments.append(self._text_segment(announce_text))
        if path is not None:
            segments.append(self._image_segment(path))
        else:
            segments.append(self._text_segment(text))

        if await self._send_with_recall(event, segments):
            event.stop_event()
            return

        if announce_text:
            yield event.plain_result(announce_text)
        if path is not None:
            yield event.image_result(str(path))
        else:
            yield event.plain_result(text)

    async def terminate(self) -> None:
        if self._warm_task is not None:
            self._warm_task.cancel()
            self._warm_task = None
        for task in list(self._recall_tasks):
            task.cancel()
        self._recall_tasks.clear()
        try:
            if self._renderer is not None:
                await self._renderer.close()
        except Exception:  # noqa: BLE001
            pass
        self._renderer = None
        logger.info("盒威慑已卸载。")
