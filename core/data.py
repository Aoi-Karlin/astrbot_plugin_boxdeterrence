"""虚构档案生成。

所有字段都由 ``sha256(salt|群号|QQ)`` 派生，因此同一个人在同一群里每次看到的
「档案」都一样，换了 salt 才整体变脸。里面没有任何真实数据：城市只决定 IP 的
前缀段（来自内置的演示 IP 库），主机段随机拼出。
"""

from __future__ import annotations

import hashlib
import json
import random
from datetime import datetime
from pathlib import Path
from typing import Any

ADJECTIVES = [
    "沉默的", "巡游的", "打盹的", "隐身的", "夜行的", "微醺的", "量子态的",
    "兼职的", "退役的", "迷路的", "低电量的", "戴耳机的", "秃头的", "赛博",
]
NOUNS = [
    "雪豹", "水豚", "橘猫", "仓鼠", "渡鸦", "白鲸", "蜻蜓", "社恐", "幽灵",
    "土豆", "扫地机器人", "电子木鱼", "企鹅", "刺猬",
]
SURNAMES = list("陈李王张刘赵孙周吴郑冯褚卫蒋沈韩杨")
GIVEN_NAMES = ["航", "宇", "泽", "琪", "楠", "然", "昕", "昊", "菲", "琛", "澈", "屿"]

DEVICES = [
    ("iPhone 15 Pro", "iOS 18.2", "1179 × 2556"),
    ("iPhone 13", "iOS 17.7", "1170 × 2532"),
    ("小米 14", "Android 15", "1200 × 2670"),
    ("华为 Mate 60", "HarmonyOS 4.2", "1260 × 2720"),
    ("一加 12", "Android 15", "1440 × 3168"),
    ("Redmi K70", "Android 14", "1220 × 2712"),
    ("vivo X100", "Android 14", "1260 × 2800"),
    ("OPPO Find X7", "Android 14", "1240 × 2772"),
    ("荣耀 Magic6", "MagicOS 8.0", "1264 × 2800"),
    ("iPad Air (M2)", "iPadOS 18.2", "1640 × 2360"),
    ("组装台式机", "Windows 11 23H2", "2560 × 1440"),
    ("MacBook Air M3", "macOS 15.2", "2560 × 1664"),
]

ACTIVE_HOURS = [
    "23:40 - 02:10", "00:12 - 03:40", "07:50 - 09:10", "12:30 - 13:20",
    "21:00 - 23:59", "02:00 - 04:30", "18:20 - 22:40", "08:00 - 08:05",
]
APPS = [
    "B站", "QQ", "网易云音乐", "小红书", "Steam", "贴吧", "抖音", "微信",
    "知乎", "淘宝", "微博", "支付宝",
]
SEARCHES = [
    "退群会有提示吗",
    "怎么假装自己不在线",
    "群聊记录对方能看到吗",
    "如何优雅地潜水三年",
    "外卖超时赔付怎么领",
    "为什么半夜三点还有人发消息",
    "把群消息设成免打扰会被发现吗",
    "开盒是什么意思（已举报）",
    "拆群之后聊天记录还在吗",
]
TAKEOUT = [
    "黄焖鸡米饭（微辣）", "楼下 12 元的兰州拉面", "麦当劳 1+1",
    "麻辣烫不要麻酱", "便利店的饭团", "隔夜的外卖", "泡面加两个蛋",
]
LAST_WORDS = [
    "我先撤了，你们继续",
    "这破群我是一秒也待不下去了",
    "有人打游戏吗（无人回复）",
    "晚安（凌晨 3 点）",
    "群主我错了",
    "谁把我拉进来的",
    "潜水三年，今天冒个泡",
]
NOTES = [
    "该用户对群公告的点击率为 0%",
    "曾被 @ 12 次，回复 1 次",
    "长期处于「正在输入」但从不发送状态",
    "退群前 3 分钟仍在窥屏",
    "对「在吗」的响应时间约为 6 小时",
    "收藏了 87 个表情包，使用 3 个",
]
THREATS = [("S", 92, 99), ("A", 78, 90), ("B", 62, 77), ("C", 48, 61)]

DEFAULT_DISCLAIMER = (
    "本档案中所有字段（姓名、所在地、IP、设备、搜索记录等）均由「盒威慑」按 QQ 号随机生成，"
    "不采集、不读取、不存储任何真实个人信息，纯属整活。"
)


class IpDatabase:
    """城市 / 运营商前缀库，用于生成「看起来对得上地址」的虚构 IP。"""

    def __init__(self, cities: list[dict[str, Any]]) -> None:
        self.cities = [city for city in cities if city.get("blocks")]

    @classmethod
    def load(cls, path: Path) -> "IpDatabase":
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
            return cls(list(data.get("cities", [])))
        except (OSError, ValueError):
            return cls([])

    def random_location(self, rng: random.Random) -> dict[str, str]:
        if not self.cities:
            return {
                "province": "未知",
                "city": "未知",
                "district": "未知",
                "isp": "未知运营商",
                "ip": "127.0.0.1",
            }
        city = rng.choice(self.cities)
        block = rng.choice(city["blocks"])
        ip = f"{block['prefix']}.{rng.randint(2, 250)}.{rng.randint(2, 250)}"
        return {
            "province": city.get("province", ""),
            "city": city.get("city", ""),
            "district": rng.choice(city.get("districts") or [""]),
            "isp": block.get("isp", ""),
            "ip": ip,
        }


def _seed(salt: str, group_id: str, user_id: str) -> int:
    digest = hashlib.sha256(f"{salt}|{group_id}|{user_id}".encode()).hexdigest()
    return int(digest[:16], 16)


def _mask_qq(qq: str) -> str:
    if len(qq) >= 8:
        return f"{qq[:3]}****{qq[-2:]}"
    return qq


def build_dossier(
    *,
    user_id: str,
    group_id: str,
    display_name: str,
    ip_db: IpDatabase,
    salt: str = "",
    trigger: str = "command",
    manner: str = "尚未退群（提前建档）",
    now: datetime | None = None,
) -> dict[str, Any]:
    """生成一份虚构档案。

    Args:
        user_id: 目标 QQ 号（只用它派生随机种子，不会外发）。
        group_id: 会话 ID，混进种子后同一个人在不同群「档案」不同。
        display_name: 群里显示的名字，留空则用 QQ 号。
        ip_db: 演示 IP 库。
        salt: 配置里的盐，改了所有人的档案都会重开。
        trigger: ``command`` 或 ``leave``。
        now: 触发时间，便于测试。
    """
    rng = random.Random(_seed(salt, group_id, user_id))
    location = ip_db.random_location(rng)
    device, system, resolution = rng.choice(DEVICES)
    threat, low, high = rng.choice(THREATS)

    name = display_name.strip()
    codename = f"{rng.choice(ADJECTIVES)}{rng.choice(NOUNS)}"
    fake_name = f"{rng.choice(SURNAMES)}*{rng.choice(GIVEN_NAMES)}"
    moment = now or datetime.now()

    return {
        "file_no": f"BX-{rng.randint(1000, 9999)}-{rng.randint(10, 99)}",
        "codename": codename,
        "name": name,
        "initial": name[0].upper() if name else (user_id[-1] if user_id else "?"),
        "qq": user_id,
        "qq_masked": _mask_qq(user_id),
        "fake_name": fake_name,
        "gender": rng.choice(["男", "女", "未公开"]),
        "age": rng.randint(15, 38),
        "province": location["province"],
        "city": location["city"],
        "district": location["district"],
        "ip": location["ip"],
        "isp": location["isp"],
        "device": device,
        "system": system,
        "resolution": resolution,
        "active": rng.choice(ACTIVE_HOURS),
        "apps": rng.sample(APPS, k=3),
        "searches": rng.sample(SEARCHES, k=2),
        "takeout": rng.choice(TAKEOUT),
        "last_words": rng.choice(LAST_WORDS),
        "note": rng.choice(NOTES),
        "threat": threat,
        "threat_pct": rng.randint(low, high),
        "box_index": rng.randint(62, 99),
        "trigger": trigger,
        "manner": manner,
        "group_id": group_id,
        "timestamp": moment.strftime("%Y-%m-%d %H:%M:%S"),
    }


def build_text(dossier: dict[str, Any], disclaimer: str) -> str:
    """无浏览器时的纯文本档案。"""
    trigger = "退群触发" if dossier["trigger"] == "leave" else "指令触发"
    target = dossier["name"] or f"QQ {dossier['qq_masked']}"
    lines = [
        "【盒威慑 · 机密档案】",
        f"档案编号：{dossier['file_no']}    触发方式：{trigger}",
        f"代号：{dossier['codename']}",
        f"目标：{target}（QQ {dossier['qq_masked']}）",
        f"姓名：{dossier['fake_name']}    性别：{dossier['gender']}    年龄：{dossier['age']}",
        f"所在地：{dossier['province']} · {dossier['city']} · {dossier['district']}",
        f"出口 IP：{dossier['ip']}（{dossier['isp']}）",
        f"设备：{dossier['device']} · {dossier['system']} · {dossier['resolution']}",
        f"活跃时段：{dossier['active']}    常驻应用：{' / '.join(dossier['apps'])}",
        f"最近搜索：{'；'.join(dossier['searches'])}",
        f"外卖偏好：{dossier['takeout']}",
        f"退群前最后一句话：「{dossier['last_words']}」",
        f"威胁等级：{dossier['threat']} 级（{dossier['threat_pct']}%）    盒指数：{dossier['box_index']}%",
        f"备注：{dossier['note']}",
        "",
        disclaimer,
        f"生成时间 {dossier['timestamp']} · 盒威慑 BOX DETERRENCE",
    ]
    return "\n".join(lines)
