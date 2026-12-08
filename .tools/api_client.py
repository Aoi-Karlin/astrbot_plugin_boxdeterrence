"""通过 AstrBot Dashboard API 安装/更新盒威慑插件（不重启）。"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import sys
import time
from pathlib import Path

import requests

HOST = "192.168.1.145:65500"
BASE = f"http://{HOST}/api/v1"
CONFIG = Path(r"D:\astrbot_plugin_azuresysinfo\.tools\remote\data\cmd_config.json")
ZIP = Path(__file__).resolve().parent.parent / "dist" / "astrbot_plugin_boxdeterrence.zip"
PLUGIN_ID = "astrbot_plugin_boxdeterrence"


def _b64(raw: bytes) -> bytes:
    return base64.urlsafe_b64encode(raw).rstrip(b"=")


def make_token(username: str, secret: str) -> str:
    header = _b64(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
    payload = _b64(
        json.dumps(
            {"username": username, "exp": int(time.time()) + 1800},
            ensure_ascii=False,
        ).encode()
    )
    signing = header + b"." + payload
    signature = _b64(hmac.new(secret.encode(), signing, hashlib.sha256).digest())
    return (signing + b"." + signature).decode()


def main() -> int:
    cfg = json.loads(CONFIG.read_text(encoding="utf-8-sig"))
    secret = cfg["dashboard"]["jwt_secret"]
    username = cfg["dashboard"]["username"]
    headers = {"Authorization": f"Bearer {make_token(username, secret)}"}

    with ZIP.open("rb") as fh:
        response = requests.post(
            f"{BASE}/plugins/install/upload",
            headers=headers,
            files={"file": (ZIP.name, fh, "application/zip")},
            data={"ignore_version_check": "false"},
            timeout=180,
        )
    print(f"install status: {response.status_code}")
    print(response.text[:600])

    detail = requests.get(
        f"{BASE}/plugins/by-id",
        headers=headers,
        params={"plugin_id": PLUGIN_ID},
        timeout=30,
    )
    print(f"\nplugin detail: {detail.status_code}")
    print(detail.text[:1600])
    return 0 if response.ok else 1


if __name__ == "__main__":
    sys.exit(main())
