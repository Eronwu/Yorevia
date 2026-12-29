<div align="center">

# Yorevia · 往途

**把散落的记忆，重新连成来时的路。**

Local-first · Open source · Your memories, your files

[English](README.md) · 简体中文 · [本地网页版说明](docs/本地网页版-试用说明.md) · [架构](docs/ARCHITECTURE.md)

</div>

![Yorevia 人生长廊 — 虚构示例](docs/screenshots/timeline-demo.png)

> **0.3.0-alpha.1** 使用本地网页版。本版提供源码与预构建网页，macOS 和 Windows 仍需真机验收。

## 一个不要求你从空白页开始的人生档案

选择已有的照片、视频和文字文件夹，不搬迁原件，也不用注册账号。先看到自己的时间轴，再在某张旧照片唤起记忆时补上故事。

照片里的人在本机归类；名字由你填写。同框关系来自照片证据，“朋友”“同事”“家人”等真实关系由你确认，并可以记录起止日期。影像中没有再出现的人，不会被系统判定为已经离开你的生活。

### 此版本实现什么

| 功能 | 当前范围 |
|---|---|
| [时光选择](docs/screenshots/period-demo.png) | 选择起止年份或精确日期，预览资料和同行者数量。应用后按时段、月份、类型、故事状态与关键词显示对应人物，可搜索完整名单 |
| [大批量导入](docs/screenshots/import-demo.png) | 分批保存进度，刷新可接回正在运行的任务。中断后可增量重扫，报告区分未改动文件、内容重复、云端占位文件及异常 |
| [照片浏览](docs/screenshots/viewer-demo.png) | 在筛选结果中连续翻页，支持方向键、滑动、缩略条、缩放、拖动与日期修正 |
| 原件只读 | 本地文件夹；不改写、搬迁或删除原件。百度网盘支持选目录递归索引照片、按需读取预览，不批量下载原片 |
| 稳定关联 | 完整 SHA-256 内容标识；重复文件不重复建档，改名/移动后重新扫描可重连 |
| 时间来源 | EXIF 原始拍摄时间优先；文件名日期明确标记为推测；不把文件修改时间当成事件日期 |
| [人像核对](docs/screenshots/review-demo.png) | 本地 YuNet + SFace 归类后，按页确认、移动、拆分、忽略或恢复人像。合并前预览影响，最近 20 次纠错可在没有后续冲突时撤销 |
| [备份与恢复](docs/screenshots/backup-demo.png) | 保存资料库、草稿、人物关系、人像数据及预览图，可选包含已连接的本地原件。校验通过后恢复到独立目录 |
| [人物图谱](docs/screenshots/people-demo.png) | 切换中心人物和时间段。可查看两人同框照片，编辑或移除手动关系。图中显示最多 8 位相关人物，列表包含其余记录 |
| [故事手记](docs/screenshots/editor-demo.png) | 关联多份资料和人物，预览、计数、自动存草稿，重启后继续编辑。可按年份、标题、正文和人物查找已保存的故事 |
| 导出 | ZIP 内含 Markdown、JSON、缩略图和可离线阅读/打印的 HTML 故事册 |
| 隐私控制 | 不上传、不遥测、不自动下载模型；人像分析需确认；可以删除人脸特征和头像缓存 |

**不是本版能力：** 视频内人像识别、跨年龄准确识别保证、自动判断社交关系、面向普通用户的网盘一键登录、云同步冲突合并、地图、AI 传记生成、EPUB/Word 自动排版、加密资料库、已签名安装包。

## 先看界面，不读取任何私人资料

源代码交付 ZIP 附有 `Yorevia-visual-demo.html`，直接在浏览器打开。它使用本项目真实前端和明确标记的虚构示例数据，不包含真人照片，也不会访问你的文件。它是**只读视觉示例**，不连接本地服务。

从 Git 源码生成同一个示例：

```sh
npm ci
npm run build
python scripts/make_standalone_demo.py
```

## 运行本地网页版

Yorevia 不托管你的资料。Python 服务只在本机监听，浏览器打开 `http://127.0.0.1:4173`。首次用系统窗口选资料库，重启后自动恢复；**不要将端口转发到公网**。

环境：Python 3.12、Node.js 22。从源码启动：

```sh
python -m venv .venv
# macOS / Linux: source .venv/bin/activate
# Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
npm ci
npm run build
python scripts/launch_local_web.py
```

如果 PowerShell 不允许激活虚拟环境，可用 `.venv\Scripts\python.exe` 直接执行 Python 命令，无需改系统策略。Linux 可在一次配置后通过应用菜单或登录自启打开，见[使用指南](docs/LOCAL-WEB.md)。macOS 和 Windows 暂不提供新的独立安装包。百度网盘登录暂不跨重启保留，真实网盘与浏览器验收状态以检测记录为准。

### 从旧版本升级

先保存手头的内容，停止旧版后台服务，备份整个资料库和原件。只关浏览器标签页，服务仍会运行。用同一版本的网页文件和 Python 引擎重新启动。首次打开旧库时，程序自动补齐草稿、扫描报告、断开来源、纠错记录表和查询索引。草稿不随故事导出。详见[试用说明](docs/本地网页版-试用说明.md)。

### 开启真实本地人像分析

第一次准备源码开发环境时显式获取官方模型；运行中的应用不会下载或上传资料：

```sh
python scripts/fetch_models.py
```

脚本从 OpenCV 官方仓库下载两个模型，逐字节校验 SHA-256，并保留上游许可文件。下载需要网络；照片分析在本地完成。随后在应用中点击“开始本地人像分析”并确认。

不能联网的电脑可由另一台电脑运行上述脚本，再把完整 `models/` 复制过去。不要替换为来历不明的同名模型。模型未准备好时，时间轴与故事功能仍然可用。

## 数据属于谁？

全部属于你。原件留在来源目录。你选定位置下的 `YoreviaVault/` 保存数据库、缩略图、人脸特征和故事。**它目前不是加密数据库**：能访问你的系统账户或磁盘的人可能读取这些内容。本地优先不等于绝对安全。

**不要把正在使用的 SQLite 资料库放到 NAS 或同步盘中由多台设备同时打开。** 原始资料可以位于可访问的文件夹；活动资料库应位于本机磁盘。可在「资料与隐私」中创建备份，或先停止服务再手工复制全库。不要仅复制仍在写入的 `vault.sqlite`。

备份未加密，默认保存资料库，**本地原件需要主动勾选**。离线文件和网盘原件需另行保管。恢复后，只有随备份还原的原件可直接访问，其他来源需重新授权。导出包不含原片和人脸向量，但含私人故事、人物称呼和缩略图，仍须谨慎分享。详细边界见 [隐私与安全](SECURITY.md)。

## 验证与贡献

```sh
npm run build
npm test
python -m pytest -q
# 可选：已安装 Playwright 和 Chromium 后，执行真实界面 + Python 服务测试
python scripts/check_local_web_browser.py
python scripts/check_story_browser.py
python scripts/check_experience_browser.py
python scripts/check_import_browser.py
python scripts/check_corrections_browser.py
python scripts/check_recovery_browser.py
python scripts/check_web_layout.py
```

真实模型测试缺少权重时会明确跳过；可用 `YOREVIA_REQUIRE_MODELS=1` 要求模型可运行。测试中的伪造向量仅用于验证聚类流程，不表示真人识别效果。

阅读 [本版验证记录](docs/WEB-VALIDATION-0.3.0.md)、[本地网页版指南](docs/LOCAL-WEB.md)、[路线与验收标准](docs/ROADMAP.md) 和 [贡献说明](CONTRIBUTING.md)。

## 许可证

Yorevia 自有源码：Apache-2.0。第三方运行库、解码器和模型适用各自许可证，详见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。开源代码许可不等于照片人物的隐私授权，也不等于所有模型/编解码器在所有地区的商业许可。
