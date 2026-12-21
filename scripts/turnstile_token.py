#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Fetch a one-time Cloudflare Turnstile token from a site's own page.

Use when an API call requires `?turnstile=<token>` but the site authenticates
with a system access token (no login needed). Prints ONLY the token on stdout,
so callers can consume it immediately; logs go to stderr.

Usage:
  xvfb-run -a python3 turnstile_token.py --url https://panel.example.com/login \
      --sitekey 0x4AAAAAAA...

Requires: DrissionPage, chromium, and the turnstilePatch extension directory
(--patch, default /ql/data/scripts/katabump_assets/turnstilePatch).

Container note: without a GPU, Chromium must be started with software WebGL
flags (see WEBGL_FLAGS) or Turnstile answers 600010 (bot behavior detected)
even though the widget renders.
"""

import argparse
import json
import socket
import sys
import tempfile
import time

# Without these, WebGL context creation fails in GPU-less containers and
# Turnstile always returns 600010 ("generic challenge failure").
WEBGL_FLAGS = (
    "--enable-webgl",
    "--ignore-gpu-blocklist",
    "--enable-unsafe-swiftshader",
    "--use-gl=angle",
    "--use-angle=gl",
)


def log(message):
    print(f"[turnstile] {message}", file=sys.stderr, flush=True)


def open_browser(patch, chrome_path, proxy=""):
    from DrissionPage import Chromium, ChromiumOptions

    probe = socket.socket()
    probe.bind(("127.0.0.1", 0))
    port = probe.getsockname()[1]
    probe.close()
    profile = tempfile.mkdtemp(prefix="turnstile-")
    options = ChromiumOptions()
    options.set_paths(
        browser_path=chrome_path,
        local_port=port,
        address=f"127.0.0.1:{port}",
        user_data_path=profile,
    )
    if patch:
        options.add_extension(patch)
    for argument in (
        "--no-sandbox",
        "--disable-dev-shm-usage",
        "--no-first-run",
        "--no-default-browser-check",
        "--window-size=1920,1080",
    ) + WEBGL_FLAGS:
        options.set_argument(argument)
    if proxy:
        options.set_argument("--proxy-server=" + proxy)
    return Chromium(options), profile


def render(page, sitekey):
    # The site's own widget is often absent (lazy mount or failed render), so
    # render explicitly into our own fixed-position container and keep the id.
    # Fixed at (20,20) so the checkbox sits at a predictable screen coordinate
    # for the CDP click fallback below.
    script = """(()=>{try{
      const old=document.querySelector('#ts-holder'); if(old) old.remove();
      const h=document.createElement('div');
      h.id='ts-holder';
      h.style.cssText='position:fixed;left:20px;top:20px;z-index:99999;background:#fff;padding:8px;width:320px;height:80px';
      document.body.appendChild(h);
      window.__tsState={};
      window.__tsWidget=turnstile.render(h,{sitekey:%s,appearance:'always',
        callback:t=>window.__tsState={ok:String(t).length},
        'error-callback':e=>window.__tsState={err:String(e)}});
      return 'ok '+String(window.__tsWidget);
    }catch(e){return 'ERR:'+e.message}})()""" % json.dumps(sitekey)
    # DrissionPage 4.x returns None for expressions unless as_expr=True.
    return page.run_js(script, as_expr=True)


def read_token(page):
    return page.run_js(
        "(()=>{try{return turnstile.getResponse(window.__tsWidget)||''}catch(e){return ''}})()",
        as_expr=True,
    ) or ""


def read_state(page):
    return page.run_js("JSON.stringify(window.__tsState||{})", as_expr=True) or ""


def click_widget(page):
    try:
        frame = page.get_frame("@src:challenges.cloudflare.com")
        for locator in ("@type=checkbox", "tag:input", "tag:label"):
            element = frame.ele(locator, timeout=0.4) if frame else None
            if element:
                element.click()
                return
    except Exception:
        pass
    # Widget lives in a shadow root, so get_frame often finds nothing; the
    # reliable path is a real CDP mouse click at the checkbox coordinates.
    for x, y in ((58, 66), (80, 66)):
        try:
            page.run_cdp("Input.dispatchMouseEvent", type="mousePressed", x=x, y=y,
                         button="left", clickCount=1)
            page.run_cdp("Input.dispatchMouseEvent", type="mouseReleased", x=x, y=y,
                         button="left", clickCount=1)
        except Exception:
            pass


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", required=True, help="page on the SAME host as the sitekey")
    parser.add_argument("--sitekey", required=True)
    parser.add_argument("--timeout", type=int, default=90)
    parser.add_argument("--patch", default="/ql/data/scripts/katabump_assets/turnstilePatch")
    parser.add_argument("--chrome-path", default="/usr/bin/chromium")
    parser.add_argument("--proxy", default="", help="optional --proxy-server value")
    args = parser.parse_args()

    browser = None
    profile = None
    try:
        browser, profile = open_browser(args.patch, args.chrome_path, args.proxy)
        page = browser.latest_tab
        page.get(args.url, timeout=40)
        time.sleep(4)
        if str(page.run_js("typeof window.turnstile", as_expr=True)) != "object":
            log("turnstile api not loaded on this page")
            return 2
        webgl = page.run_js(
            "(()=>{try{const c=document.createElement('canvas').getContext('webgl');"
            "const d=c&&c.getExtension('WEBGL_debug_renderer_info');"
            "return c? (d?c.getParameter(d.UNMASKED_RENDERER_WEBGL):'ok-no-ext') : 'no-context'}"
            "catch(e){return 'ERR:'+e.message}})()",
            as_expr=True,
        )
        log("webgl: %s" % webgl)
        if str(webgl).startswith("no-context") or str(webgl).startswith("ERR"):
            log("WebGL unavailable -> Turnstile will return 600010; check WEBGL_FLAGS")
        result = render(page, args.sitekey)
        if str(result).startswith("ERR"):
            log(f"render failed: {result}")
            return 2
        deadline = time.time() + args.timeout
        while time.time() < deadline:
            token = read_token(page)
            if len(str(token)) > 20:
                print(str(token))
                return 0
            state = str(read_state(page))
            if "err" in state:
                log("widget error %s, re-rendering" % state)
                render(page, args.sitekey)
            click_widget(page)
            time.sleep(0.8)
        log("no token before timeout (last state: %s)" % read_state(page))
        return 3
    finally:
        try:
            if browser:
                browser.quit()
        except Exception:
            pass
        if profile:
            import shutil

            shutil.rmtree(profile, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
