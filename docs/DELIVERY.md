# Yorevia Web 0.3.0-alpha.1 试用包

## 先看界面

如果解压目录带有 `Yorevia-visual-demo.html`，可以直接打开。这个单文件示例仅使用虚构资料，离线只读。完整编辑和草稿恢复功能需要运行本机服务。

## 试用真实编辑流程

建议用测试目录和几张有备份的照片开始。首次使用和升级步骤见[本地网页版试用说明](本地网页版-试用说明.md)。

预构建包包含 `dist/`。使用 Python 3.12，从解压后的项目目录运行以下命令。macOS 和 Linux 如需指定版本，可将第一行中的 `python3` 换成 `python3.12`。

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python scripts/launch_local_web.py
```

Windows PowerShell 使用以下命令。

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe scripts/launch_local_web.py
```

从 Git 检出源码时，需先用 Node.js 22 运行 `npm ci` 和 `npm run build` 生成网页文件。Linux 和 Windows 的系统目录选择器依赖 Tk。可选人像模型按[中文 README](../README.zh-CN.md)单独下载并校验。

## 建议先试一次完整流程

1. 连接一份有日期的照片和一份无日期的文字。用导入摘要进入待确认列表，补日期后检查时间轴。
2. 按月份或类型筛选，打开照片，尝试方向键、双击放大和拖动。下面的缩略条可以直接选图。
3. 从照片发起故事，点「添加资料」再选一份文字。等草稿保存后刷新，继续写，预览并按 Ctrl 或 ⌘ 加 Enter 保存。
4. 点「时光选择」选两个年份，确认结果里只出现这段时光的同行者。只读示例也能体验日期选择和图谱。
5. 在本地测试库中打开人物的「核对人像」，试着确认、移动或忽略，再从「纠错记录」撤销。
6. 点「资料与隐私」中的「创建备份」，妥善存放整个备份文件夹。用「校验与恢复备份」还原到新目录，打开副本检查故事、草稿、人物和照片。

## 试用范围

- 网页访问地址为 `http://127.0.0.1:4173`。请勿公开转发端口。切换版本前请先保存并停止旧服务。
- 代码与预构建网页不含用户资料、登录令牌或模型权重。运行时会在用户选择的位置创建或打开本地资料库。
- 老版桌面源码供追溯。当前交付为本地网页和源码，尚未完成 macOS、Windows 真机验收。
- ZIP 故事导出不含草稿。可恢复的资料库备份默认不含原件，可选加入本地原件。离线文件和网盘原件需要另行备份。备份未加密，请保护好存储介质。
