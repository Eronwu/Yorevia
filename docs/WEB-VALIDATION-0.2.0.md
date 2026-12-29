# Yorevia Web 0.2.0-alpha.1 验证记录

2026-12-29，在 Linux 云开发环境使用 Python 3.12.14、Node.js 22、Chromium 156 验证。浏览器连接只监听本机回环地址的 Python 服务，资料库为临时 SQLite 文件。使用合成照片、虚构人物和测试故事，未访问个人资料库或真实网盘账号。

## 跨页面试用

| 体验 | 已检查的行为 |
|---|---|
| [人生长廊](screenshots/timeline-demo.png) | 导入摘要、待确认列表、年份与月份、类型、故事状态、搜索、正倒序、空结果、清除条件、补日期和返回位置 |
| [照片浏览](screenshots/viewer-demo.png) | 从第 60 项翻到第 61 项，缩略条与方向键、滑动、放大与拖动、延迟响应、日期修正、键盘焦点恢复 |
| [人物图谱](screenshots/people-demo.png) | 中心人物、年份、图层、同框计数与照片跳转、关系起止日期、没有照片的年份、编辑和移除、长名字与空名字 |
| [故事编辑](screenshots/editor-demo.png) | 多资料与人物选择、只选资料的草稿、预览、快捷键、重载与重启、写入失败、编辑冲突、提交后回到原位置 |
| [故事手记](screenshots/stories-demo.png) | 封面、年份、标题、正文与人物搜索，继续草稿、修改已保存故事，导出快照排除草稿 |

体验脚本使用 69 份资料和 7 位虚构人物。浏览器检查覆盖简体中文和英文，窄屏与桌面视口包括 320、390、820、1024、1420 像素。窗口宽度与指针事件模拟无法代替真机触摸验收。截图中编辑器来自可写的本地服务，其余来自离线示例。

## 构建与回归

- TypeScript 检查和构建通过。前端 20 项测试通过。开启模型必测后，Python 118 项测试通过，未跳过。已校验的 YuNet 和 SFace 权重能加载，空白图检测及特征向量数值检查通过。尚未测量真实身份误合并和漏合并率。
- 六组 Chromium 脚本覆盖本地服务、草稿恢复、四个主要页面、双语布局、离线示例与旧接口兼容。自动化脚本提供目录选择结果。网盘使用模拟提供方，检查递归索引和按需小图、详情图请求。
- 从 Git 提交的干净目录安装依赖并构建，核对预构建网页后解压交付包。另在 Linux 虚拟显示器上操作真实 Tk 系统目录对话框，检查取消、含中文与空格的路径、导入、草稿重载和导出。原图字节保持不变。
- 用 0.1.1 交付包建立旧库和本机配置，创建一个含两份资料、两位人物、手动关系、原故事和续写草稿的样本。停止旧进程并备份后，在 0.2.0 解压包中打开该库，通过浏览器恢复引用并保存。原故事 ID 和资料库 ID 保留，四个索引已补齐，SQLite 完整性及外键检查通过。
- 多标签页同时打开旧库的人物、照片和设置页，在另一个标签页切换到含相同照片与人物 ID 的不同资料库。旧页无法改名、改日期、导出或清除新库的人像数据。检查新库内容和导出目录，确认未写入。
- 单文件示例可离线查看虚构资料，无法写入故事或打开本机资料库。可写试用步骤见[交付说明](DELIVERY.md)。

复现时用 Python 3.12 进入独立虚拟环境。以下命令会下载测试依赖、Chromium 和可选模型，模型必测需要联网下载或事先准备已校验的权重。已有 Chromium 时，可跳过浏览器下载，向各检查脚本传入 `--chromium /path/to/chromium`。

```sh
python -m pip install -r requirements-dev.txt playwright
python -m playwright install chromium
npm ci --ignore-scripts
npm run check
npm run build
npm test
python scripts/fetch_models.py
YOREVIA_REQUIRE_MODELS=1 python -m pytest -q
python scripts/make_standalone_demo.py
python scripts/check_local_web_browser.py
python scripts/check_story_browser.py
python scripts/check_experience_browser.py
python scripts/check_web_layout.py
python scripts/check_i18n_browser.py
python scripts/check_browser.py
python scripts/bench_web_queries.py
```

## 合成查询耗时

`scripts/bench_web_queries.py` 在临时库内建立 100 个人物、每 10 条资料中 9 张照片和 1 条文字、每张照片两条人像记录、每 40 条资料一篇故事。每项连续执行三次取中位数，单位为毫秒。下表记录本机的一轮结果。

| 操作 | 1 万条 | 10 万条 |
|---|---:|---:|
| 时间轴首屏及月份汇总 | 8.34 | 41.86 |
| 已关联故事 | 6.71 | 50.81 |
| 二人同框 | 2.95 | 26.86 |
| 关键词检索 | 13.88 | 101.12 |
| 读取第二页 | 4.50 | 17.06 |
| 人物列表 | 11.89 | 147.23 |
| 单个人物图谱 | 13.01 | 171.60 |
| 故事列表及封面引用 | 2.16 | 16.96 |

测试只计 Python 查询方法耗时。数据使用短文本和占位特征，未计入真实文件遍历、模型识别、照片解码、网络传输或界面绘制。结果会随硬件、数据分布与缓存变化。

## 下一步验收

1. 从备份恢复授权的真实资料库，核对草稿、多资料引用、关系、原件可用性与中断恢复。
2. 在 macOS、Windows、真实触屏设备上验证选目录、快捷键、跨页滑动、保存与重启，另行验证真实网盘授权和预览。
3. 在得到授权的大型照片集上测首扫、重扫、峰值内存、人像纠错与跨年龄识别质量。模型权重和真实用户数据不进入代码仓库。

上一版记录见 [0.1.1 Web 验证](WEB-VALIDATION-0.1.1.md)。
