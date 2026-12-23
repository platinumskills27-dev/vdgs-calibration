# Calibration 工程规范

工程根目录是包含 [runtime/calibrate.py](runtime/calibrate.py) 的 Git 工作区。标定参数、坐标定义和使用示例见 [README](README.md)。以下约定将 pstack 的只读调查、操作边界和结果验证原则应用到本项目。

## 修改前

- 先确认任务涉及推理、独立验证、报告或交付中的哪一步。检查 Git 差异，保留已有修改。
- 推理只依赖 `runtime/` 下的 `calibrate.py`、`vision.py`、`sensors.json`、`fleet30.json` 和 `stand_library.json` 这五个项目文件。保持真值、PCAP 和验证结果与推理输入隔离。
- `runtime.calibrate.fingerprint()` 读取上述五个文件的原始字节。只调整空白也会改变指纹。记录所用 Git 提交、机位映射和指纹，保留历史验收清单。
- 本地可选用 pstack 的 `$how` 追踪入口和文件读写。项目级技能位于 `.agents/skills/` 时优先使用。没有安装 pstack 时，可直接执行下列检查。

## 运行与交付

1. 从仓库根目录运行。使用 Python 3.12 和 [锁定依赖](requirements-lock.txt)。在已激活的环境中执行 `python -B -m unittest discover -s tests -v`。记录通过、失败和跳过数。缺少 `../08_Exports/Fleet30/01/rgb.mp4` 时，视频测试会跳过。
2. 按 [lint 基线](docs/lint-baseline.md) 运行与改动相关的检查。报告新增和已消除的提示。只读审查时关闭自动修复。
3. 每次批处理都用新的空输出目录，建议放在 `trial/` 下。失败重跑可能留下旧的 `extrinsics.json`。采用结果前核对退出码、`run.json` 中的 `total` 和 `errors`，并逐一核对输入与输出场景编号。
4. 声明推理结果保持一致时，用相同输入和环境逐场景比较输出，记录差异与覆盖范围。点云验收需要额外的 SDK、PCAP 和射线表，单独报告其执行情况。
5. 从仓库根目录使用 `python -m tests.<模块名>` 运行离线工具。验证结果、归档和消息回执分别写入 `tests/results/`、`tests/dist/` 和 `tests/receipts/`。根目录的同名链接可能指向历史资料。运行通知或远程批处理工具前确认授权、目标路径和接收方。

提交前检查暂存区。排除本地工具、虚拟环境、原始视频、PCAP、回执和生成物。
