# Koda 表情练习曲

在 Koda 装配检查器点「打开」，选 01、02 或 03，再点「播放」。第一条建议用「双眼」视角，后两条用「头部」。需要放大嘴部动作时，可以略向上仰视。也可以在「浏览文件」里选择 tracks 下的 JSON。

![三条动画的实际渲染帧](checks/sculpt.png)

| 时间轴 | 时长 | 独立输入 | 关键帧 | 双眼眨眼 | 表演重点 |
|---|---:|---:|---:|---:|---|
| [01 咦，叫我吗](previews/01_咦，叫我吗.mp4) | 8.40 s | 32 | 18 | 6 | 闻声扫视，左右眼轮流眯起。2.19 和 2.53 秒连续短眨，随后认出对方，笑弯双眼 |
| [02 哼，逗你的](previews/02_哼，逗你的.mp4) | 9.40 s | 33 | 21 | 6 | 下颌先短促张开，眼睛偷看。5.00–5.20 秒 A 眼单独闭合，接两次笑声的开合节拍 |
| [03 我才没睡](previews/03_我才没睡.mp4) | 11.60 s | 35 | 24 | 7 | 两次犯困，仰头打哈欠，点头睡着，惊醒回弹，再由视线带动头左右看 |

每条均以全零姿态起止，按原时间顺序循环。腿部 10 轴和颈部横滚全程为零。01 只用双眼的转睛、上下眼睑及 24 根齿条。02 增加下颌。03 再增加颈部偏航和俯仰。

## 如何编辑

每个关键帧都独立保存 46 个角度。这样重放时不会被表情库的同名修改覆盖。需要调整时，选中绿点，调滑条，右键点该帧选「用当前整机姿态更新」，再另存时间轴。需要复用的眼部姿态可以在选中关键帧后用「新建」命名。黄条对应双眼眨眼，第二条的单眼动作由独立眼睑关键帧驱动。

## 模仿学习数据

每个 samples/*.npz 是一个周期，含首尾两点，采样率 100 Hz。对应的 *.quality.json 记录检查结果和峰值发生时间。manifest.json 提供按 input_names 排列的 active_mask、动作分级、关键帧时间和样本索引、眨眼区间及文件校验值。总计 2,943 个样本，去掉各段重复末点后共 2,940 个时刻。拼接循环时每条去掉末点即可，训练和验证宜按整段划分。

| 数据 | 含义 |
|---|---|
| time_s / cursor_s | 经过时间与时间轴位置，单位秒 |
| input_names / input_deg / input_rad | 46 个独立输入关节的名称和角度，已包含眨眼及单眼动作 |
| joint_names / qpos_rad / qvel_rad_s | 78 个 MuJoCo 铰链的名称、位置、差分速度，包含 32 个从动关节 |
| rim_v10_mm / rim_world_m | 两眼各 56 个轮廓点，分别为眼部局部毫米坐标和世界米坐标，维度为 N × 2 × 56 × 3 |
| blink_mask | 时间轴黄条的半开时间区间，起点计入、终点不计 |
| eye_closed | N × 2 布尔值，A、B 分开。该眼上、下睑行程都达到 95% 时为真，可识别单眼眨眼 |
| valid | 当前求解器的眼缘、眼睑支架、眼白间隙及输入范围检查结果 |

```python
from pathlib import Path
import json
import numpy as np

folder = Path("performances/koda_trio")
info = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
for clip in info["clips"]:
    with np.load(folder / "samples" / (clip["name"] + ".npz"), allow_pickle=False) as d:
        mask = np.array(clip["active_mask"], dtype=bool)
        reference = d["input_rad"][:-1, mask]
        print(clip["name"], reference.shape, d["valid"].all())
```

只用作运动学参考。46 维输入是关节角度，不能直接作为电机指令。柔性皮肤使用项目当前的估计材料参数，无力反馈。不同帧率的皮肤动态可能略有不同。预览按 50 fps 渲染，NPZ 按真实 10 ms 步长计算。未验证实物材料承载能力、电机速度、扭矩或跟踪误差。

## 眼周检查

13 组非中位轮廓采用柔性膜求解结果调整内外眼角及上下缘。闭眼由眼睑完成。逐时刻检查 V10 局部 XZ 投影的相邻线段转角、对应上下缘竖向间距、轮廓交叉和表面翻面。

| 时间轴 | 最大局部转角 | 最小对应间距 | 去掉两侧各 3 个近角点后的最小间距 | 局部最大工程应变 |
|---|---:|---:|---:|---:|
| 01 | 20.20° | 2.66 mm | 10.67 mm | 214% |
| 02 | 20.37° | 2.66 mm | 10.67 mm | 214% |
| 03 | 20.37° | 2.66 mm | 10.67 mm | 209% |

间距按 56 点闭合曲线的点 i 与 56−i 配对，i 取 1 到 27，排除两端共享的眼角点。该指标描述柔性眼缘，眼睑可以正常闭合。三条均未检测到眼缘自交或皮肤网格翻面。局部工程应变峰值较高，实物应用前尤其需要检查这些时刻的材料伸长和连接点受力。

## 在项目根目录重新采样

```powershell
conda activate koda
$clips = (Get-ChildItem -LiteralPath .\performances\koda_trio\tracks -Filter *.json).FullName
python tools/sample_performance.py @clips --out .\performances\recheck --hz 100
python tools/preview_performance.py @clips --out .\performances\recheck --fps 50 --width 800
```

tools/build_performances.py 记录编排与关键姿态。tools/fit_performance_rims.py 可复核齿条拟合参数。重新运行后若调整了动画，需重新采样并相应更新 manifest.json。
