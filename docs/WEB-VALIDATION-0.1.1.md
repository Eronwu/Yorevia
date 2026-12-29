# 本地网页版 0.1.1-alpha.1 验证记录

测试环境为云端 Linux、Node.js 22、Python 3.12 与 Chromium。使用临时资料库、合成图片及虚构故事。所有服务仅绑定回环地址。

## 已验证的范围

| 检查 | 结果 |
| --- | --- |
| 类型、编译和前端测试 | 严格类型检查与构建通过，13 项测试通过 |
| Python 核心测试 | 校验官方权重后，102 项通过，未跳过真实推理冒烟测试。环境中 anyio 的 pytest 插件有 1 条弃用警告 |
| 草稿存储 | 测试空标题、中文和换行、原库新增表、跨库保护、重复提交、过期版本、人物合并、引用失败回滚及导出排除 |
| 故事编辑 | Chromium 实测 Esc、关闭按钮、遮罩、放弃与保留、刷新、重启、模拟磁盘写入失败、关联资料以及双窗口编辑 |
| 首次使用 | 建库后直接选择原始文件夹。空库、仅有文字时不提示人像分析。中英文分别检查 320、390、820、1024、1420 像素宽度的导航名称、当前页、键盘焦点和横向溢出 |
| 本地服务 | 模拟目录选择与百度提供方，真实 HTTP 服务和文件读写。覆盖缩略图、详情、重启、离线时不新建空库和重新连接后恢复故事 |
| Linux 系统选择器 | 另在虚拟 X 显示器上操作真实 Tk 对话框，检查取消、中文和空格路径、选择原件、导入、恢复关联草稿及导出。确认测试原片字节不变 |
| 兼容性 | 使用模拟 IPC 检查双语切换、导出、故事原文、示例页面和历史界面入口。没有构建原生应用 |

## 复现步骤

在装有 Python 3.12 和 Node.js 22 的开发环境中，从项目根目录运行。人像模型下载是可选步骤。没有权重时，模型测试会明确跳过。

```sh
npm ci --ignore-scripts
npm run check
npm run build
npm test
python -m pip install -r requirements-dev.txt playwright
python -m playwright install chromium
python scripts/fetch_models.py
python -m pytest -q
python scripts/check_local_web_browser.py
python scripts/check_story_browser.py
python scripts/check_web_layout.py
python scripts/check_i18n_browser.py
```

上面的浏览器脚本注入测试目录或模拟原生 IPC。实际系统选择器需单独检查。启动本机服务并使用全新的测试配置和合成目录，先取消一次再建库，选择含中文与空格的原件目录。确认可辨识目录名、建库位置正确、原件未修改。再从照片写草稿，重启后保存并导出。

## 尚未验证

- macOS Safari、Windows、移动设备和实际屏幕阅读器。
- 真实百度账号授权、预览可用性及网络配额。
- 跨年人像分组准确率。模型推理测试只验证加载、输出形状和有限数值。
- 大容量资料库、异常断电、整库备份还原。自动保存只能保护已写入的数据，故事导出也不能用于完整恢复。
