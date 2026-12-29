# 参与 Yorevia

先读 README、架构、隐私边界与验证记录。优先补充缺失的真实平台/模型验收，而不是增加未经验证的宣传功能。

## 本地检查

```sh
python -m pip install -r requirements-dev.txt
npm ci
npm run check
npm run build
npm test
python -m pytest -q
```

浏览器 smoke 额外需要 Playwright 和 Chromium；用 `python scripts/check_local_web_browser.py` 连接真实 Python 本地服务，目录选择与测试素材均为模拟，不代表系统原生选择器验收。模型 smoke 需要校验通过的模型文件。不能因缺少模型而把 skip 写成 pass。

改动时间轴、照片、人物或故事时，运行 `python scripts/check_experience_browser.py`。涉及导入、备份或人物纠错时，分别运行 `python scripts/check_import_browser.py`、`python scripts/check_recovery_browser.py` 和 `python scripts/check_corrections_browser.py`。其他脚本、合成数据规模和本轮环境见[网页版验收记录](docs/WEB-VALIDATION-0.3.0.md)。

## 提交约定

- 不提交原件、用户故事、真实照片、人脸特征、数据库、访问令牌和已下载模型。
- 演示资料必须虚构或有清晰再分发授权；代码库截图目前仅含虚构示例。
- 人物、关系与故事数据迁移必须有测试；人工确认信息不得被重扫覆盖。
- UI 读取的路径不得直接绕过原生目录授权。避免开放通用 shell / 任意文件读取接口。
- 不把同框次数解释为关系亲疏，不把缺少照片解释为关系结束。
- 模型变化记录上游来源、固定校验值、许可、实际效果与回滚方案。
- 备份文件夹、恢复副本、临时复制目录及其校验清单都属于私人资料。使用合成数据测试，禁止提交这些目录。
- 小步提交，关联可复现问题；不要为赶进度关闭测试或伪造跨平台验收状态。

当前前端为严格 TypeScript + DOM/SVG。可讨论 React/D3 迁移，但避免同时重写持久化层和 UI。
