# browser-challenge-login (Hermes Agent skill)

Cloudflare Turnstile 登录/续期类任务的浏览器过验证流程（Hermes Agent skill）。
入口文档见 [SKILL.md](SKILL.md)。

- 方法 A（默认）：DrissionPage + turnstilePatch（turnstile-bypass）
- 方法 B（回退）：SeleniumBase UC + 真实鼠标点击 + 干净代理节点（方法 A 过不去时才用）
- 方法 C（备选）：agent-browser-cli lane（需 agent-browser-cli + Node，且 Chrome 已加载扩展）
- 方法 D（付费兜底）：YesCaptcha
- 不适用：FlareSolverr（只解 interstitial，不解表单 widget）

## 无 GPU 容器 600010

Turnstile 在无 GPU 容器里报 600010 时，根因是 WebGL 指纹（无 WebGL 或 renderer 为 SwiftShader），不是 IP。
用 `assets/webglPatch/` 扩展把 UNMASKED_RENDERER 伪装成正常显卡，并配合 `swiftshader=True` + `--enable-unsafe-swiftshader`，详见 SKILL.md「无 GPU 容器」一节。
