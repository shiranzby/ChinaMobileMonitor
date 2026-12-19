#!/usr/bin/env python3
"""
将本机 ChinaMobileMonitor 的 wx.10086.cn Cookie 同步到 Cloudflare 云端监控 (https://shysim.cc.cd)。

用法示例：
  1) 直接从本机 Playwright 浏览器目录提取并同步（需要先用 chinamobile.py 登录过）：
     python sync_to_cloud.py --phone 18284888674

  2) 手动传入抓包/浏览器复制的 Cookie 字符串：
     python sync_to_cloud.py --phone 18284888674 --cookie "d.sid=...; shareToken=...; grayscale=..."

  3) 指定备注名、目标地址或 Cron Token（默认自动读取 ../cloud-monitor/.secrets.local.json）：
     python sync_to_cloud.py --phone 18284888674 --label "主力卡" --url https://shysim.cc.cd --token <CRON_TOKEN>
"""

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path


def load_default_token() -> str:
    env_tok = os.environ.get("CARRIER_CRON_TOKEN", "").strip()
    if env_tok:
        return env_tok
    secrets_path = Path(__file__).resolve().parent.parent / "cloud-monitor" / ".secrets.local.json"
    if secrets_path.exists():
        try:
            data = json.loads(secrets_path.read_text(encoding="utf-8-sig"))
            return str(data.get("CRON_TOKEN", "")).strip()
        except Exception:
            pass
    return ""


def extract_cookie_from_playwright(phone: str) -> str:
    user_data_dir = Path(__file__).resolve().parent / "chinamobile_data" / phone / "playwright_user_data"
    if not user_data_dir.exists():
        raise FileNotFoundError(f"未找到本机 Playwright 数据目录: {user_data_dir}")

    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise RuntimeError("未安装 playwright，请使用 --cookie 手动传入，或先 pip install playwright") from exc

    with sync_playwright() as p:
        context = p.chromium.launch_persistent_context(
            str(user_data_dir),
            headless=True,
        )
        try:
            cookies = context.cookies(["https://wx.10086.cn"])
        finally:
            context.close()

    if not cookies:
        raise RuntimeError("Playwright 中未找到 wx.10086.cn 的 Cookie，请先运行 chinamobile.py 完成登录")

    pairs = []
    seen = set()
    for c in cookies:
        name = c.get("name", "")
        val = c.get("value", "")
        if name and name not in seen:
            seen.add(name)
            pairs.append(f"{name}={val}")
    return "; ".join(pairs)


def push_cookie_to_cloud(url: str, token: str, phone: str, cookie: str, label: str = "") -> dict:
    endpoint = url.rstrip("/") + "/api/accounts/cmcc-web/import-cookie"
    payload = json.dumps({
        "phone": phone,
        "label": label,
        "cookie": cookie,
    }).encode("utf-8")

    req = urllib.request.Request(
        endpoint,
        data=payload,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "X-Cron-Token": token,
            "User-Agent": "ChinaMobileMonitor-CloudSync/1.0",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"云端接口返回 HTTP {e.code}: {body}") from e


def main() -> int:
    parser = argparse.ArgumentParser(description="同步本机中国移动 Cookie 到 Cloudflare 云端监控")
    parser.add_argument("--phone", required=True, help="11位中国移动手机号")
    parser.add_argument("--label", default="", help="备注名（选填）")
    parser.add_argument("--cookie", default="", help="手动指定 Cookie 字符串；留空则自动从本机 Playwright 提取")
    parser.add_argument("--url", default="https://shysim.cc.cd", help="云端监控地址")
    parser.add_argument("--token", default="", help="CRON_TOKEN（留空自动读取 ../cloud-monitor/.secrets.local.json）")
    args = parser.parse_args()

    token = args.token.strip() or load_default_token()
    if not token:
        print("错误：缺少 CRON_TOKEN，请通过 --token 传入或设置环境变量 CARRIER_CRON_TOKEN", file=sys.stderr)
        return 1

    cookie = args.cookie.strip()
    if not cookie:
        print(f"正在从本机 Playwright 目录读取 {args.phone} 的 wx.10086.cn Cookie...")
        cookie = extract_cookie_from_playwright(args.phone)

    print(f"正在推送 Cookie ({len(cookie)} chars) 到 {args.url} ...")
    result = push_cookie_to_cloud(args.url, token, args.phone, cookie, args.label)
    snap = result.get("snapshot") or {}
    if snap.get("error"):
        print(f"已导入，但即时查询返回提示：{snap.get('error')}")
    else:
        print(
            f"同步并验证成功！号码={snap.get('phone')} "
            f"余额={snap.get('balanceText')} 套餐={snap.get('planName')} "
            f"Cookie刷新={snap.get('cookieRefreshed')}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
