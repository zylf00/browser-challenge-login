# browser-challenge-login (Hermes Agent skill)

Cloudflare Turnstile 登录/续期类任务的浏览器过验证流程（Hermes Agent skill）。
入口文档见 [SKILL.md](SKILL.md)。

- 方法 A（默认）：DrissionPage + turnstilePatch
- 方法 B（回退）：SeleniumBase UC + 真实鼠标点击 + 干净代理节点（只有方法 A 过不去时才用）
