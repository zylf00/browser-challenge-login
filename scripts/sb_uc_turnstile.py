#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""方法 B（回退）：SeleniumBase UC + 真实鼠标点击 + 可选 sing-box 代理节点，过 Turnstile 取 token。

方法 A（DrissionPage + turnstilePatch）卡在 "Verifying..." 或点击后红字
"Verification failed" 时才用这个。stdout 只输出 token，日志走 stderr。

600010 的根因通常是 WebGL：无 GPU 容器的 Chromium 默认没有 WebGL，开 swiftshader 后
renderer 又是 SwiftShader，Cloudflare 照样判机器人。脚本默认加载同目录 ../assets/webglPatch
扩展把 UNMASKED_RENDERER 伪装成 Intel 显卡，并启用 --enable-unsafe-swiftshader。

用法：
  xvfb-run -a --server-args="-screen 0 1920x1080x24" python3 sb_uc_turnstile.py \
      --url https://dashboard.katabump.com/auth/login \
      [--node-link 'vless://uuid@host:443?type=ws&security=tls&sni=...&fp=chrome&path=%2F&host=...'] \
      [--proxy http://127.0.0.1:1080] [--timeout 40]

依赖：pip install seleniumbase；seleniumbase install chromedriver；
      apt-get install -y xdotool scrot x11-utils python3-tk
"""

import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.parse

DEFAULT_SING_BOX = "/ql/data/scripts/katabump_assets/sing-box"
DEFAULT_EXT_DIR = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "assets", "webglPatch"))

_EXPAND_JS = """
var ts = document.querySelector('input[name="cf-turnstile-response"]');
if (ts) {
    var el = ts;
    for (var i = 0; i < 20; i++) {
        el = el.parentElement;
        if (!el) break;
        var s = window.getComputedStyle(el);
        if (s.overflow === 'hidden' || s.overflowX === 'hidden' || s.overflowY === 'hidden')
            el.style.overflow = 'visible';
        el.style.minWidth = 'max-content';
    }
    document.querySelectorAll('iframe').forEach(function(f){
        if (f.src && f.src.includes('challenges.cloudflare.com')) {
            f.style.width = '300px'; f.style.height = '65px';
            f.style.minWidth = '300px';
            f.style.visibility = 'visible'; f.style.opacity = '1';
        }
    });
}
return true;
"""

_TOKEN_JS = "var i=document.querySelector('input[name=\"cf-turnstile-response\"]'); return i? (i.value||'').length : -1"


def log(*a):
    print(*a, file=sys.stderr, flush=True)


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def vless_to_singbox(link, port):
    u = urllib.parse.urlparse(link)
    if u.scheme != "vless":
        raise RuntimeError("只支持 vless:// 链接")
    q = urllib.parse.parse_qs(u.query)
    host = q.get("host", [u.hostname])[0]
    sni = q.get("sni", [u.hostname])[0]
    fp = q.get("fp", ["chrome"])[0]
    path = q.get("path", ["/"])[0]
    security = q.get("security", ["tls"])[0]
    return {
        "log": {"level": "warn"},
        "inbounds": [{"type": "mixed", "listen": "127.0.0.1", "listen_port": port}],
        "outbounds": [{
            "type": "vless", "tag": "proxy",
            "server": u.hostname, "server_port": u.port or 443, "uuid": u.username,
            "tls": {"enabled": security in ("tls", "reality"), "server_name": sni,
                    "utls": {"enabled": True, "fingerprint": fp}},
            "transport": {"type": q.get("type", ["ws"])[0], "path": path,
                          "headers": {"Host": host}},
        }],
    }


def start_proxy(proxy, node_link, sing_box):
    if proxy:
        return proxy, None
    if not node_link:
        return None, None
    if not os.path.isfile(sing_box):
        raise RuntimeError("缺少 sing-box 二进制：%s" % sing_box)
    port = free_port()
    cfg = "/tmp/sb_uc_singbox.json"
    with open(cfg, "w") as f:
        json.dump(vless_to_singbox(node_link, port), f)
    proc = subprocess.Popen([sing_box, "run", "-c", cfg],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    deadline = time.time() + 15
    while time.time() < deadline:
        if proc.poll() is not None:
            raise RuntimeError("sing-box 启动失败（退出码 %s）" % proc.returncode)
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=1):
                break
        except OSError:
            time.sleep(0.3)
    else:
        proc.terminate()
        raise RuntimeError("sing-box 未能在 15 秒内监听 127.0.0.1:%d" % port)
    log("sing-box 已启动，代理 127.0.0.1:%d" % port)
    return "http://127.0.0.1:%d" % port, proc


def ensure_display():
    if os.environ.get("DISPLAY") or os.environ.get("SB_UC_XVFB"):
        return
    xvfb = shutil.which("xvfb-run")
    if not xvfb:
        log("没有 DISPLAY 也没有 xvfb-run")
        sys.exit(1)
    os.environ["SB_UC_XVFB"] = "1"
    os.execvp(xvfb, [xvfb, "-a", "--server-args=-screen 0 1920x1080x24",
                     sys.executable, os.path.abspath(__file__)] + sys.argv[1:])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True)
    ap.add_argument("--proxy", default="")
    ap.add_argument("--node-link", default="")
    ap.add_argument("--sing-box", default=DEFAULT_SING_BOX)
    ap.add_argument("--timeout", type=float, default=40)
    ap.add_argument("--chrome", default="/usr/bin/chromium")
    ap.add_argument("--ext-dir", default=DEFAULT_EXT_DIR, help="webglPatch 扩展目录")
    args = ap.parse_args()
    ensure_display()
    os.environ.setdefault("TZ", "Asia/Shanghai")
    if hasattr(time, "tzset"):
        time.tzset()

    from seleniumbase import SB
    proxy, proc = start_proxy(args.proxy, args.node_link, args.sing_box)
    try:
        kwargs = {"uc": True, "headless": False,
                  "binary_location": args.chrome,
                  "chromium_arg": "--no-sandbox,--enable-unsafe-swiftshader",
                  "swiftshader": True}
        if args.ext_dir and os.path.isdir(args.ext_dir):
            kwargs["extension_dir"] = args.ext_dir
        if proxy:
            kwargs["proxy"] = proxy
        with SB(**kwargs) as sb:
            sb.uc_open_with_reconnect(args.url, reconnect_time=8)
            time.sleep(6)
            deadline = time.time() + args.timeout
            token = ""
            while time.time() < deadline:
                try:
                    sb.driver.execute_script(_EXPAND_JS)
                except Exception:
                    pass
                n = sb.driver.execute_script(_TOKEN_JS) or -1
                if n > 20:
                    token = sb.driver.execute_script(
                        "var i=document.querySelector('input[name=\"cf-turnstile-response\"]'); return i? i.value : ''"
                    ) or ""
                    break
                try:
                    sb.uc_gui_click_captcha()
                except Exception as exc:
                    log("click err:", str(exc)[:150])
                time.sleep(3)
            if not token:
                log("未拿到 token")
                return 1
            log("拿到 token，长度 %d" % len(token))
            print(token)
            return 0
    finally:
        if proc is not None:
            try:
                proc.terminate()
                proc.wait(timeout=5)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass


if __name__ == "__main__":
    sys.exit(main())
