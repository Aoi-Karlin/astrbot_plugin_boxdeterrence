"""档案卡片渲染：Jinja2 模板 + Chromium 截图。

和系统信息插件同一套做法：Playwright 常驻浏览器复用，1.5 倍像素密度导出。
没有 playwright / Chromium 时，调用方会退回纯文本档案。
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from pathlib import Path
from typing import Any

try:  # 插件外单独跑预览时没有 AstrBot 环境
    from astrbot.api import logger
except ImportError:  # pragma: no cover
    logger = logging.getLogger("boxdeterrence")

try:
    from jinja2 import Environment, FileSystemLoader, select_autoescape
except ImportError:  # pragma: no cover
    Environment = None  # type: ignore[assignment]

BROWSER_ARGS = [
    "--no-sandbox",
    "--disable-dev-shm-usage",
    "--allow-file-access-from-files",
    "--font-render-hinting=none",
    "--force-color-profile=srgb",
]
CHANNELS = (None, "msedge", "chrome")


def build_context(
    dossier: dict[str, Any],
    *,
    avatar: str = "",
    disclaimer: str = "",
    width: int = 1080,
) -> dict[str, Any]:
    """把档案数据整理成模板变量。"""
    facts = [
        ("姓名", f"{dossier['fake_name']}（{dossier['gender']} · {dossier['age']}）"),
        ("所在地", f"{dossier['province']} · {dossier['city']} · {dossier['district']}"),
        ("设备", dossier["device"]),
        ("系统版本", dossier["system"]),
        ("屏幕分辨率", dossier["resolution"]),
        ("活跃时段", dossier["active"]),
        ("常驻应用", " / ".join(dossier["apps"])),
        ("离群方式", dossier.get("manner", "尚未退群（提前建档）")),
        ("行为备注", dossier["note"]),
        ("档案状态", "已归档 · 不可撤销"),
    ]
    return {
        "width": width,
        "d": dossier,
        "facts": facts,
        "avatar": avatar,
        "disclaimer": disclaimer,
    }


class DossierRenderer:
    """复用同一个 Chromium 页面渲染档案。"""

    def __init__(self, template_dir: Path, work_dir: Path, width: int = 1080, scale: float = 1.5) -> None:
        if Environment is None:
            raise RuntimeError("缺少 jinja2，无法使用 HTML 渲染")
        self.env = Environment(
            loader=FileSystemLoader(str(template_dir)),
            autoescape=select_autoescape(["html", "xml"]),
        )
        self.template_name = "dossier.html"
        self.work_dir = work_dir
        self.width = width
        self.scale = scale
        self._playwright = None
        self._browser = None
        self._context = None
        self._page = None
        self._lock = asyncio.Lock()
        self._semaphore = asyncio.Semaphore(1)

    async def _ensure_browser(self):
        if self._browser is not None and self._browser.is_connected():
            return self._browser
        async with self._lock:
            if self._browser is not None and self._browser.is_connected():
                return self._browser
            from playwright.async_api import async_playwright

            self._playwright = await async_playwright().start()
            last_error: Exception | None = None
            for channel in CHANNELS:
                try:
                    kwargs = {"args": BROWSER_ARGS}
                    if channel:
                        kwargs["channel"] = channel
                    self._browser = await self._playwright.chromium.launch(**kwargs)
                    logger.info("盒威慑档案渲染器已启动：%s", channel or "playwright chromium")
                    return self._browser
                except Exception as exc:  # noqa: BLE001
                    last_error = exc
                    continue
            await self._playwright.stop()
            self._playwright = None
            raise RuntimeError("无法启动 Chromium，请执行 playwright install chromium") from last_error

    async def _ensure_page(self):
        browser = await self._ensure_browser()
        if self._context is None:
            self._context = await browser.new_context(
                viewport={"width": self.width, "height": 900},
                device_scale_factor=self.scale,
            )
        if self._page is None or self._page.is_closed():
            self._page = await self._context.new_page()
        return self._page

    async def _reset_page(self) -> None:
        for closable in (self._page, self._context):
            try:
                if closable is not None:
                    await closable.close()
            except Exception:  # noqa: BLE001
                pass
        self._page = None
        self._context = None

    async def warm(self) -> None:
        await self._ensure_page()

    async def render(
        self,
        context: dict[str, Any],
        out_path: Path,
        image_format: str = "jpeg",
        quality: int = 92,
    ) -> Path:
        html = self.env.get_template(self.template_name).render(**context)
        page_path = self.work_dir / f"dossier_{uuid.uuid4().hex}.html"
        page_path.write_text(html, encoding="utf-8")

        kind = "png" if image_format == "png" else "jpeg"
        shot: dict[str, Any] = {
            "path": str(out_path),
            "type": kind,
            "full_page": False,
            "animations": "disabled",
            "caret": "hide",
        }
        if kind == "jpeg":
            shot["quality"] = max(50, min(100, quality))

        async with self._semaphore:
            page = await self._ensure_page()
            try:
                await page.set_viewport_size({"width": self.width, "height": 900})
                await page.goto(page_path.as_uri(), wait_until="domcontentloaded", timeout=20000)
                await page.wait_for_function("window.__renderReady === true", timeout=15000)
                size = await page.evaluate(
                    "(() => { const r = document.getElementById('root').getBoundingClientRect();"
                    " return { h: Math.ceil(r.height) }; })()"
                )
                height = max(400, int(size.get("h") or 0))
                await page.set_viewport_size({"width": self.width, "height": height})
                await page.screenshot(**shot)
            except Exception:
                await self._reset_page()
                raise
            finally:
                page_path.unlink(missing_ok=True)

        if not out_path.is_file() or out_path.stat().st_size == 0:
            raise RuntimeError("截图失败：输出文件为空")
        return out_path

    async def close(self) -> None:
        await self._reset_page()
        try:
            if self._browser is not None:
                await self._browser.close()
        except Exception:  # noqa: BLE001
            pass
        self._browser = None
        try:
            if self._playwright is not None:
                await self._playwright.stop()
        except Exception:  # noqa: BLE001
            pass
        self._playwright = None


