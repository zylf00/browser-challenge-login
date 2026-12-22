---
name: browser-challenge-login
description: "Use when Turnstile blocks a login that continues in-browser."
version: 0.3.0
author: Hermes Agent
license: MIT
platforms: [linux]
metadata:
  hermes:
    tags: [browser, cloudflare, turnstile, login, qinglong]
    related_skills: [qinglong]
---

# 浏览器过验证后继续操作

站点登录被 Cloudflare Turnstile 挡住、登录后又要在同一会话里点续期或提交时用。登录和后续操作必须是同一个浏览器，不要把 cookie 抽出来换客户端。

## 方法 A（默认）：DrissionPage + turnstilePatch

先按这套做。只有方法 A 过不去（卡在 Verifying、或点击后红字 Verification failed）时才换下面的「方法 B（回退）」，不要一上来就用代理。

1. 确认真正的登录 URL。营销站的 `/login` 经常是 404，面板登录在子域（KataBump 是 `https://dashboard.katabump.com/auth/login`）。
2. 用有头 Chromium + DrissionPage + `turnstilePatch` 扩展打开登录页，点 Turnstile 直到 `cf-turnstile-response` 超过 20 字符，再填表提交。无图形界面时用 `xvfb-run -a` 包住进程；青龙任务脚本要在入口自己 `exec` 进 `xvfb-run`，因为 cron 没有 `DISPLAY`。
3. 登录成功后留在这个 `page` 上做后续点击。不要新开 requests、不要换代理、不要等被动验证自己过。
4. 续期类弹窗先读页面提示。站点明确说还没到窗口（`can't renew` / `renew-error`）时记成功并退出，不要重试点击。
5. 把脚本放进青龙 `/ql/data/scripts/`，账号放环境变量，再用面板 API 建 cron。验证方式是跑一次任务并读 `/ql/data/log/<log_name>/` 最新日志。

求解器仓库：`github.com/Sophomoresty/turnstile-bypass`。clone 后跑 `python3 scripts/install.py`（建 `.venv`、装 DrissionPage、打包 turnstilePatch 扩展的 zip、跑 preflight）；preflight 必须 `"ok": true` 且 `"methods.drissionpage": true` 才继续，`chrome not found` / `no DISPLAY` 先把对应问题修好。`CHROME_PATH` 指向 Chrome/Chromium。扩展是 MV3、`world: MAIN`、只匹配 `https://challenges.cloudflare.com/*`，只 patch `MouseEvent.screenX/Y`（CDP 点击会把它们变成 client 坐标），用 `add_extension` 加载，不要手动装。

## 方法 B（回退）：SeleniumBase UC + 干净代理节点

只在方法 A 过不去时用（典型：widget 卡在 "Verifying..." 或点击后变红 "Verification failed"）。做法参考 zv201413/katabump、eooce/katabump-renew：SeleniumBase UC 模式（改过的 chromedriver，`navigator.webdriver=false`，页面看不出 CDP）+ PyAutoGUI 真实 X11 鼠标点击 + **干净出口 IP**。

1. 装依赖（青龙容器内）：`pip install seleniumbase`；`seleniumbase install chromedriver`（下载匹配当前 Chromium 的驱动到 `/usr/bin/chromedriver`）；`apt-get install -y xdotool scrot x11-utils python3-tk`（`uc_gui_click_captcha` 走 PyAutoGUI，缺 tkinter 会直接退出）。
2. 代理：机房 IP 直连通常会被判 `Verification failed`。可以 `HTTP_PROXY=http://...`，或用 sing-box 拉起 vless 链接（`/ql/data/scripts/katabump_assets/` 下的 `sing-box` 二进制，arm64，mixed inbound 监听 127.0.0.1 随机端口，脚本里起、结束时 terminate）。换代理是敏感动作，先征得用户同意。
3. 代码骨架（完整可跑模板：`scripts/sb_uc_turnstile.py`）：
   ```python
   from seleniumbase import SB
   with SB(uc=True, headless=False, binary_location="/usr/bin/chromium",
           chromium_arg="--no-sandbox,--enable-unsafe-swiftshader", swiftshader=True,
           extension_dir="/path/to/webglPatch", proxy=proxy_url) as sb:
       sb.uc_open_with_reconnect(url, reconnect_time=8)   # 断开驱动加载，避开检测
       time.sleep(6)
       sb.driver.execute_script(EXPAND_WIDGET_JS)        # 展开被 overflow 裁剪的 widget
       sb.uc_gui_click_captcha()                         # 真实鼠标点 checkbox
       token = sb.driver.execute_script("var i=document.querySelector('input[name=\"cf-turnstile-response\"]'); return i? i.value : ''")
   ```
   没有 `extension_dir`（或扩展没注入到 iframe）就会 600010，见「无 GPU 容器」一节。
   登录后后续点击（续期等）继续留在同一个 `sb` 会话里做，不要新开 requests。
4. 实测：KataBump 用 vless CF 节点后 `Turnstile 通过，token 773 字符`，整个登录+续期 35 秒完成；同一脚本直连则红字 `Verification failed`。
5. 注意：`sb.execute_script()` 在 `uc_open_with_reconnect` 之后会返回 `None`（它转给另一个 CDP tab 的 evaluate），读 DOM 一律用 `sb.driver.execute_script("return ...")`；`find_element` 会等可见，读隐藏的 `cf-turnstile-response` 用 `driver.execute_script` 或 `driver.find_elements(By.CSS_SELECTOR, ...)`。

## 方法 C（备选）：agent-browser-cli lane（solve.py 自带）

前提：`agent-browser-cli` 和 Node 都在 `PATH`，并且那个 Chrome 已经加载 `turnstilePatch` 扩展；条件满足时 `solve.py` 会默认优先走这条 lane，否则自动退回 DrissionPage。强制走 DrissionPage 用 `TURNSTILE_PREFER_AB=0` 或 `--lane drission`。agent-browser 的 iframe 点击走 Chrome CDP 端口 **19221**，不要用 shim 端口 19222。

## 方法 D（付费兜底）：YesCaptcha

`solve.py --lane yescaptcha`，需要 `YESCAPTCHA_CLIENT_KEY` 加 sitekey。付费最后手段，能本地过就别开。

## 不用试的

- FlareSolverr **不适用**：它只给「Just a moment / 请稍候」interstitial 的 `cf_clearance`，解不了嵌在表单里的 Turnstile widget，别拿它当备选。
- turnstile-bypass 的 `solve.py` 只针对两层：表单里的 Turnstile widget（成功 = token 长于 20 字符）和 interstitial 等待页（成功 = `kind` 为 `cf_clearance` 或 `cf_passed` 且 `clearanceLen` > 20，同一 tab 随后就是真站点）。它过不了 IP ban（1020）、rate limit（1015）、Bot Fight 拒绝、hCaptcha、reCAPTCHA；无头 Chrome 会被拒。

以上 C/D/不用试 来自归档的老 skill `cloudflare-turnstile-login`（`/opt/data/skills/.archive/cloudflare-turnstile-login/SKILL.md`），本机未逐条实测，先当路线指引而不是已验证结论。

## 只取 Turnstile token 给 API 用（不登录）

站点用系统令牌鉴权、但某个写操作仍要 Turnstile token 时，不需要登录：在浏览器里拿到一次性 token，再拿回 Python 客户端提交。token 与浏览器 cookie 无关，只要同出口 IP、几十秒内用掉、只提交一次。

1. 从站点公开配置取 sitekey（New-API 系是 `GET /api/status` 的 `data.turnstile_site_key`，同时看 `turnstile_check` / `checkin_enabled` 是否开启）。
2. 打开站点的真实页面（不一定是登录页），等 `typeof window.turnstile` 变成 `"object"`。
3. 页面自己的 widget 可能没渲染（懒加载或渲染失败，DOM 里只剩空的 `[name=cf-turnstile-response]`）。手动渲染到自己的容器：`turnstile.render(div, {sitekey, appearance:'always', callback, 'error-callback'})`，记下返回的 widgetId。
4. 轮询 `turnstile.getResponse(widgetId)`；无 token 时点 widget 容器，并进 `challenges.cloudflare.com` 的 iframe 点 checkbox（`page.get_frame('@src:challenges.cloudflare.com')`，再找 `@type=checkbox` / `tag:input`）。
5. 拿到 token 后立刻用原客户端提交，需要时 URL-encode（token 含 `+` `.` `_` `-`）。

现成实现：`scripts/turnstile_token.py --url <站点页面> --sitekey <key>`，在 `xvfb-run -a` 下运行，stdout 只输出 token（日志走 stderr），调用方拿到后立即提交。脚本已带 WebGL 软件渲染参数，并在启动前打印 `webgl:` 探针结果。

## 无 GPU 容器：Turnstile 600010 的真正根因（WebGL renderer = SwiftShader）

云服务器/青龙容器里 Chromium 没有 GPU，Turnstile 的 `error-callback` 回 `600010`（generic challenge failure / bot behavior detected），widget 卡在「正在验证…」或点击后反复重置。**换 IP、换节点、改 UA、改时区都没用**，是 WebGL 指纹问题，而且分两层：

1. 容器 Chromium 默认 `gl:false`（`canvas.getContext('webgl')` 返回 null）。加 `--enable-unsafe-swiftshader` 只能让 WebGL 可用。
2. WebGL 可用之后 renderer 是 `ANGLE (Google, Vulkan 1.3.0 (SwiftShader Device (LLVM ...)), SwiftShader driver)`，Cloudflare 依然判机器人。**必须把 UNMASKED_VENDOR/RENDERER 伪装成正常显卡**。

已验证的修复（SeleniumBase UC）：

- 启动参数：`SB(uc=True, headless=False, swiftshader=True, chromium_arg="--no-sandbox,--enable-unsafe-swiftshader", extension_dir="<webglPatch 目录>")`。`swiftshader=True` 会加 `--use-gl=angle --use-angle=swiftshader-webgl`，`--enable-unsafe-swiftshader` 让 Chrome 137+ 真的启用软件 WebGL。
- 扩展（`assets/webglPatch/`）：MV3，content script `world: "MAIN"`、`all_frames: true`、`run_at: "document_start"`、`matches: ["<all_urls>"]`，覆写 `WebGLRenderingContext` 和 `WebGL2RenderingContext` 的 `getParameter`：37445/7936 返回 `Google Inc. (Intel)`，37446/7937 返回 `ANGLE (Intel, Mesa Intel(R) UHD Graphics 620 (KBL GT2), OpenGL 4.6)`。
- **必须用扩展注入，不要用 CDP `Page.addScriptToEvaluateOnNewDocument`**：Turnstile 的挑战页是跨域 OOPIF（challenges.cloudflare.com），CDP 注入进不去那个帧；`world: MAIN` 的扩展 content script 才会在 iframe 里执行。
- 探针：页面里 `canvas.getContext('webgl')` 拿 `WEBGL_debug_renderer_info` 的 `UNMASKED_RENDERER_WEBGL`，返回伪装串才算生效。生效后第一次点击就出 token（实测 730~773 字符），机房 IP 直连或 CF WARP 节点都能过。
- 反例：只加 `--enable-webgl --ignore-gpu-blocklist --enable-unsafe-swiftshader --use-gl=angle --use-angle=gl` 拿到 llvmpipe/SwiftShader 字符串仍会 600010；本机无 Mesa GLX，`--use-angle=gl` 甚至直接没 WebGL。别在这上面耗时间，直接上扩展伪装。
- 出 token 后页面内直接 fetch 调 API，最省事也最不容易被风控。

## 页面内 fetch 调 API（保持浏览器指纹）

页面已经过了 Turnstile，就不要用 Python requests 发目标站点的写请求：TLS 指纹（OpenSSL JA3 vs Chrome JA3）、HTTP/1.1 vs h2、缺 `sec-ch-ua*` / `sec-fetch-*` / `accept-language` 都和真实前端对不上。在页面里 fetch，DrissionPage 不会等 Promise，所以先写全局变量再轮询：

```python
def page_api(page, method, path, body=None, timeout=45):
    page.run_js("""(()=>{ window.__apiRes=null;
      fetch(%s,{method:%s,credentials:'include',
        headers:{'Content-Type':'application/json','Accept':'application/json, text/plain, */*'},
        body:%s})
        .then(r=>r.text().then(t=>{window.__apiRes={status:r.status,text:t}}))
        .catch(e=>{window.__apiRes={status:0,text:String(e)}}); })()""" % (
        json.dumps(path), json.dumps(method), json.dumps(body) if body is not None else "undefined"))
    t0 = time.time()
    while time.time() - t0 < timeout:
        raw = page.run_js("window.__apiRes?JSON.stringify(window.__apiRes):''", as_expr=True)
        if raw:
            return json.loads(raw)
        time.sleep(0.3)
    return {"status": -1, "text": "timeout"}
```

- `credentials:'include'` 让浏览器自动带 Cookie；HttpOnly 的 refresh cookie 用 `page.cookies()` 读取后存下来。
- 读响应要 `as_expr=True`，否则 DrissionPage 4.x 返回 `None`。

## widget 卡在 Verifying / 看不见 iframe 时

- Turnstile 的 widget iframe 现在挂在 **closed shadow root**（`attachShadow({mode:"closed"})`）里。`document.querySelectorAll('iframe')` 只会看到 Cloudflare 那个 1x1 的 JSD 探测 iframe（无 src 或指向 `/cdn-cgi/challenge-platform/scripts/jsd/...`），看不到真正带 `id=cf-chl-widget-*` 的验证 iframe——不要据此判断"组件没渲染"。用 CDP `DOM.getDocument(pierce=True)` 遍历 `shadowRoots` 拿 iframe 的 src；用 `Target.setAutoAttach(flatten=True)` 附到 `challenges.cloudflare.com` 的 session 里读 `document.body.innerText` 看挑战页状态。
- 判断卡点看 widget 视觉状态：卡在 "Verifying..." 且 `turnstile.getResponse()` 永远为空，通常是自动化指纹被识别（DrissionPage 走 CDP，容易被判）；能显示 "Verify you are human" 复选框才是正常起点。卡在 Verifying 时改试 **SeleniumBase UC 模式**：
  ```python
  from seleniumbase import SB
  with SB(uc=True, headless=False, binary_location="/usr/bin/chromium", chromium_arg="--no-sandbox") as sb:
      sb.uc_open_with_reconnect(url, reconnect_time=8)
      sb.uc_gui_click_captcha()   # PyAutoGUI 真实 X11 鼠标点击
  ```
  UC 模式用改过的 chromedriver，页面 `navigator.webdriver=false`。详见上面「方法 B（回退）」，完整模板 `scripts/sb_uc_turnstile.py`。容器里先装齐依赖：`pip install seleniumbase`、`seleniumbase install chromedriver`（会下载匹配当前 Chromium 的驱动到 `/usr/bin/chromedriver`）、`apt-get install -y xdotool scrot x11-utils python3-tk`（`uc_gui_click_captcha` 走 PyAutoGUI，缺 tkinter 会直接退出）。仍用 `xvfb-run -a --server-args="-screen 0 1920x1080x24"` 包住进程。
- 点击后变红 "Verification failed" 或一直「正在验证…」：先在页面里查 WebGL renderer，容器里 9 成是 WebGL 缺失或 SwiftShader 指纹（见「无 GPU 容器」一节），修好后机房 IP、CF WARP 节点也能过；IP 信誉只是次要因素。不要把 600010 当成换节点的理由。
- 代理求解器（Solver000 等）对这类站点可能直接报 `api.js 未加载`——是求解器那边的浏览器被站点 CSP/风控挡住，不是本地脚本参数问题；不要把同一个 sitekey 反复重试当排查。

## Pitfalls

- SeleniumBase UC 模式下 `sb.execute_script()` 在 `uc_open_with_reconnect` 之后会返回 `None`（它转给另一个 CDP tab 的 evaluate）；读 DOM 状态改用 `sb.driver.execute_script("return ...")`，`find_element` 找不到隐藏的 `cf-turnstile-response`（它等可见），用 `driver.execute_script` 读 value 或 `driver.find_elements(By.CSS_SELECTOR, ...)`。
- UC 模式下 `uc_gui_click_captcha()` 前先把 widget 展开（JS 把祖先 overflow 设 visible、iframe 设 300x65），否则点击可能落在被裁剪的区域。
- 站点把 Turnstile 放进前端页面，但后续 API 用 Python requests 发时，请求头和 TLS 指纹（HTTP/1.1 + OpenSSL JA3 vs 浏览器的 h2 + Chrome JA3，缺 sec-ch-ua / sec-fetch-* / accept-language）与真实浏览器明显不同。如果站点/CF 做风控，最稳的做法是让 API 也在同一个已过验证的页面里用 `fetch(..., {credentials:'include'})` 发（用 DrissionPage 写 `window.__res=null` 再轮询结果，避免等 Promise），这样 TLS、HTTP2、请求头、Cookie 全部和真实前端一致；HttpOnly 的 refresh cookie 用 `page.cookies()` 取。

- 容器里 Turnstile 一直报 `600010`（generic challenge failure / bot behavior detected）时，先查 WebGL 的 **renderer 字符串**，不只是有没有 WebGL：无 GPU 的 Chromium 默认 `getContext('webgl')` 返回 null；加了 `--enable-unsafe-swiftshader` 后 renderer 是 SwiftShader 仍会 600010。需要 `swiftshader=True` + `--enable-unsafe-swiftshader` + 用 `world: MAIN` 的扩展把 UNMASKED_RENDERER 改成正常显卡（`assets/webglPatch/`）。换 IP 或改 UA 都没用。
- Turnstile token 单次有效：同一个页面连续做多个需要 token 的请求时，用 `turnstile.reset(widgetId)` 后重新点复选框等新 token，不要复用旧值。
- New-API 系站点（`/api/status` 有 `turnstile_site_key`）的 `/api/verification`、`/api/user/register`、`/api/user/login` 都把 token 放在 `?turnstile=` 查询参数里（注册 body 里也带一份），一次注册要 2~3 个 token。

- 后续表单上的验证组件不要换成另一个求解器。KataBump 续期弹窗是 ALTCHA，提交时页面自己算；要求是留在已过 Cloudflare 的浏览器里，换 IP 或等被动 ALTCHA 会因出口 IP 被拒。
- 无头 Chrome 过不了 Turnstile。`BrowserConnectError` 是没套 Xvfb，不是选择器错了。
- DrissionPage 4.x 的 `page.run_js("表达式")` 返回 `None`，不是执行失败。读值必须 `page.run_js(expr, as_expr=True)`；`typeof window.turnstile` 这类探针用错写法会让人误判成脚本没加载。
- widget 的 `error-callback` 返回 `300030` 时先换一个干净容器重新 render 一次，再判断 sitekey/域名配错；单次报错不足以结论。
- 探针脚本跑完要从容器 `/tmp` 和本机工作区删掉，里面会带登录态页面。
