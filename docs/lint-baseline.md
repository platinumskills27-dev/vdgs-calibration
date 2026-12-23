# Calibration 静态检查基线

**拆分后复查通过。** Python、Bash 和 C++ 的下列检查均未报告问题。原始问题表保留用于对照，文件名和行号对应 [b55522b 的源码](https://github.com/platinumskills27-dev/vdgs-calibration/tree/b55522b9b3a70ac9d16e96fd4a6563c1c059855e)。使用 pstack 0.15.2 的只读审查流程，在加入 [Ruff 配置](../ruff.toml) 和 [ShellCheck 配置](../.shellcheckrc) 时记录了调整前的问题。

## 复查方法

从仓库根目录分别运行下列命令。工具版本见表格。检查命令保留原始退出码，有发现时返回 1。对照文件、规则和具体位置，避免新增问题被其他文件的修复抵消。

```bash
ruff check --no-cache --no-fix .
ruff format --no-cache --check .
shellcheck tests/build.sh tests/decode.sh
cppcheck --std=c++17 --check-level=exhaustive --enable=warning,style,performance,portability --error-exitcode=1 tests/decode.cpp
```

当前 `runtime/` 与 `tests/` 共 21 个 Python 文件。检查全部文件时使用仓库的 Ruff 配置。C++ 读取和解码改为显式调用并核对返回值，定义 `NDEBUG` 后也会执行。构建脚本用 Bash 数组传递头文件目录。完整的点云验收仍需另行准备数据。

## 调整前的基线

| 范围 | 工具 | 原始结果 |
|---|---|---|
| Python，18 个文件 | Ruff 0.17.8 | 43 条 lint 提示 |
| Python 格式 | Ruff 0.17.8 | 5 个文件有格式差异，13 个符合要求 |
| Bash，2 个脚本 | ShellCheck 0.11.0 | `build.sh` 有 1 条警告，`decode.sh` 通过 |
| C++，1 个文件 | Cppcheck 2.19.0 | 8 条警告、3 条风格提示。缺少 Hesai SDK 头文件 `udp1_4_parser.h`，检查范围有限 |

### Python

下表按文件记录规则和行号。原先单独检查的 `F401`、`F821`、`I001` 共 9 条，已包含在 43 条中。格式检查单独计数。

| 文件 | 规则与行号 |
|---|---|
| aggregate.py | I001 3 · F401 4 · B023 36 · C408 98、107、152 · C401 136 |
| build_library.py | C408 25、34、40、54 |
| calibrate.py | C408 71、100、107、187 |
| design.py | I001 2 · F401 2 · UP031 54 |
| evaluate.py | C408 45 |
| finish_batch.py | I001 2 |
| notify.py | I001 2 · PLW1510 13 |
| package.py | SIM905 9、13、15 |
| proof.py | C408 376 |
| replay.py | C408 63、68 |
| report.py | I001 3 |
| run_case.py | I001 3 |
| sample_send.py | I001 1 |
| stability.py | C408 32 |
| test_calibration.py | SIM117 100 |
| trace_methods.py | C408 40、68、81 |
| validate.py | C408 90、115 |
| vision.py | C408 242、317、321、331、343 |

格式差异涉及 `aggregate.py`、`design.py`、`finish_batch.py`、`notify.py` 和 `sample_send.py`。

复核时优先查看 [aggregate.py](https://github.com/platinumskills27-dev/vdgs-calibration/blob/b55522b9b3a70ac9d16e96fd4a6563c1c059855e/aggregate.py) 第 36 行的循环变量捕获，以及 [notify.py](https://github.com/platinumskills27-dev/vdgs-calibration/blob/b55522b9b3a70ac9d16e96fd4a6563c1c059855e/notify.py) 第 13 行的子进程退出码处理。前者在本轮循环内调用，后者另有响应内容检查。目前没有证据表明这两条提示已经导致运行失败。

### Bash 和 C++

- [build.sh](https://github.com/platinumskills27-dev/vdgs-calibration/blob/b55522b9b3a70ac9d16e96fd4a6563c1c059855e/build.sh) 第 5 行的 SC2046 提醒头文件目录可能因空格被拆分。构建时每个头文件目录应对应独立参数。
- [decode.cpp](https://github.com/platinumskills27-dev/vdgs-calibration/blob/b55522b9b3a70ac9d16e96fd4a6563c1c059855e/decode.cpp) 的 `assertWithSideEffect` 出现在第 30、31、38、56 行。第 30 行查询流位置，其余三处执行实际读取。人工复核还发现第 64–66 行的 SDK 解码和坐标计算也位于断言内。对这些语句做预处理对照时，定义 `NDEBUG` 会移除读取和 SDK 调用。当时的构建脚本未显式定义该宏。
- 同一文件的 `dangerousTypeCast` 有 4 条，分布在第 85、86 行。`cstyleCast` 有 3 条，分布在第 31、38、56 行。基线检查时缺少 SDK。

回归测试与运行边界见 [工程规范](../AGENTS.md)。
