# Agent Office

> 看多端 AI Agent 同屋上班，把每一笔 Token 账算清楚。（原 Codex Office）

中文 · [English](README.en.md) · [使用指南](docs/usage.zh-CN.md) · [版本下载](https://github.com/kjwlegend/agent-office/releases) · [MIT](LICENSE)

**在一个本地工作台里，统一聚合主流 AI Agent 工具的协作动态与 Token 用量——从 2D 像素工作室到 3D 办公室，让分散在终端与 IDE 里的 AI 同事清晰可见。**

Agent Office 以纯只读方式自动发现本机 **Codex、Claude Code、Gemini CLI、Antigravity、Cursor、OpenCode、Oh My Pi、pi、DeepSeek Harness、Grok、ZCode 与 MiniMax Code** 的默认本地记录，将多个 AI Agent、会话与子代理放进可交互的 **2D 像素工坊**与 **3D 办公室**，并按工具、项目、**10 大模型家族（GPT / Claude / Gemini / Grok / Step / DeepSeek / GLM / Kimi / Qwen / MiniMax）**、具体模型与时间维度给出透明可核对的 API 等价估算与缓存分析。

## 支持的 AI Agent 工具

启动时自动扫描以下默认本地目录（纯只读，无需额外 API Key、无需注册账号、不上传任何对话正文）：

| Agent 工具 | 自动发现路径 | 用量与计价统计 | 可视化办公室 / 子代理图谱 |
| --- | --- | --- | --- |
| **Codex** (OpenAI) | `~/.codex`（支持 `CODEX_HOME`） | Token、缓存读取、API 等价估算 | 主 Agent、Subagents、业务委派与 `codex://` 跳转 |
| **Claude Code** (Anthropic) | `~/.claude`、`~/.config/claude` | Token、缓存读/写、流式去重与计价 | 主会话、Subagents 与角色元数据 |
| **Gemini CLI** (Google) | `~/.gemini` | Token、缓存读取与计价 | 会话活动与项目映射 |
| **Antigravity** (Google) | `~/.gemini/antigravity`、`~/.gemini/antigravity-cli` | Token、缓存读取、Neon/Hydrogen 模型计价 | 主会话、Subagent 派发关系与实时状态 |
| **Cursor** | `~/.cursor` | 本地 Agent 转录与追踪数据统计 | 会话活动与项目映射 |
| **OpenCode** | `~/.local/share/opencode` | SQLite 会话与 Token 用量统计 | 会话活动与项目映射 |
| **Oh My Pi** | `~/.omp` | JSONL 会话、缓存读/写、推理 Token 与跨供应商计价 | 会话活动、父子会话关系与项目映射 |
| **pi** | `~/.pi` | JSONL 会话、`usage`/`compaction` 事件与跨供应商计价 | 会话活动、父子会话关系与项目映射 |
| **DeepSeek Harness** | `~/.dsh` | 多帧 `.jsonl.zstd` / `.jsonl` 流式解析与投影缓存 | 会话活动、推理等级与项目映射 |
| **Grok** (xAI) | `~/.grok` | 会话流、`signals.json` 与 `unified.jsonl` 去重统计 | 会话活动与项目映射 |
| **ZCode** (Zhipu) | `~/.zcode` | 会话与 CLI 执行记录（JSON / JSONL）与 GLM 等计价 | 会话活动与项目映射 |
| **MiniMax Code** (MiniMax) | `~/.minimax`（支持 `MINIMAX_CODE_HOME` / `MINIMAX_HOME`） | `v2/sqlite/runtime-state.sqlite` WAL 增量 Token、缓存读取与 MiniMax 全系计价 | 主会话、Task 子代理派发关系、实时执行/等待状态与像素/3D 专属主题 |

## 全新 2D 像素工坊：多 Agent 同屋协作与角色对话

![Agent Office 2D 像素工坊（暖木工坊），使用虚构项目与多工具 Agent 演示](docs/images/pixel-cozy.zh-CN.png)

全新推出的 **2D 像素工坊（Pixel Studio）** 让不同工具的 AI 同事穿上各自配色制服，在同一间像素工作室里协同推进项目：

- **三套可切换像素画风**：
  - **暖木工坊（Cozy Studio）**：暖木地板、爱迪生小彩灯、飘云窗景、咖啡吧台蒸汽与复古街机台。
  - **赛博夜班（Cyber Night）**：深蓝霓虹灯带、星空夜景、赛博脉冲光效与深色毛玻璃 HUD。
  - **森系庭院（Garden Loft）**：清新木纹、垂藤樱花装饰与随风飘落的像素花瓣。
- **角色结对对话与办公室电台**：AI 同事会根据真实项目、模型与跨工具协作关系主动展开双语结对对话（附金色虚线信号光球弧线），可随时点击「触发对话」或展开「办公室对话电台」查看记录并一键聚焦对应角色。
- **生动细节与互动彩蛋**：Antigravity 角色自带悬浮反重力光环、主 Agent 配备双屏工位、人类 / 奶牛 / 马像素形象自由定制、机柜 LED 与实时像素挂钟动态运行，还有会自主巡逻并可点击互动的**办公室橘猫**。
- **多工具筛选条**：画布左下角一键按 Codex / Claude Code / Gemini CLI / Antigravity / Cursor / OpenCode 筛选工位。

![Agent Office 2D 像素工坊（赛博夜班与办公室对话电台），使用虚构数据演示](docs/images/pixel-cyber.zh-CN.png)

## 3D 办公室、单人隔间与关系图

![Agent Office 3D 虚拟办公室，使用虚构项目与多工具 Agent 演示](docs/images/office.zh-CN.png)

除像素工坊外，工作台继续保留并升级了 **3D 办公室**、**单人隔间（趣味监狱主题）** 与 **2D 组织关系图**，全面集成多工具彩色徽标、自适应画质、关系连线追踪、「需要我处理」待办队列与浏览器内外观自定义。

## 现代化用量看板：把每一笔多端 Token 账算清楚

![Agent Office 用量总览，使用虚构多工具数据演示](docs/images/overview.zh-CN.png)

工作台的用量页面共用日期、工具、项目和模型筛选。视频解析可独立使用。

| 功能页面 | 核心价值 |
| --- | --- |
| **用量总览** | 一屏掌握 API 等价估算、总 Token（含缓存/输出微构成条）、模型续跑、缓存命中率环形图、**多 Agent 工具分布**卡片与带平滑曲线的每日趋势图。 |
| **订阅与额度** | 自动读取 Codex `rate_limits` 与官方 Antigravity CLI（`agy`）配额，支持多窗口倒计时、历史多周期实测容量校准与剩余可消耗 Token 预估，并集成 S3 / R2 / 阿里云 OSS 多设备聚合面板。 |
| **Agent 画布** | 在 2D 像素工坊、3D 办公室、单人隔间和 2D 关系图之间无缝切换，实时追踪跨工具协作、角色对话与待确认任务。 |
| **项目投入与详情** | 展示活跃项目汇总、各项目使用的多工具胶囊标签与趋势微图，下钻查看单项目每日趋势与模型构成。 |
| **模型使用** | 顶部提供 **10 大模型家族（GPT / Claude / Gemini / Grok / Step / DeepSeek / GLM / Kimi / Qwen / MiniMax）** 分布条与交互筛选胶囊，对比跨家族用量、占比、计价覆盖与主/子代理分工。 |
| **探索分析** | 内置「工具对比」「模型家族」「设备对比」等 9 个快捷视图，支持 **20 个维度**（含设备、Agent 工具、模型家族、模型供应商、推理等级、热力图等）与图表/表格自由切换。 |
| **视频解析** | 粘贴分享链接，按清晰度查看媒体地址，试播或保存到本机。音视频分轨时可合并下载。 |
| **数据与口径** | 一览 12 大本地 Agent 工具接入状态与默认扫描目录，完整呈现计价覆盖率、未计价模型与透明计算公式。 |

*以上预览图均使用虚构项目（Coffee Shop / Orbit Notes）、虚构 Agent 与合成用量数据生成。*

## v0.5.13 主要更新

- [视频解析](http://127.0.0.1:8766/codex-usage-report.html#page=video)左侧集中操作，右侧常驻本机播放器。选好清晰度后可比较可用编码的文件大小，服务器由工作台自动选择。
- 首次保存弹出系统目录选择窗口，之后沿用上次的目录，点击 **更改** 可以重新选择。保存成功后播放器自动载入本机 MP4。

## v0.5.12 主要更新

- 工具可以直接切换，项目和模型支持搜索。已选条件可单独移除，顶部区分用量更新时间与 Agent 观察时间。

## v0.5.11 主要更新

- [视频解析](http://127.0.0.1:8766/codex-usage-report.html#page=video)分别识别抖音的平台下载设置和公开播放线路。若平台下载已关闭，但公开播放器仍有可读取的清晰度，页面会标明来源，支持复制播放地址和试播。此时不列出“平台下载版”。
- 工作台直接检查抖音公开信息，不会自动把作品交给其他解析网站。仅保存你有权使用的内容。详见[使用指南](docs/usage.zh-CN.md#视频解析与下载)。

## v0.5.10 主要更新

- [视频解析](http://127.0.0.1:8766/codex-usage-report.html#page=video)增加了 YouTube 免登录下载选项。能读取公开信息、原站未给出媒体地址且符合条件时，可手动选择 480p、720p 或 1080p。点击下载后才把去掉分享参数的作品链接交给 [Yoink](https://yoink.tools/)。
- 保存前核对 MP4 文件、分辨率和解码结果。若所选画质与实测不符，页面显示实际尺寸并丢弃文件。保存后可试播或复制本机播放链接。第三方下载不会提供 YouTube CDN 直链。详见[视频下载指南](docs/usage.zh-CN.md#视频解析与下载)。

## v0.5.9 主要更新

- [视频解析](http://127.0.0.1:8766/codex-usage-report.html#page=video)识别 YouTube 观看链接、短链、Shorts 和嵌入链接，区分访客验证、作品信息与可用的媒体地址。原站要求验证时，工作台不会将播放页当作下载链接。
- 该版本曾提供公开授权副本查询，v0.5.10 已从视频解析页面移除该入口。

## v0.5.8 主要更新

- [视频解析](http://127.0.0.1:8766/codex-usage-report.html#page=video)按源站提供的清晰度展示分辨率、编码、大小和媒体地址。选中后可试播或下载到 `~/Downloads/Codex Office/`。已移除页面中的平台播放器。
- 下载前检查媒体文件头，保存前使用 ffprobe 校验文件。遇到音视频分轨时，可用 FFmpeg 合并。环境依赖和适用范围见[使用指南](docs/usage.zh-CN.md#视频解析与下载)。

## v0.5.7 主要更新

- [视频解析](http://127.0.0.1:8766/codex-usage-report.html#page=video)接入抖音、哔哩哔哩、YouTube 和 TikTok 的官方播放器。勾选 **优先平台播放** 可跳过直连试播。登录和授权在原平台完成。
- 新增本机媒体转发和公网样片自检。仅为工作台已解析的媒体和固定测试片创建临时转发地址。视频号和小红书部分短链可在本机生成二维码，供手机打开。

## v0.5.6 主要更新

- 新增[本地视频解析](http://127.0.0.1:8766/codex-usage-report.html#page=video)。可选择媒体线路、复制地址、检查跳转或播放本机测试片。平台可能只返回预览页或要求登录。

## v0.5.5 主要更新

- 修复 Codex 长线程切换日志时重复计入历史用量的问题。首次完整扫描会重新计算本地 Token 与 API 等价估算。

## v0.5.4 主要更新

- **修复后台常驻服务脱离终端后触发 `Failed to fetch` 的问题**：当本地工作台服务在后台长期运行、其标准错误终端（PTY/管道）关闭后，旧版 HTTP 处理器在返回 `202`（`POST /api/cloud-sync` / `POST /api/usage-refresh`）或 `403 / 404` 前写访问日志会抛出 `OSError (EIO / EPIPE)`，导致连接被空包断开、浏览器显示「云端同步失败：Failed to fetch」。现已全面隔离日志写入异常、静默 `202` 响应并在提前返回 `403/404` 前排空小请求体。

## v0.5.3 主要更新

- **新增 GPT-6.3 计价模型**：在 `pricing.json` 补全 `gpt-6.3-astra`（及 `gpt-6.3` 别名）的 2026 官方标准价、缓存读取/写入与 272K 长上下文分段计价（short `$8 / $0.4 / $10 / $40`；long `$16 / $0.8 / $20 / $60`）。
- **云端同步稳定性与并发修复**：
  - 修复 macOS/Windows 环境下因环境变量含 `NO_PROXY` 或 `LOCAL_PROXY` 导致 Python `urllib` 短路忽略系统 HTTP/HTTPS 代理的问题，并支持 `cloud_sync.proxy` 显式覆盖与瞬断/5xx 自动重试；
  - 为 `usage.sqlite3` 增加 30 秒 `busy_timeout`，并串行化「更新用量」与「立即云同步」后台任务，消除并发写锁冲突与报错截断；
  - 订阅页「立即云同步」支持 403 令牌失效自动刷新重试、网络抖动轮询恢复以及历史失败状态展示。

## v0.5.2 主要更新

- **新增 MiniMax 供应商与 MiniMax Code（`~/.minimax`）全链路支持**：
  - 自动只读增量扫描 `~/.minimax/v2/sqlite/runtime-state.sqlite`（WAL 感知、`local_runtime_token_usage` 增量追加与精确加性缓存 Token 归一化），覆盖主 Agent（`mavis`）与子代理任务（`worker` / `explore` / `verifier`）；
  - 完整接入 **MiniMax 模型家族**（升级至 **10 大模型家族**、**12 大 AI Agent 工具**），内置 `MiniMax-M4`、`MiniMax-M3.1-Flash`、`MiniMax-M3`（含 512K 长上下文分段）、`MiniMax-M2.7 / M2.5 / M2.1 / M2 / M1 / Text-01` 官方标准与缓存读取参考价格；
  - 实时接入 2D 像素工坊与 3D 办公室（玫瑰红专属视觉主题、`parent_session_id` 原生子代理连线、活跃回合锁 / 问卷等待 / 子代理等待状态观测）。
- **总览「订阅额度速览」双窗口呈现（7 天为主、5 小时同显）**：每张订阅速览卡优先突出展示 **7 天窗口** 剩余占比、进度条、重置倒计时与估算剩余 Token，同时在下方紧贴呈现 **5 小时窗口** 辅助条。

## 快速开始

需要 **Python 3.10+**、可用的时区数据与现代浏览器。启动后会自动只读扫描本机已安装的 Agent 工具记录；3D 场景使用 WebGL2，默认 2D 像素工坊与关系图无需 WebGL2 即可流畅运行。

```bash
git clone https://github.com/kjwlegend/agent-office.git
cd agent-office
cp config.example.json config.json
python3 codex_usage.py serve --port 8766
```

打开 [http://127.0.0.1:8766/codex-usage-report.html](http://127.0.0.1:8766/codex-usage-report.html)。启动时会自动增量扫描并生成最近 30 天的报表，再提供本地工作台服务；保持终端运行，按 `Ctrl+C` 停止。

示例配置使用 `Asia/Shanghai` 时区，可按需要修改；再次启动时沿用已有的 `config.json`。macOS 用户完成配置后，也可双击 `run-workspace.command` 启动办公室，或用 `run-dashboard.command` 生成离线报表。

## 开发与贡献

项目使用 Python 标准库、原生 HTML / CSS / JavaScript 与本地打包的 Three.js，离线 HTML 同样完整可用。欢迎改进多工具适配、像素/3D 场景动效、报表分析与双语体验。

[测试与预览图生成](tests/README.md) · [Blender 资产制作](assets/blender/README.md) · [Three.js 构建](dashboard/vendor/README.md)

## 许可证

[MIT License](LICENSE)。Three.js 使用[上游 MIT 许可证](dashboard/vendor/three-LICENSE.txt)。Agent Office 是独立社区项目，与 OpenAI、Anthropic 或 Google 无官方隶属关系。
