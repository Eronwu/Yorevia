# Yorevia Web 0.3.0-alpha.1 验证记录

2026-12-29 在 Linux 云端工作区执行。使用临时资料库、合成图片、虚构人物和模拟网盘。所有读写发生在本机回环服务和临时目录内。分支为 `feat/web-0.3.0`，沿用 0.2 的本地网页版运行方式。参见[试用说明](本地网页版-试用说明.md)和[交付包启动方法](DELIVERY.md)。

## 验证了什么

| 场景 | 检查 |
|---|---|
| [时光选择](screenshots/period-demo.png) | 年份区间、单日及末日 23:59:59、反向选年份、无效起止日、未知日期、无匹配结果和取消。只读示例中 2016 至 2020 年对应 4 份资料、4 位同行者 |
| [时光同行者](screenshots/companions-demo.png) | 全量筛选后按不同影像计数。组合月份、关键词和故事条件。22 人同框时搜索和翻页保留原有筛选。隐藏的人像不计入。手动关系可以独立于照片出现 |
| [导入](screenshots/import-demo.png) | 生成 1,200 张不同照片。测试进程在处理第 80 份后暂停，以便刷新、取消、重启。增量重扫后新增 1,120 份，跳过 80 份，另识别一份重复文件。再加入损坏图片、清除后执行完整校验。单元测试另覆盖异常退出和不完整目录遍历 |
| [核对人像](screenshots/review-demo.png) | 24 张分页、整页选择、查看原照片、批量确认、移入已有分组、拆为新人物、忽略和恢复。后端验证超过 100 张的分页及失效选择整笔回滚 |
| [合并与撤销](screenshots/merge-demo.png) | 合并方向、同框提醒、直接关系移除、第三方关系、故事及草稿引用去重。重启和恢复备份后撤销。若拆分后已补写人物资料、关系、故事等，撤销会阻止覆盖。清除人像数据一并清除历史 |
| [备份与恢复](screenshots/backup-demo.png) | 两种备份模式、同时编辑故事、校验后篡改、缺文件、符号链接、取消、空间不足、整库校验、已断开的旧来源与重新连接。新配置无当前库时可从欢迎页恢复。每次还原创建独立副本 |
| 资料库保护 | 分别从父目录及库目录尝试打开缺失、截断、错误格式和空数据库。不会静默创建替代库，当前会话保留。旧格式备份缺少可选索引和纠错表时可升级 |
| 本地分析 | 固定哈希的 YuNet 和 SFace 加载、空白图检测与 128 维特征推理。人像多组、跨批次纠错、误检、同框去重和失败回滚使用模拟向量。原件已变化时停止对该文件的分析 |

## 规模测试

下表记录同一云端环境的样本结果。计时排除创建测试源文件和清理目录。系统缓存、共享 CPU 和磁盘负载会改变结果。纯色合成 JPEG 非常小，尤其适合检查文件数量、索引与恢复完整性。请勿据此估计手机原片、HEIC、RAW、视频或移动硬盘的导入速度。

| 合成 JPEG | 首次导入 | 未改动复扫 | 导入进程峰值 RSS |
|---|---:|---:|---:|
| 500 张，1920 × 1080，分目录 | 35.74 秒 | 0.04 秒 | 57.9 MiB |
| 10,000 张，160 × 90，分目录 | 10.58 秒 | 0.91 秒 | 22.5 MiB |
| 100,000 张，160 × 90，单目录，首轮全流程 | 96.96 秒 | 7.05 秒 | 22.0 MiB |
| 100,000 张，160 × 90，单目录，增加日期索引后复测 | 117.02 秒 | 9.27 秒 | 22.5 MiB |

- 复测中，100,000 份原件、100,000 张缩略图、数据库和标识文件共 200,002 个文件。清单统计有效载荷 214,771,015 字节，另有清单和校验索引。备份含创建后自检用时 69.53 秒，独立校验 22.35 秒，恢复含重新校验 39.47 秒。
- 恢复结束后额外用 12.86 秒复查目标目录。逐个重算全部 100,000 份原件的内容摘要并比对资料 ID，逐字节比较每张缩略图，检查 SQLite 完整性和外键，全部通过。首轮计时分别为 55.43、15.44 和 47.72 秒，当时只抽查还原后的预览和位置。
- 另一组纯数据库测试使用 10 万份资料、18 万条人像和 100 人。三次调用的中位耗时为首屏含月份及同行者 151.27 毫秒、指定时段 80.91 毫秒、第二页 29.31 毫秒、焦点图谱 232.08 毫秒。这些数字不含浏览器绘制、网络或缩略图解码。
- 用同一个模拟向量给已有一万条成员记录的分组追加 1,000 张人像。在同一环境逐次重读全组时用时 33.90 秒，改为按任务加载和增量更新后为 2.30 秒，独立脚本复跑 1.90 秒。该测试包含分组与写入，不含真人模型推理，不能推断真实识别效果。

## 如何复现

使用 Python 3.12、Node.js 22 和 Chromium。按项目说明准备依赖，完整模型检查需另行下载经校验的权重。构建与浏览器脚本在仓库根目录运行。

```sh
npm ci --ignore-scripts
npm run check
npm run build
npm test
python -m pip install -r requirements-dev.txt playwright
python -m playwright install chromium
python scripts/fetch_models.py
YOREVIA_REQUIRE_MODELS=1 python -m pytest -q
python scripts/check_local_web_browser.py
python scripts/check_import_browser.py
python scripts/check_recovery_browser.py
python scripts/check_corrections_browser.py
python scripts/check_experience_browser.py
python scripts/check_story_browser.py
python scripts/check_i18n_browser.py
python scripts/check_web_layout.py
python scripts/check_browser.py
python scripts/bench_web_queries.py
python scripts/bench_face_groups.py
python scripts/bench_import.py --count 500 --width 1920 --height 1080
python scripts/bench_import.py --count 10000
python scripts/bench_import.py --count 100000 --flat --round-trip
```

浏览器脚本可以传入 `--chromium /path/to/chromium`。大样本往返测试会同时创建源文件、资料库、备份和恢复副本，请确保临时目录有足够空间及文件节点。

## 试用边界

- 备份为未加密的目录。摘要用于检测损坏，不能证明来源。仅从可信副本恢复。原件默认不包含，勾选后仅复制本地可用文件，离线文件与网盘原件需另行备份。
- 续扫重新遍历来源，按文件大小和修改时间跳过未改动文件。同大小、同时间的内容替换要用「校验全部」。无法保证在单个原生解码操作中即时取消。
- 未使用个人相册，未评估跨年龄、侧脸或低质照片的身份准确率。模型仅提供分组建议，真实关系由用户填写。
- 窄屏为桌面 Chromium 视窗模拟。macOS、Windows、真实手机、真实百度网盘和实际外接盘仍需分别验收。
