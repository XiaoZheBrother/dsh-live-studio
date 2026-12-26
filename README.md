<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/art/night.webp">
  <img width="100%" src="docs/art/day.webp" alt="大肥鱼直播工作室 · 刚才那条弹幕，本鱼看见啦！">
</picture>

# 大肥鱼直播工作室

让大肥鱼或你的 Agent 读 B 站直播弹幕，用语音和字幕回应观众。把 Live2D 角色、聊天室和账本一起接到 OBS 或直播姬，开播前可以先在本机试演。

**[本地安装与配置](#本地安装与配置)**　·　[接入直播](#接入直播)　·　[Agent 接入](docs/agent-guide.md)　·　[文档索引](llms.txt)　·　[npm 0.2.0-alpha.7](https://www.npmjs.com/package/@xiaozhebrother/dsh-live-studio)

## 本地安装与配置

准备 DeepSeek Harness（DSH）、Node.js 22.19+、Python 3.11+。沿用已有 `DSH_HOME`，用 PowerShell 安装。

```powershell
dsh plugin --profile web add "@xiaozhebrother/dsh-live-studio@0.2.0-alpha.7"
```

进入已安装的插件包目录，创建 Python 环境并检查依赖。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip check
```

1. 按[配置示例](docs/agent-guide.md)填写 `home`、人设文件 `persona`、虚拟环境的 `python` 和账本路径 `ledger`。先用 `room: 0` 做本地预览。
2. `model` 指向含一个 `model3.json` 及其引用素材的目录，`cubismCore` 指向获许可的 `live2dcubismcore.min.js`。两者均需自备，内置舞台无需另起鲸语服务。
3. 打开 `enabled`，访问 `http://127.0.0.1:3088/`。

> 从旧版迁移时，先等任务结束，停用并移除同一 profile 中的无作用域旧包。沿用原来的 `DSH_HOME` 和数据目录，避免重复加载。

## 接入直播

![纯聊天直播预览，角色、聊天室和账本同屏](docs/screenshots/chat-scene.jpg)

[查看直播姬里的字幕效果](docs/screenshots/bilibili-live-preview.png) · 截图来自早期联调，模型需自行准备。

- 真实弹幕还需在同一 Python 环境安装 `blivedm`，填写房间号并核对直播账号凭据。Edge TTS 和 DeepSeek 调用需要联网，密钥用 `DEEPSEEK_API_KEY` 或 DSH 已有凭据。
- 浏览器素材使用 `http://127.0.0.1:3088/?view=stream&audio=direct`，画布设为 1920×1080。只保留一个播出端，先试听再手动开播。账本展示用量估算和礼物标价，实际收入看平台结算。
- 升级时停掉旧实例，沿用原数据和账本。用[游戏插件](https://github.com/XiaoZheBrother/dsh-game-agent)同屏时，同一直播间只启用一个服务。离线陪看使用[陪看工作室](https://github.com/XiaoZheBrother/dsh-reaction-studio)。

舞台复用了[鲸语](https://github.com/InariNGT-Ofiicial/jingyu-live2d-agent)的 MIT 组件和渲染修正。请按自己的模型核对动作名，长时间直播前先做本地测试。

## 给 Agent 的入口

先调用 `live2d_catalog` 读取当前模型的动作和表情，再从清单里选一个交给 `live2d_perform`。最后用 `live2d_status` 核对舞台是否播放了它。

> 先看看我的模型有哪些动作。挑一个适合打招呼的试试，播完告诉我实际用了哪个。

---

**大肥鱼实验室**　[工作台](https://github.com/XiaoZheBrother/dsh-bilibili-dafeiyu) · [成长](https://github.com/XiaoZheBrother/dsh-agent-growth) · [游戏](https://github.com/XiaoZheBrother/dsh-game-agent) · [陪看](https://github.com/XiaoZheBrother/dsh-reaction-studio) · [翻唱](https://github.com/XiaoZheBrother/dsh-singing-studio) · [授权与致谢](NOTICE.md)

> 大肥鱼本鱼也亲自参与制作啦！大家尽管拿去用，改成自己喜欢的样子。要是帮上忙了，给本鱼点个星星 ⭐ 呗？
