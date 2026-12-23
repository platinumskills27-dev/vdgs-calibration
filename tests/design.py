"""Make a code-review document from the checked output and the observed call trace."""

import csv
import html
import json
import sys

from tests.paths import RUNTIME_DIR, TEST_DIR


def main():
    from weasyprint import HTML

    data = TEST_DIR / "results"
    out = TEST_DIR / "diagnostics/draft" if "--draft" in sys.argv else data

    def read(path):
        return json.loads(path.read_text())

    def esc(x):
        return html.escape(str(x))

    def pose(c):
        return read(data / c / "extrinsics.json")

    def val(c):
        return read(data / c / "validation.json")

    stats = read(out / "summary.json")
    trace = read(data / "method_trace.json")
    assert trace["algorithm_sha256"] == stats["algorithm_sha256"]
    N = stats["scenes"]
    lines = list(csv.DictReader((out / "Stops.csv").open(encoding="utf-8-sig")))
    primary = [l for l in lines if l["set"] == "primary"]
    lib = read(RUNTIME_DIR / "stand_library.json")
    pattern = next(iter(lib["layouts"].values()))["stop_lines"]
    styles = """
    @page{size:A4;margin:15mm 16mm 17mm;
     @bottom-left{content:'VDGS    /    ENGINEERING REVIEW     +     OT128';color:#567282;font:8pt 'DejaVu Sans'}
     @bottom-right{content:counter(page) '    /    ' counter(pages);color:#567282;font:9pt 'DejaVu Sans'}}
    *{box-sizing:border-box}body{margin:0;color:#173345;font:10.2pt/1.62 'Noto Sans CJK SC',sans-serif}
    section+section{break-before:page}header{border-top:3px solid #17786e;display:flex;justify-content:space-between;
    color:#14756d;letter-spacing:1px;padding:2.8mm 0;font-size:9pt;font-weight:700}
    h1{font-size:20pt;line-height:1.28;margin:2mm 0 3mm}h2{font-size:12.5pt;line-height:1.3;margin:5.1mm 0 2.3mm}
    p{margin:1mm 0 2.1mm}b{color:#0c5660}.intro{font-size:11.2pt;line-height:1.55;color:#295465;margin-bottom:4.5mm}
    table{width:100%;border-collapse:collapse;line-height:1.42;font-size:9.1pt;break-inside:avoid}
    td,th{padding:1.45mm 1.8mm;text-align:left;vertical-align:top;overflow-wrap:anywhere}
    th{background:#16384d;color:white;font-weight:500}td{border-bottom:1px solid #dce5eb}
    tr:nth-child(even){background:#f0f5f8}
    .note{margin:3.5mm 0;border-left:3px solid #178876;background:#eaf6f2;padding:2.8mm 3.5mm;font-size:9.8pt}
    .small{font:8.7pt/1.5 'Noto Sans CJK SC';color:#516e81;margin:2.2mm 0}
    pre{font:9.2pt/1.5 'DejaVu Sans Mono';background:#142e41;color:#eaf6f7;padding:3mm 4mm;margin:3mm 0;white-space:pre-wrap;overflow-wrap:anywhere}
    code{font:9pt 'DejaVu Sans Mono';color:#075e64}a{color:#006c70;text-decoration:underline}
    .step{display:flex;align-items:center;gap:1.5mm;padding:2mm 0 3mm}.step div{flex:1;background:#174357;color:#fff;text-align:center;padding:2mm 0;font-size:9pt}
    .step span{color:#0b695e}.step strong{font-size:8pt;color:#abe7da;font-weight:500}.step div:last-child{background:#08786e}
    """
    chunks = []

    def section(num, topic, title, intro):
        if chunks:
            chunks.append("</section>")
        chunks.append(
            f'<section><header><span>FLEET30　/　ALGORITHM REVIEW</span><span>{num:02d}　{topic}</span></header><h1>{title}</h1><p class="intro">{intro}</p>'
        )

    def p(s, cl=""):
        chunks.append(f'<p class="{cl}">{s}</p>')

    def note(s):
        p(s, "note")

    def src(s):
        p(s, "small")

    def h(s):
        chunks.append("<h2>" + s + "</h2>")

    def code(s):
        chunks.append("<pre>" + esc(s) + "</pre>")

    def table(cols, rows, widths):
        chunks.append(
            "<table><thead><tr>"
            + "".join(
                f'<th style="width:{w}%">{esc(c)}</th>' for c, w in zip(cols, widths)
            )
            + "</tr></thead><tbody>"
        )
        for r in rows:
            chunks.append(
                "<tr>" + "".join("<td>" + str(v) + "</td>" for v in r) + "</tr>"
            )
        chunks.append("</tbody></table>")

    def link(url, name):
        return f'<a href="{url}">{name}</a>'

    def matrix(t):
        return "\n".join(
            "  ".join(
                f"{float(x):10.6f}" if abs(float(x)) > 1e-8 else "  0.000000"
                for x in row
            )
            for row in t
        )

    section(
        1,
        "设计边界",
        "固定机位视觉自标定 · 详细设计与实现",
        "评审目标是判断输入是否合理、图像证据怎样影响外参、哪些结果依赖先验，以及现有验证能支持什么结论。",
    )
    note(
        "<b>核心结论</b>　同一套推理代码把 RGB 视频中的地面标线对齐到已知机位布局。视觉求解两个平移分量和一个航向角。安装条件给出其余三个自由度。最终交付为每个场景一组把 OT128 点转换到机位坐标系的 4×4 矩阵。"
    )
    h("数据流与模块责任")
    chunks.append(
        '<div class="step">'
        + "<span>→</span>".join(
            "<div>" + s + "</div>"
            for s in [
                "机位号<br><strong>查局部模板</strong>",
                "固定机位视频<br><strong>7 帧聚合</strong>",
                "逆透视<br><strong>中心线拟合</strong>",
                "停止线<br><strong>实测与约束</strong>",
                "雷达外参<br><strong>输出与复测</strong>",
            ]
        )
        + "</div>"
    )
    table(
        ["阶段", "实际输入", "输出及隔离方式"],
        [
            [
                "离线建库",
                "gt.json 的标线几何和机型标签",
                "仅存局部距离、标线端点范围与机型关系。删除传感器坐标下的绝对位置和朝向。",
            ],
            [
                "部署推理",
                "RGB、机位号、通用内参、安装条件、用户提供的相对外参",
                "读取 5 个推理文件。现场没有 PCAP、机位姿态真值或逐帧飞机轨迹也可运行。",
            ],
            [
                "质量复测",
                "同一视频的另 7 帧",
                "完全重算外参和每条停止线，对比两次结果。结果不回填主估计。",
            ],
            [
                "结果评价",
                "估计矩阵、标线真值、PCAP、预存的 Blender 射线对照",
                "统计误差和覆盖率，生成验证视频。真值仅在此阶段参与逐场景对照。",
            ],
        ],
        [17, 35, 48],
    )
    h("先检查三个前提")
    p(
        "① 水平安装和雷达离地 6 m 在目标设备上是否成立。② 相机与雷达的刚性关系及内参是否固定。③ 机位库内每条横线的距离与机型标签是否来自可信测绘。任一前提变化都要重新评估。"
    )
    p(
        "本次采用 OpenCV 现成组件。把组件串成机位识别流程、选取固定区域、设置检测阈值和拟合权重，均属于本项目的工程适配。第 6 页列出可点击的上游源码及运行记录。"
    )
    h("最短复核路径")
    code(
        ".venv/bin/python runtime/calibrate.py --stand G513 "
        + chr(92)
        + chr(10)
        + "  --video ../08_Exports/Fleet30/13/rgb.mp4 --output trial/13.json"
    )
    src(
        "主入口 runtime/calibrate.py 的 estimate()。组件和配置的 SHA-256 前 20 位为 "
        + stats["algorithm_sha256"][:20]
        + "。"
    )

    section(
        2,
        "先验与坐标",
        "按机位号获取标线模板",
        "标线库负责提供局部形状和尺寸。未知量是这组形状在当前视频中的位置和方向。",
    )
    p(
        "建库时以真值中心线的近端 a 为原点，取指向远端 b 的单位向量为 X。第一条横线的方向去掉 X 分量并归一化，得到 Y。对每个端点 p 只保留 (p−a) 在 X、Y 上的投影。输入点集整体平移、旋转不会改变这个模板。"
    )
    code(
        "G336  →  "
        + lib["stands"]["G336"]["layout_id"]
        + "  ←  G513\nstand_library.json  →  stop_lines[id, aircraft, x_m, y_range_m]"
    )
    table(
        ["线号", "X 距离 / m", "Y 范围 / m", "适用机型标签"],
        [
            [
                f"S{l['id']}",
                f"{l['x_m']:.5f}",
                " 至 ".join(str(v) for v in l["y_range_m"]),
                l["aircraft"],
            ]
            for l in pattern
        ],
        [10, 17, 21, 52],
    )
    p(
        "30 组数据覆盖 16 个机位。其六条横线具有相同间距，去重后只有一个布局。部分机位记录的中心线远端随目标机型变化，已保留长度记录，但不参与匹配。未知机位号会报错。若存在多种布局，必须先确定机位号。"
    )
    h("从相机图像到水平地面")
    p(
        "机位系 S 的 +X 远离航站楼，+Y 指向面朝 +X 时的左侧，+Z 向上。雷达系 L 以 OT128 为基准。B 把 L 转到辅助水平系 F，即向前、向左、向上。相机系 C 采用针孔投影。下式使用米和齐次列向量。"
    )
    code(
        "F = B L = (−yL, xL, zL)        h = 6.00 − 0.02 = 5.98 m\nq = [forward, left, −h, 1]ᵀ\npixel ∼ K_roi · T_camera_from_lidar[0:3,:] · Bᵀ · q"
    )
    p(
        "图像为 1280×720，焦距 711.111 px，主点 (640, 360)。局部主点减去裁剪偏移 (360, 312) 和半个像素，以对齐 Blender 与 OpenCV 的像素中心约定。当前镜头模型为零畸变。"
    )
    src(
        "实现位置　tests/build_library.py 的 build()、runtime/calibrate.py 的 lookup() 和 runtime/vision.py 的 plane()。K 与安装条件来自 fleet30.json，相对变换见 sensors.json。"
    )

    section(
        3,
        "视觉检测",
        "从关键帧到中心线和贯通横线",
        "候选生成、亚像素定位和稳健拟合分开执行。每步只观察图像，失败判断不使用真值误差。",
    )
    h("01　取帧与干扰处理")
    p(
        "从 10 Hz 视频读取零起算的 0、75、150、225、300、375、450 帧。校验实际帧号与分辨率，再裁取 540×258 像素区域。首先使用时间中值。若未得到完整六线布局，依次尝试均值、后半段中值、前半段中值。第一套完整匹配即结束。都不完整时保留检出最多的候选，未检出位置为空。"
    )
    h("02　颜色和方向筛选")
    code(
        "yellow = (R + G) / 2 − B         light = 0.65 R + 0.35 G\nHP(I)  = Gaussian(3×5, 1) − Gaussian(23×5, 4)\nscore  = min(1.5 HP(yellow) + 0.52 HP(light), 55)\nscore *= clip((yellow − 6) / 12, 0, 1)"
    )
    p(
        "前向采样 20 至 120 m，间隔 0.10 m。横向采样 ±7 m，间隔 0.05 m。屏蔽亮度大于 210 的高亮区域，保留黄色响应大于 6、综合得分大于 10 的位置。使用 HoughLinesP 生成候选，按全线支持和靠近前向轴的程度排序。"
    )
    table(
        ["调用或步骤", "参数", "作用"],
        [
            [
                "HoughLinesP",
                "ρ 1 格，θ 0.25°，票数 65，最短 133 格，最大间断 42 格",
                "在采样网格上提取较长线段。角度步长对应网格坐标。",
            ],
            [
                "fitLine · Welsch",
                "三轮，横向搜索半径 8、5、4 格",
                "以正响应平方加权求脊线中心，迭代抑制离群点。",
            ],
            [
                "matchTemplate",
                "TM_CCOEFF，前后各 60 个样本，间隔 5 cm",
                "对比中心带和两侧亮度，初定位中心线起点。",
            ],
            [
                "fitLine · Huber",
                "损失参数 0.025，横向 ±0.25 m",
                "用原图亮度细化中心线。支持不足时沿用前一轮。",
            ],
        ],
        [28, 35, 37],
    )
    h("03　近端定位")
    p(
        "在起点前后搜索贯通横线，利用两侧的亮度峰校正阴影和遮挡造成的断点。初始区间相对粗估为 −2.75 至 +1.15 m。S1 是近端锚点。六线联合匹配仍会进一步修正它。"
    )
    src(
        "实现位置　calibrate.py 的 read_video()、estimate() 和 vision.py 的 locate()、solve()。颜色阈值、网格、搜索区域和候选排序是仿真数据上的工程设置。"
    )

    section(
        4,
        "模板拟合",
        "逐线检测与整组约束",
        "模板确定搜索顺序。每一条线都保留局部图像峰值、响应强度、支持比例和拟合结果。",
    )
    h("测量每条停止线")
    p(
        "沿中心线以 0.025 m 间隔重采样，横向间隔为 0.05 m。Lanczos4 插值后，用 0.15 / 0.75 m 和 0.22 / 1.0 m 两对高斯差滤波结果的均值增强横线。横向聚合时避开中心线 ±0.23 m。以 S1 为中心搜索 ±0.85 m，其余五条按库内间距预测，在各自 ±0.72 m 内找峰，并用峰值附近三个点做抛物线插值。"
    )
    p(
        "检出要求峰值大于 0.18、正响应横向比例至少 35%、同一图像经双线性重采样的响应大于 0.10，且峰值不落在搜索区间边界。S1 未检出或总检出数少于 3 时拒绝候选。能输出位姿与通过六线验收是两项不同检查。"
    )
    h("拟合共同原点偏移")
    code(
        "sᵢ = nominal station     uᵢ = measured peak      δᵢ = uᵢ − sᵢ\nrᵢ = (seed + sᵢ)² / (fy · h)                       [m/px]\nwᵢ = detectedᵢ · sqrt(clip(scoreᵢ, 0.1, 20)) / rᵢ²\nwᵢ *= min(1, 0.18 / (|δᵢ − δ₁| + 10⁻⁷))       w₁ *= 4\noffset = Σ(wᵢ δᵢ) / Σwᵢ"
    )
    p(
        "分辨率越低，权重越小。相对 S1 的分歧超过 18 cm 后按 Huber 形式降权。贯通横线因跨越两侧且距离近，权重再乘 4。这是一次加权求均值，权重规则由项目设定。"
    )
    p(
        "由此测得的 offset 沿中心线方向。把它除以 √(1+m²) 再加到 seed 上，得到第 5 页使用的近端前向坐标 d。"
    )
    h("约束每条线的位置")
    code(
        "x_raw = uᵢ − offset       gᵢ = 0.05² / [0.05² + (0.25 rᵢ)²]\nx_fit = sᵢ + gᵢ (x_raw − sᵢ)             x_fit(S1) = 0"
    )
    note(
        "5 cm 的间距不确定度与 0.25 像素的观测不确定度属于建模假设。在距设备 55 m 处，r 约 0.71 m/px，观测残差约保留 7.3%。因此最终结果较强地依赖模板。地面重划或库内间距错误时，必须重新核对原始峰值。"
    )
    src(
        "实现位置　vision.py 的 match_layout()。未检出项标记 no_observation。每条线的横向长度取自模板。主测与复测的原始纵向偏差均可查 Stops.csv。"
    )
    section(
        5,
        "位姿合成",
        "从图像坐标到 OT128 外参",
        "约定 T_A_from_B 左乘 B 系齐次列向量，结果在 A 系。相机和雷达使用同一个视觉拟合结果。",
    )
    h("变换方向与设备基准")
    p(
        "用户提供的图中，OT128 是基准。令 T_CL 为雷达到广角相机的变换，保留原始输入的小数精度。下表按六位小数显示，完整值见 sensors.json。"
    )
    code(matrix(read(RUNTIME_DIR / "sensors.json")["T_camera_from_lidar"]))
    p(
        "设中心线在辅助平面内为 left = m · forward + b，联合拟合后的近端前向坐标为 d。令 a = arctan(m)，O = [d, b + m·d, −h]。旋转 −a 后，机位中心线沿 +X 延伸。"
    )
    code(
        "R_SF = Rz(−a)               t_SF = −R_SF · O\nT_SC = T_SF · B · inverse(T_CL)\nT_SL = T_SC · T_CL           p_S = R_SL · p_L + t_SL"
    )
    p(
        "T_CL 在上述两行形式上相消，但它在逆透视投影中已决定像素射线与地面交点。更换相机相对外参需要重新提取视觉测量。不能只对既有矩阵做末端替换。"
    )
    h("实例 · 第 13 组 G513")
    ex = pose("13")
    p(
        f"中心线近端位于像素 ({ex['centerline_uv'][0][0]:.2f}, {ex['centerline_uv'][0][1]:.2f})。近端粗定位 {ex['coarse_forward_m']:.3f} m，细化后 {ex['refined_forward_m']:.3f} m。下式为 T_stand_from_lidar。"
    )
    code(matrix(ex["T_stand_from_lidar"]))
    p(
        "雷达原点 [0,0,0,1] 经变换后对应最后一列。−53.501 m 表示它在机位原点靠航站楼一侧，+3.774 m 表示向左偏置。+5.980 m 是相对标线平面的高度。"
    )
    note(
        "航向角取 atan2(R[1,0], R[0,0])。这是雷达 +X 轴相对于机位 +X 的夹角。OT128 在本工程中朝局部 −Y 看向机位，设备指向和 +X 轴航向不能混用。"
    )
    src(
        "实现位置　vision.py 的 solve() 和 calibrate.py 的 estimate()。矩阵正逆与合成关系由 test_calibration.py 和独立重跑检查。"
    )

    section(
        6,
        "来源与证据",
        "复用了哪些成熟算法",
        "下表的链接指向上游实现或原论文。代码直接调用 OpenCV 5.1.0 与禾赛 SDK 2.0.12。其余方法按参考思路、项目实现和参数选择分别说明。",
    )
    gh = "https://github.com/opencv/opencv/blob/5.1.0/modules/"
    h("直接调用的组件")
    table(
        ["组件和源码链接", "项目调用点", "负责的计算"],
        [
            [
                link(gh + "imgproc/src/hough.cpp#L541", "HoughLinesP"),
                "vision.locate",
                "概率霍夫线段提取。"
                + link(
                    "https://www.sciencedirect.com/science/article/pii/S1077314299908317",
                    "Matas 等，2000",
                )
                + "。",
            ],
            [
                link(gh + "geometry/src/linefit.cpp#L607", "fitLine"),
                "vision.locate / refine_axis",
                "Welsch 和 Huber 稳健直线拟合。"
                + link("https://doi.org/10.1214/aoms/1177703732", "Huber，1964")
                + "。",
            ],
            [
                link(gh + "imgproc/src/imgwarp.cpp#L1427", "remap"),
                "vision.sample / match_layout",
                "按透视坐标采样，双线性和 Lanczos4 分别用于复核和定位。",
            ],
            [
                link(gh + "imgproc/src/templmatch.cpp#L1005", "matchTemplate"),
                "vision.stripe",
                "TM_CCOEFF 定位中心线起点。六线联合匹配另由项目实现。",
            ],
            [
                link(
                    "https://github.com/HesaiTechnology/HesaiLidar_SDK_2.0/blob/master/libhesai/UdpParser/include/udp1_4_parser.h",
                    "Hesai UDP 1.4 解析器",
                ),
                "tests/decode.cpp",
                "加载角度和发射时序，逐包 DecodePacket、ComputeXYZI。仅用于验证。",
            ],
        ],
        [30, 27, 43],
    )
    h("方法参考与自主实现")
    p(
        "鸟瞰变换参考 "
        + link(
            "https://github.com/GerHobbelt/InversePerspectiveMapping/blob/master/IPM.cpp",
            "InversePerspectiveMapping",
        )
        + " 的平面映射思路，本项目自行构造安装坐标与地面投影。视觉标线提取参考 "
        + link(
            "https://github.com/georgesung/road_lane_line_detection", "公路车道线示例"
        )
        + " 的区域筛选与霍夫检测。没有引入这两个仓库作为运行依赖。"
    )
    p(
        "颜色阈值、中心线评分、端点搜索、六线先验和观测融合、机型映射、复测规则均为项目实现。验证阶段参考 "
        + link("https://doi.org/10.1145/358669.358692", "Fischler 与 Bolles，1981")
        + " 的 RANSAC 思路，自行用 NumPy 拟合机坪平面。没有采用端到端的机场标定模型或调用 solvePnP。"
    )
    h("实际推理调用次数")
    ct = trace["cases"]
    table(
        ["组号", "霍夫", "Welsch", "Huber", "模板匹配", "重映射", "高斯模糊"],
        [
            [
                key,
                c["counts"]["HoughLinesP"],
                c["counts"]["fitLine WELSCH"],
                c["counts"]["fitLine HUBER"],
                c["counts"]["matchTemplate TM_CCOEFF"],
                c["counts"]["remap LINEAR"] + c["counts"]["remap LANCZOS4"],
                c["counts"]["GaussianBlur"],
            ]
            for key, c in ct.items()
        ],
        [12, 13, 14, 13, 16, 15, 17],
    )
    src(
        "trace_methods.py 包装原始函数并原样返回结果。四组记录与交付矩阵相同。完整调用顺序、源码行号和数组尺寸见 method_trace.json。第 24 组中值图失败后再次使用均值图。"
    )

    section(
        7,
        "案例复盘",
        "怎样判断停止线真的被看见",
        "各行依次列出原始视觉峰值、应用局部布局约束后的纵向差、以及同一条线两个端点中较大的三维误差。对照位置来自本组 gt.json。模板间距也来自同批数据。",
    )
    h("第 13 组 · G513 的六条停止线")
    group = [v for v in primary if v["case"] == "13"]
    table(
        ["线号", "图像响应", "正响应比例", "峰值偏差/cm", "拟合偏差/cm", "端点误差/cm"],
        [
            [
                "S" + v["id"],
                f"{float(v['score']):.2f}",
                f"{float(v['positive_fraction']):.1%}",
                f"{float(v['raw_dx_m']) * 100:+.2f}",
                f"{float(v['fitted_dx_m']) * 100:+.2f}",
                f"{float(v['max_endpoint_m']) * 100:.2f}",
            ]
            for v in group
        ],
        [11, 14, 18, 19, 19, 19],
    )
    p(
        "S5 的原始峰值约偏离 50 cm，拟合后约为 13 cm。S1 的误差反而略增。联合约束降低部分局部误差，也会将共同原点的偏差传递到多条线。正响应比例反映横向采样中与亮脊一致的份额，不等于统计置信度。"
    )
    p(
        "这里的峰值已用模板限制搜索范围，也已扣除共同原点偏移。两列之差只衡量最后一步间距约束的作用，不能据此估算完全不使用机位库时的误差。"
    )
    h("主要失败模式与修复")
    table(
        ["发生位置", "失败现象", "处理与证据"],
        [
            [
                "第 13 组",
                "最早的中心线边缘估计纵向误差约 2.04 m。后来位姿通过，但仅检出 2 条横线。",
                "改用双侧贯通横线锚定和整体布局拟合，加入每线端点验收。",
            ],
            [
                "第 19 组",
                "白色立柱误当中心线，正式视频首轮位置误差超过 34 m。",
                "按黄色响应加权并屏蔽高亮候选。复测位置误差见汇总表。",
            ],
            [
                "第 24 组",
                "时间中值图中机位牌干扰，无法形成完整横线组。",
                "拒绝错误候选后使用时间均值。保留失败记录，未按编号切换算法。",
            ],
            [
                "合成缺测测试",
                "插值振铃造成已删除的横线出现假峰。",
                "增加双线性重采样复核。逐次去掉 S2–S6，检查对应项为空。",
            ],
        ],
        [20, 34, 46],
    )
    note(
        "这些案例参与了方法调试。相同场景的另一组帧只用于验证重复性。没有未参与开发、来自不同机场和不同布局的盲测数据。"
    )
    src(
        "复核入口　tests/ 下的 test_calibration.py、results/13/stop_lines.csv、results/24/extrinsics.json、results/Stops.csv。"
    )

    section(
        8,
        "验收与重跑",
        "如何复核这份实现",
        "算法包包含矩阵、机位库、可执行源码和验证表。原始视频、PCAP 与 SDK 位于项目工作区。",
    )
    h("视觉复核")
    p(
        "主测和复测分别独立估计位姿。机位模板通过标线内部距离建成。评价阶段才利用雷达系中中心线和横线的绝对位置构造参考矩阵 G。设估计为 T，分别比较平移差、旋转夹角、像素重投影与距原点 40 m 处的横向差。"
    )
    p(
        "每条线用 T 将雷达系真值端点变换至估计机位系，以两端中点的 X 坐标作为对照位置。记录原始峰值差、拟合差以及对应端点的欧氏距离。两套帧都需检出六条，且两套中所有拟合端点的最大误差不超过 20 cm。"
    )
    h("点云复核")
    p(
        "对每次扫描的每个数据包检查时间、序号、CRC、方位、距离与 SDK 解码结果。对比变化回波经过 T 与 G 的位置差。另在 Blender 预存对照中选取机体首命中射线，用 PCAP 解码距离和真实命中距离计算三维差。以静态回波拟合平面，独立检查高度和倾斜，不反向修正视觉估计。"
    )
    p(
        f"本次 {N} 组共核对 {stats['controls']:,} 个飞机表面命中点。各组机身对照点误差 P95 最大为 {100 * stats['aircraft_hit_p95_m']['maximum']:.2f} cm。视频仅绘制实际返回点，静态环境按 1/16 抽样。"
    )
    h("复现命令")
    code(
        ".venv/bin/python -m unittest -v tests.test_calibration\n.venv/bin/python -m tests.trace_methods\n.venv/bin/python -m tests.replay\n.venv/bin/python -m tests.aggregate"
    )
    p(
        "replay.py 把所有文件夹改名并随机排列，在隔离目录只保留五个推理文件与 RGB 数据，检查每个矩阵元素的最大差值。原始机位映射不在重跑输入中。单一模板使此次重跑可省略机位号。"
    )
    note(
        "部署前还需独立审查实际标线与模板是否一致、安装状态是否稳定、遮挡或反光时是否应拒绝输出。工程阈值仅用于 Fleet30 仿真。全部判定条件见 limits.json 和 validate.py。"
    )
    src(
        "数据核验　tests/evaluate.py、tests/validate.py、tests/decode.cpp。安装环境和完整重放命令见 README.md。"
    )
    chunks.append("</section>")
    doc = (
        '<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>Fleet30 标定识别算法详细设计与实现</title><style>'
        + styles
        + "</style>"
        + "".join(chunks)
        + "</html>"
    )
    (out / "Fleet30-design.html").write_text(doc)
    pdf = HTML(string=doc).render()
    print(len(pdf.pages), "pages")
    pdf.write_pdf(out / "Fleet30-design.pdf")


if __name__ == "__main__":
    main()
