# Fleet30 固定相机视觉自标定

[运行入口](runtime/calibrate.py) 从固定相机的 RGB 靠泊视频估计 OT128 在机位坐标系中的位姿。每段视频独立求解。所有场景共用同一份代码、相机配置和检测参数。可用机位号查询 `stand_library.json` 中的标线模板。

## 目录与部署

| 目录 | 内容 | 使用方式 |
|---|---|---|
| [runtime/](runtime/) | `calibrate.py`、`vision.py`、`fleet30.json`、`stand_library.json`、`sensors.json` | 单独复制这五个文件到同一目录即可部署，运行环境需有 NumPy 和 OpenCV。 |
| [tests/](tests/) | 单元测试、Fleet30 编号映射、建库、解码、验收、报告和打包工具 | 从仓库根目录用 `python -m tests.<模块名>` 运行。验证产物写入 `tests/results/`，解码缓存位于 `tests/cache/`。 |

下文的相对路径均以仓库根目录为起点。运行态不读取测试目录。旧版使用 `python calibrate.py` 的命令改为 `python runtime/calibrate.py`，导入入口改为 `from runtime.calibrate import estimate`。独立部署时也可在五个文件所在目录直接运行 `python calibrate.py`。

## 适用条件和输出

适用于 Fleet30 的 1280×720、10 Hz、零畸变、固定广角相机、水平安装雷达和同一款黄色机位标线。雷达标称离机坪 6 m，标线平面高于机坪 0.02 m。视频估计纵向位置、横向位置和航向角。雷达相对标线平面的高度为 5.98 m，横滚、俯仰按水平安装约束处理。输出完整的 4×4 刚体变换，其中有三个自由度由安装条件确定。若设备高度或水平状态未知，仅凭这套算法不能完成六个自由度的独立估计。

机位坐标系是右手系，原点 O 位于靠航站楼一侧的机位中心线端点。+X 沿中心线远离航站楼，+Y 为面向 +X 时的左侧，+Z 向上。坐标与平移单位为米，角度单位为度。

- `T_stand_from_lidar` 将 OT128 的齐次列向量变换到机位系。前三行末列是雷达位置，左上角三阶矩阵的列向量是雷达各轴在机位系中的方向。
- `T_lidar_from_stand` 是上述变换的逆。`T_stand_from_camera` 是相机位姿。`T_camera_from_lidar` 来自用户提供的广角相机外参图，方向为雷达到相机。
- `yaw_deg` 由雷达局部 +X 轴相对于机位 +X 轴的平面夹角定义，正值为从上向下看逆时针。OT128 在该项目中朝局部 −Y 方向看向机位，故雷达 +X 轴的航向通常接近 90°。
- `markings` 中 0 为视觉识别的机位中心线，1 至 6 为有图像支持的横线。横向长度取自机位模板，纵向位置由图像峰值和共同布局拟合得到。缺少证据时只在 `stop_lines` 保留缺测状态，不会在 `markings` 中绘制。`centerline_uv` 是输入图像内中心线端点坐标。
- `algorithm_sha256` 标识同一组推理代码和配置。`frames` 使用零起算的帧号。`frame_sha256` 标识解码后的原始 BGR 图像。

## 机位模板库

`stand_library.json` 包含 16 个机位号。30 组的六条停止线形状和间距一致，故库内共享同一个布局。中心线远端的记录长度随目标停止线变化，库中保留各机位出现过的长度，匹配时仅使用近端和有图像支持的线段。库中没有设备原点、相机或雷达姿态、世界坐标、航迹或逐场景答案。`tests/fleet30_stands.json` 只将文件夹编号映射到机位号。

用 `--stand G336` 或 `--stand 336` 选择单个机位。未知编号会报错。批量运行时可指定 `--stand-map tests/fleet30_stands.json`。若库内只有一种布局，可不指定机位号，便于检验结果是否依赖文件名。当存在多种布局时需提供机位号。当前识别器适用于首条横线贯通、其余五条在左侧的 Fleet30 图案，新的标线类型需重新验证。

重建模板库只在准备新资料时使用。脚本选取中心线第一个端点为原点，由中心线方向和第一条贯通线建立正交轴，将横线转成局部几何。若同一机位出现互相冲突的横线布局，生成器会报错。先在独立目录中检查结果。

```bash
.venv/bin/python -m tests.build_library ../08_Exports/Fleet30 --output trial/library
```

## 使用

在仓库根目录准备 Python 3.12 环境。锁定依赖包含推理所需的 NumPy、OpenCV 以及验收绘图所需的 Pillow。

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements-lock.txt
```

单个视频的文件名可以任意指定。批量输入的每个子目录对应一组场景，其中必须有 rgb.mp4。每次重跑应使用新的空输出目录，避免误读上次成功的旧结果。没有 Fleet30 视频时，单元测试会跳过依赖真实样片的用例。

```bash
.venv/bin/python runtime/calibrate.py --video ../08_Exports/Fleet30/01/rgb.mp4 --stand G336 --output trial/one.json
.venv/bin/python runtime/calibrate.py --fleet ../08_Exports/Fleet30 --stand-map tests/fleet30_stands.json --output trial/fleet
.venv/bin/python -m unittest discover -s tests -v
```

批处理会在 `trial/fleet/<场景>/extrinsics.json` 写入结果，在 `trial/fleet/run.json` 列出失败项。如有失败则返回非零状态。对无有效中心线、图像尺寸不符、关键帧缺失等情况应检查输入。不可用其他机位或真值补齐。

在 Python 中直接转换一帧 N×3 雷达坐标点。

```python
import numpy as np
from runtime.calibrate import estimate

pose = estimate("../08_Exports/Fleet30/01/rgb.mp4", stand="G336")
T = np.asarray(pose["T_stand_from_lidar"])

def lidar_to_stand(points):
    return np.asarray(points) @ T[:3, :3].T + T[:3, 3]
```

## 算法

1. 固定抽取 0、75、150、225、300、375、450 帧，优先取中心区域的时间中值，减弱飞机和光照变化的影响。若标牌等干扰使整组识别不完整，则依次尝试时间均值、后半段中值、前半段中值。选择第一套检出完整布局的结果，否则保留检出数最多的候选并标记缺测。`image_aggregation` 记录选用的聚合方式，`alternatives` 记录未获完整匹配的候选。使用固定标定内参和像素中心约定。
2. 利用用户提供的相机与雷达外参、标称安装条件及地面平面，将相机画面逆透视采样到水平鸟瞰网格。网格坐标沿设备向前和向左方向展开，此时未知机位原点和航向。
3. 用黄色色度和横向亮度对比构造候选图。用 OpenCV 概率霍夫直线变换提取长线，再用 Welsch 稳健直线拟合和亚像素脊线定位估计中心线方向和侧偏。
4. 沿中心线用模板匹配定位标线起点。在两侧搜索第一条贯通横线，按库内间距寻找各机型的停止线。用亮度脊线、多尺度背景差和亚像素峰值定位。再用双线性采样复核峰值，抑制 Lanczos 插值产生的假峰。用与成像分辨率相关的权重和 Huber 权重联合拟合整组位置。应用 5 cm 间距不确定度和 0.25 像素观测不确定度的工程假设进行约束，这两个数字是模型权重参数。
   `stop_lines[].measured_x_m` 是局部观测峰值在拟合机位系中的纵向位置，`template_x_m` 是库中值，`x_m` 是最终拟合值。首条横线定义原点。其余各线结合布局和各自观测调整。`score` 是图像脊线响应，`positive_fraction` 是横向采样中有正响应的比例，均不代表概率。若 `detected` 为 false，`x_m` 为空。机型标签来自机位资料，没有对飞机本身做分类。
5. 将近端移至原点并将中心线对齐 +X，得到相机在机位坐标系中的位姿。使用 `T_stand_from_lidar = T_stand_from_camera @ T_camera_from_lidar` 输出 OT128 位姿。相机安装约束与相对外参共同参与逆透视。相机位姿和雷达位姿由同一次拟合得到。

复用了 [OpenCV 概率霍夫变换](https://github.com/opencv/opencv/blob/5.1.0/modules/imgproc/src/hough.cpp)、[直线拟合](https://github.com/opencv/opencv/blob/5.1.0/modules/geometry/src/linefit.cpp)、[图像重映射](https://github.com/opencv/opencv/blob/5.1.0/modules/imgproc/src/imgwarp.cpp)和[模板匹配](https://github.com/opencv/opencv/blob/5.1.0/modules/imgproc/src/templmatch.cpp)。鸟瞰映射参考 [InversePerspectiveMapping](https://github.com/GerHobbelt/InversePerspectiveMapping)。本项目的适配工作包括取帧、颜色和形状筛选、贯通横线定位、坐标约定、回归与验证。

## 独立验证

只有离线工具使用真值和点云。以下命令需要完整的验证工作区。

- `../08_Exports/Fleet30/<编号>/` 提供视频、PCAP、设备角度表、发射时序和场景资料。`../07_QA/Fleet30/<编号>/` 提供射线表。
- C++17 编译器默认使用 `g++`，可用 `CXX` 指定。Hesai SDK 2.0.12 默认在 `../02_Tools/hesai`，可用 `HESAI_SDK_DIR` 指定 SDK 根目录。
- 验证视频使用 `../02_Tools/vdpk/imageio_ffmpeg/binaries/` 下的 FFmpeg 及中文字体。报告和通知工具仅在显式运行时生成文件或外发。
- 旧版结果和新版源码指纹不同。请保留旧验收目录，在新的验证目录中重跑。

```bash
bash tests/build.sh
export OPENBLAS_NUM_THREADS=1
seq -w 1 30 | xargs -n1 -P4 .venv/bin/python -m tests.run_case
.venv/bin/python -m tests.replay
```

- `stability.py` 另用 37、112、187、262、337、412、487 帧独立估计，记录两组结果的位置差与旋转角差。这是同一场景的重复性测试。
- `evaluate.py` 从真值中心线两端和第一条横线建立独立参考系，避免将仿真中随机型变化的目标停位线误当作固定原点。检查平移、旋转、40 m 处横向偏差及原点重投影。
- `decode.cpp` 复用工程中基于 [Hesai SDK 2.0](https://github.com/HesaiTechnology/HesaiLidar_SDK_2.0) 的解码方式。逐包检查长度、协议、时间、序号、方位、CRC 和解码距离。只针对本项目 OT128 数据格式。所有回波均解码，缓存中保留时间变化回波和 1/16 的静态抽样。PCAP 只保留在 wellocean。
- `validate.py` 在独立射线表中筛选预期和首个实际命中物均为目标飞机的射线，以原始距离、角度、发射时序复算点位，与 Blender 对照点比较。动态区域误差比较同一点经估计变换与真值变换后的距离。另用静态返回拟合地面，检查水平安装条件。平面和真值结果不参与估计。
- `limits.json` 保存这批仿真数据的工程验收阈值。主帧和复测帧都需通过位姿核验，还需通过帧数、数据包、地面和飞机对照点等检查。新增停止线检查要求两组帧均检出 6 条，且所有拟合端点误差不超过 0.20 m。该阈值是本次工程检查的取值。结果只说明对这 30 组仿真输入的适配性，不能直接推断真实机场精度。
- `replay.py` 将 30 段视频随机改名放入独立目录，只复制五个推理文件，按打乱的顺序重新估计并比较矩阵。
- `proof.py` 使用固定视角绘制验证附件。动画按 PCAP 时间戳播放，不补全遮挡。蓝色点是运动回波，可能含其他变化点。青色实线为视觉和模板联合拟合的标线，橙色虚线为同帧坐标系下的真值线。底部坐标轴分别显示相机和雷达的方向。

## 验证产物

每组位于 `tests/results/<编号>/`。主文件是 `extrinsics.json`。`validation.json` 含误差和验收结论，`repeatability.json` 含复测结果，`stop_lines.csv` 保留两组帧中每条停止线的响应、机型、峰值与拟合误差，`aircraft_controls.csv` 与 `sweeps.csv` 分别记录机身对照点与每圈统计。视频和封面保留在工作区，算法包不含视频、PCAP 或原始场景。

## 汇总与复测

`tests/results/Fleet30.json` 便于程序批量读取矩阵，`tests/results/Fleet30.csv` 包含姿态与误差指标，`tests/results/Stops.csv` 每条停止线有主测和复测两行。`tests/results/Fleet30-report.pdf` 是阅读版报告。`tests/results/Fleet30-design.pdf` 详述算法、公式、局限、开源依赖与项目自研部分。可在第 6 页点击上游链接，结合 `tests/results/method_trace.json` 查看场景 01、13、24、28 实际执行的函数与调用次数。

以下命令在 30 组场景已完成 `run_case.py` 和 `replay.py` 后运行。汇总程序会核对视频、版本和矩阵校验值，因此需在有全部验证视频的工作区运行。

```bash
.venv/bin/python -m tests.aggregate
.venv/bin/python -m tests.trace_methods
uv pip install --python .venv/bin/python weasyprint
.venv/bin/python -m tests.report
.venv/bin/python -m tests.design
.venv/bin/python -m tests.package
```

生成的归档位于 `tests/dist/Fleet30-calibration.zip`，保留 `runtime/` 和 `tests/` 布局。生成 PDF 需要 WeasyPrint、Pango 和 Noto Sans CJK SC 字体。以上报告依赖可另装在独立环境，不参与标定。
