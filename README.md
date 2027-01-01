## katabump 自动续期（GitHub Actions）

这是一个基于 GitHub Actions 的自动化脚本，用于定时登录自动续期 [katabump](https://dashboard.katabump.com) 应用。

有 Cloudflare 盾。工作流会在 Windows runner 上安装 Cloudflare WARP，注册新身份后以本地 SOCKS5 代理访问。不再使用 sing-box，也不需要 NODE_LINK。WARP 出口不保证每次都能过盾，失败后重跑会重新注册并更换 IP。

━━━━━━━━━━━━━━━━━━━━━━

Secrets 配置说明

| Secret 名称        | 是否必填 | 说明                                         |
|--------------------|----------|----------------------------------------------|
| KATABUMP_EMAIL     | 必填     | katabump 登录邮箱                            |
| KATABUMP_PASSWORD  | 必填     | katabump 登录密码                            |
| TG_BOT_TOKEN       | 可选     | Telegram Bot Token（用于发送通知）           |
| TG_CHAT_ID         | 可选     | Telegram Chat ID（接收通知的用户或群组 ID）  |

━━━━━━━━━━━━━━━━━━━━━━

### 代理

`setup_proxy.ps1` 使用官方 WARP 客户端，连接流程与 Wispbyte 相同：

`warp-cli --accept-tos disconnect` → `registration delete` → `registration new` → `connect`

Windows runner 使用 proxy 模式，监听 `socks5://127.0.0.1:40000`，并写入 `IS_PROXY` / `PROXY_SERVER`。`app.py` 的登录和续期逻辑不变。代理安装失败时该步骤允许继续，脚本会直连。

### 注意事项

- cron 时间根据自己的服务到期时间的前一天来修改
