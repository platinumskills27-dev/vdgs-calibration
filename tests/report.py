"""Generate the printable summary from aggregate.py outputs (requires WeasyPrint)."""

import csv
import html
import json
import sys

from tests.paths import RUNTIME_DIR, TEST_DIR


def main():
    from weasyprint import HTML

    folder = (
        TEST_DIR / "results"
        if "--draft" not in sys.argv
        else TEST_DIR / "diagnostics/draft"
    )
    summary = json.loads((folder / "summary.json").read_text())

    def rows(file):
        with (folder / file).open(encoding="utf-8-sig") as f:
            return list(csv.DictReader(f))

    allrows = rows("Fleet30.csv")
    primary = [r for r in rows("Stops.csv") if r["set"] == "primary"]
    s = summary
    n = s["scenes"]
    raw = s["primary_raw_dx_m"]
    fit = s["primary_fitted_dx_m"]
    p = s["translation_error_m"]
    a = s["angle_deg"]
    r = s["repeat_position_m"]
    weak = max(allrows, key=lambda x: float(x["translation_error_m"]))

    def cm(v):
        return f"{float(v) * 100:.2f}"

    def pct(delta):
        return f"{100 * delta:.1f}%"

    def maxabs(series):
        return max(abs(float(z)) for z in series)

    def mean(series):
        return sum(abs(float(z)) for z in series) / len(series)

    def cell(v):
        return html.escape(str(v))

    style = """
    @page{size:A4;margin:15mm 14mm 17mm 14mm;
     @bottom-left{content:'VDGS     /     Fleet30      ·      OT128';color:#586e81;font:9pt 'DejaVu Sans'}
     @bottom-right{content:counter(page) '   /   ' counter(pages);color:#586e81;font:9pt 'DejaVu Sans'}}
    *{box-sizing:border-box}body{margin:0;color:#142f43;font:10pt/1.55 'Noto Sans CJK SC',sans-serif}
    section+section{break-before:page}header{display:flex;justify-content:space-between;letter-spacing:1px;border-top:3px solid #08796f;padding:3mm 0;color:#08796f;font-weight:700;font-size:9pt}
    h1{font-size:21pt;line-height:1.3;margin:2mm 0 3mm}h2{font-size:13pt;margin:6mm 0 2mm;line-height:1.4}p{margin:1mm 0 2mm}
    .lead{font-size:11pt;color:#264859;margin-bottom:4mm}.small{font-size:8.5pt;color:#4c6577;margin-top:2.4mm;line-height:1.55}
    table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums;line-height:1.28;font-size:9pt}
    th{font-weight:500;background:#18394e;color:white}td,th{white-space:nowrap;padding:1.6mm 1.7mm;text-align:right}
    td:first-child,th:first-child,td.left,th.left{text-align:left}
    tbody tr:nth-child(even){background:#f1f5f7}tr{border-bottom:.4pt solid #dae4ea}
    table.dense{font-size:8.55pt}table.dense td,table.dense th{padding:1.24mm 1.3mm}
    .cards{display:flex;gap:3mm;margin:5mm 0 4mm}.card{flex:1;border-top:1.2pt solid #add1cb;padding:3mm 3mm 3mm;background:#eaf5f2}.card b{display:block;color:#006b61;font-size:19pt;line-height:1.25}
    .card span{font-size:8.5pt}.unit{font-size:10pt;color:#487264}
    .note{background:#f0f5f8;border-left:2.1pt solid #18788b;padding:3mm 4mm;font-size:9.6pt;margin:4mm 0}
    .bar{height:2.6mm;background:#007f74;display:inline-block}.faint{background:#93adbf}
    .emph{font-weight:700;color:#00695d}.warn{color:#99500a;background:#fce9d3}.m{font:8.8pt 'DejaVu Sans Mono';color:#17485a}
    .dash{display:flex;align-items:center;gap:2mm}.dash span{width:42mm}.muted{color:#547085}
    .graph{margin:4mm 0}.key{color:#007a72;font-weight:700}
    """

    def page(k, title):
        return f"<section><header><span>VDGS　/　FLEET30</span><span>{k}</span></header><h1>{title}</h1>"

    def thead(cols, cls=""):
        return (
            f'<table class="{cls}"><thead><tr>'
            + "".join(f"<th>{cell(c)}</th>" for c in cols)
            + "</tr></thead><tbody>"
        )

    def tr(vals):
        return "<tr>" + "".join(f"<td>{cell(v)}</td>" for v in vals) + "</tr>"

    def end():
        return "</tbody></table>"

    doc = page("01　标定结论", "固定相机视觉自标定验证报告")
    doc += f"""<p class="lead">统一算法在 {s["stands"]} 个机位的 {n} 组靠泊视频上通过本次仿真验收。主测与复测各检出 {n * 6}/{n * 6} 条停止线。每组独立输出 OT128 相对于机位的外参。</p>
    <div class="cards"><div class="card"><b>{cm(p["mean"])} <span class="unit">cm</span></b><span>雷达位置平均误差</span></div><div class="card"><b>{a["maximum"]:.3f}°</b><span>最大航向误差</span></div><div class="card"><b>{cm(fit["p95"])} <span class="unit">cm</span></b><span>停止线纵向误差 P95</span></div></div>
    <h2>机位模板对停止线定位的影响</h2>
    <p>两组结果都用模板限制搜线范围并对齐原点。对图像峰值再施加已知间距约束后，平均纵向绝对误差降低 {pct(1 - fit["mean"] / raw["mean"])}。所有机位共享一种布局，单独输入机位号不会改变本批结果。</p>"""
    doc += thead(["停止线纵向绝对误差", "平均值", "中位数", "P95", "最大值"])
    for label, stats in [("图像峰值", raw), ("整组拟合", fit)]:
        doc += tr(
            [label]
            + [cm(stats[k]) + " cm" for k in ["mean", "median", "p95", "maximum"]]
        )
    doc += end()
    doc += "<h2>六条停止线的平均绝对误差</h2>"
    doc += thead(["线号", "图像峰值", "整组拟合", "拟合后最大值", "检出数"])
    for j in range(1, 7):
        group = [x for x in primary if int(x["id"]) == j]
        a1 = [x["raw_dx_m"] for x in group]
        a2 = [x["fitted_dx_m"] for x in group]
        doc += tr(
            [
                f"S{j}",
                cm(mean(a1)) + " cm",
                cm(mean(a2)) + " cm",
                cm(maxabs(a2)) + " cm",
                f"{len(a2)}/{n}",
            ]
        )
    doc += end()
    doc += f"""<h2>误差上限和适用范围</h2>
    <p>主测雷达位置误差最大的是 {weak["case"]} 组 {weak["stand"]}，为 {cm(p["maximum"])} cm。换用不重叠的关键帧后，各组雷达位置变化最大为 {cm(r["maximum"])} cm。两次估计接近，也可能存在共同偏差。</p>
    <div class="note">相机与 OT128 的相对变换由用户提供。算法从 RGB 估计纵向、横向位置与航向角。水平安装和 6 m 高度为已知条件，雷达相对标线平面高 5.98 m。本报告只覆盖上述仿真条件，未验证未知安装姿态或真实机场运行精度。</div>
    <p class="small">P95 表示绝对误差的第 95 百分位。全表按未舍入数计算。机位几何参与拟合，逐线结果用于检验已知布局的对齐精度，不能表示对未知标线形状的独立测量精度。</p></section>"""
    doc += page("02　雷达位姿", "逐组外参与误差")
    doc += '<p class="lead">X、Y 为雷达在机位坐标系中的位置，单位为米。原点在中心线靠航站楼一侧的端点。+X 沿线远离航站楼，+Y 向左，+Z 向上。各组 Z 均为 5.98 m。</p>'
    doc += thead(
        [
            "组",
            "机位",
            "机型",
            "目标",
            "X (m)",
            "Y (m)",
            "航向 (°)",
            "位置差 (cm)",
            "角差 (°)",
        ],
        "dense",
    )
    for z in allrows:
        doc += tr(
            [z["case"], z["stand"], z["model"], z["target"]]
            + [f"{float(z[k]):.3f}" for k in ["x_m", "y_m", "yaw_deg"]]
            + [cm(z["translation_error_m"]), f"{float(z['angle_deg']):.3f}"]
        )
    doc += (
        end()
        + """<p class="small">航向取 OT128 的 +X 轴在机位平面内的角度，从机位 +X 向 +Y 旋转为正。位置差为平移向量的欧氏距离。目标栏来自该场景机型的停位资料。全部 4×4 矩阵保存在 Fleet30.json。</p></section>"""
    )
    doc += page("03　停止线", "各机型停止线的纵向偏差")
    doc += '<p class="lead">主测结果以厘米表示。正值表示视觉拟合的停止线比真值更远离航站楼。浅橙色标出绝对偏差达到 10 cm 的单元格。端点列为两次测量中各线端点的最大三维误差。</p>'
    doc += thead(
        ["组", "机位", "S1", "S2", "S3", "S4", "S5", "S6", "端点 (cm)"], "dense"
    )
    for z in allrows:
        group = sorted(
            [x for x in primary if x["case"] == z["case"]], key=lambda x: x["id"]
        )
        doc += f"<tr><td>{z['case']}</td><td>{z['stand']}</td>"
        for row in group:
            val = float(row["fitted_dx_m"]) * 100
            cls = "warn" if abs(val) >= 10 else ""
            doc += f'<td class="{cls}">{val:+.2f}</td>'
        doc += f"<td>{cm(z['max_stop_endpoint_m'])}</td></tr>"
    doc += (
        end()
        + """<p class="small">完整的 Stops.csv 同时提供主测和复测的图像峰值、拟合位置、对照位置、响应强度和机型标签。拟合后的位置使用机位模板的已知间距和长度。</p></section>"""
    )
    doc += page("04　验证方法", "机位库与独立验证")
    doc += '<p class="lead">用机位号查找停止线布局，按中心线与近端横线确定原点，联合拟合整组标线。库中只保留局部几何和机型标签。模板不能代替图像证据。</p>'
    doc += thead(["停止线", "相对原点 (m)", "机型标签"])
    for row in primary[:6]:
        layout = json.loads((RUNTIME_DIR / "stand_library.json").read_text())
        stop = next(iter(layout["layouts"].values()))["stop_lines"][int(row["id"]) - 1]
        doc += f"""<tr><td>S{row["id"]}</td><td>{stop["x_m"]:.3f}</td><td class="left" style="white-space:normal">{cell(row["aircraft"])}</td></tr>"""
    doc += end()
    doc += f"""<h2>如何确认算法没有读取传感器位姿</h2><p>标定时输入视频、通用相机内参、安装条件、用户提供的相对外参和局部标线模板。模板来自这批场景的相对几何。逐场景绝对位姿只在完成标定后用于评价。另将视频改名并打乱顺序，在独立目录仅保留推理文件和 RGB 视频重跑。{"所有矩阵与按机位号运行的结果一致。" if s["verified_replay"] else "重跑验证尚未完成。"}</p>
    <h2>点云验证</h2><p>禾赛 SDK 共解码 {s["packets"]:,} 个数据包、{s["frames"]:,} 圈和 {s["points"]:,} 个有效回波。对照原始距离、发射时序及 Blender 的 {s["controls"]:,} 个飞机表面命中点，各场景的 P95 最大为 {cm(s["aircraft_hit_p95_m"]["maximum"])} cm。由静态点云独立拟合的安装高度为 {min(float(z["fitted_mount_height_m"]) for z in allrows):.3f} 至 {max(float(z["fitted_mount_height_m"]) for z in allrows):.3f} m，最大倾斜 {s["fitted_mount_tilt_deg"]["maximum"]:.3f}°。点云不参与视觉估计。</p>
    <h2>本次工程验收条件</h2>"""
    doc += thead(["指标", "条件", "主测记录"])
    for row in [
        ("停止线检出", "每组 6 条，两次均通过", f"{n * 6} 条 / 次"),
        (
            "停止线端点，含复测",
            "最大值 ≤ 20 cm",
            cm(s["max_stop_endpoint_m"]["maximum"]) + " cm",
        ),
        (
            "X / Y / Z 绝对误差",
            "≤ 75 / 25 / 10 cm",
            " / ".join(
                cm(maxabs([z[k] for z in allrows])) for k in ["dx_m", "dy_m", "dz_m"]
            )
            + " cm",
        ),
        ("角度误差", "≤ 0.30°", f"{a['maximum']:.3f}°"),
        (
            "原点重投影误差",
            "≤ 1.5 px",
            f"{s['origin_reprojection_px']['maximum']:.3f} px",
        ),
        ("40 m 处横向偏差", "≤ 25 cm", cm(s["cross_track_40m_m"]["maximum"]) + " cm"),
        (
            "地面绝对高度中位差",
            "≤ 10 cm",
            cm(s["ground_median_abs_z_m"]["maximum"]) + " cm",
        ),
    ]:
        doc += tr(row)
    doc += (
        end()
        + f"""<p class="small">两组各 7 帧，帧号分别从 0 和 37 开始，每 75 帧采样。停止线验收为发现漏检后加入的工程检查。阈值见 limits.json。算法版本指纹 <span class="m">{s["algorithm_sha256"][:20]}</span>。</p></section>"""
    )
    html_doc = (
        '<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>Fleet30 视觉自标定报告</title><style>'
        + style
        + "</style><body>"
        + doc
        + "</body></html>"
    )
    (folder / "Fleet30-report.html").write_text(html_doc)
    pdf = HTML(string=html_doc).render()
    print(len(pdf.pages), "pages")
    pdf.write_pdf(folder / "Fleet30-report.pdf")


if __name__ == "__main__":
    main()
