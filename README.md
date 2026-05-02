# Gateway Mesh LZW + 同源去重融合仿真

这是一套用于毕业设计的纯软件仿真代码，用于对比 ChirpStack Gateway Mesh 原始 Flooding 转发和改进算法的性能差异。

本工程支持四种算法：

| 算法名 | 含义 |
|---|---|
| `baseline` | 原始 Gateway Mesh Flooding：只按完整 Mesh 副本 `copy_id` 去重，不识别同一 End Device 上行被多个 Relay 封装后的重复副本。 |
| `lzw` | 只启用自适应 LZW 压缩，不做同源去重。 |
| `dedup` | 只启用同源去重融合，不做 LZW 压缩。 |
| `ldf_lzw` | 完整毕设算法：自适应 LZW + Relay 侧同源去重 + Border 侧同源去重。 |

---

## 1. 算法设计说明

### 1.1 原始 Mesh Baseline

原始 Mesh 流程模拟如下：

```text
End Device 产生上行 PHYPayload
        ↓
同一个上行被 duplicate_factor 个 Relay Gateway 收到
        ↓
每个 Relay Gateway 独立封装成 Mesh 副本
        ↓
Relay Gateway 之间使用 Flooding 多跳广播
        ↓
Border Gateway 收到 Mesh 包并上传
```

关键问题：

```text
同一个 End Device 原始上行帧，被多个 Relay Gateway 接收后，会变成多个不同的 Mesh 副本。
这些副本的 origin_relay_id 不同，所以原始 Mesh 的 copy-level cache 很难把它们识别为同源重复包。
```

因此 baseline 中：

```text
copy_id = frame_id | origin_relay_id
```

Relay 只避免同一个 `copy_id` 重复转发，但不会阻止：

```text
D1-0|origin=R2
D1-0|origin=R3
D1-0|origin=R7
```

这些同源副本继续扩散。

### 1.2 LZW-only

LZW-only 对每个原始 PHYPayload 做自适应压缩：

```text
raw_payload
   ↓
尝试 LZW 压缩
   ↓
如果 6 字节压缩头 + compressed_payload 小于 raw_payload，并且节省比例达到阈值，则使用压缩版本
   ↓
否则原样发送
```

压缩头模拟为：

```text
FZ1 | flags | raw_len | compressed_payload
3B    1B      2B        nB
```

默认阈值：

```yaml
algorithm:
  lzw_min_payload_bytes: 32
  lzw_min_gain_ratio: 0.03
```

也就是 payload 至少 32 字节，并且至少节省 3% 才启用压缩。

注意：如果 `payload.mode=random`，LZW 通常不会启用，因为随机/加密字节流不可压缩。这一点非常适合论文中说明：**LZW 对网关可见明文或结构化二次封装数据有效；对真实 LoRaWAN 加密 PHYPayload 收益有限，因此必须采用自适应回退策略。**

### 1.3 Dedup-only

Dedup-only 不压缩，只做同源去重。

仿真中：

```text
source_key = frame_id
```

真实实现中应替换为：

```text
source_key = hash(original_lorawan_phy_payload)
```

也就是对原始 LoRaWAN PHYPayload 做 FNV-1a、CRC64、xxHash 等轻量哈希。

Relay 侧规则：

```text
同一个 Relay Gateway 对同一个 source_key 只继续转发一次。
后续收到相同 source_key 的其他 origin 副本，直接丢弃。
```

Border 侧规则：

```text
同一个 Border Gateway 对同一个 source_key 只上传一次。
后续重复副本不再计为有效上传。
```

### 1.4 LDF-LZW 完整算法

`ldf_lzw` 表示 Lightweight Deduplication and Fusion with LZW。

完整流程：

```text
End Device 上行
    ↓
多个 Relay 同时收到
    ↓
每个首跳 Relay 尝试 LZW 自适应压缩
    ↓
Mesh Flooding 转发
    ↓
中间 Relay 根据 source_key 做同源去重，只保留第一次见到的同源包
    ↓
Border Gateway 根据 source_key 做最终去重，只上传一次
```

它的收益来源分两部分：

1. LZW 降低单包字节数，从而降低 airtime 和碰撞概率；
2. 同源去重降低 Flooding 扩散次数，从而降低总转发次数、总字节数和重复上传。

---

## 2. 安装

```bash
cd mesh_fusion_sim
python -m venv .venv
source .venv/bin/activate        # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

`matplotlib` 只用于画图。如果不想安装，也可以运行时关闭画图：

```bash
python run_compare.py --config config/default.yaml --set plots.enabled=false
```

---

## 3. 快速运行四组算法对比

```bash
python run_compare.py --config config/default.yaml --output results/compare_default --save-details
```

这会在完全相同的拓扑、设备流量、随机种子下运行：

```text
baseline
lzw
dedup
ldf_lzw
```

输出目录：

```text
results/compare_default/
├── comparison.csv
├── comparison_summary.md
├── compare_mesh_tx_count.png
├── compare_mesh_tx_bytes.png
├── compare_offered_airtime.png
├── compare_pdr.png
├── compare_duplicate_uploads.png
├── compare_avg_delay.png
├── baseline/
├── lzw/
├── dedup/
└── ldf_lzw/
```

如果加了 `--save-details`，每个算法目录下还会有：

```text
summary.json
metrics.csv
frames.csv
deliveries.csv
transmissions.csv
topology.png
mesh_load_timeline.png
mesh_bytes_timeline.png
delivery_delay_hist.png
```

---

## 4. 单独运行某个算法

```bash
python run_simulation.py --config config/default.yaml --algorithm baseline
python run_simulation.py --config config/default.yaml --algorithm lzw
python run_simulation.py --config config/default.yaml --algorithm dedup
python run_simulation.py --config config/default.yaml --algorithm ldf_lzw
```

可以覆盖参数：

```bash
python run_simulation.py --config config/default.yaml \
  --algorithm ldf_lzw \
  --set network.num_devices=100 \
  --set network.duplicate_factor=4 \
  --set payload.lorawan_phy_payload_bytes=120 \
  --set payload.mode=structured \
  --set simulation.output_dir=results/my_ldf_lzw
```

---

## 5. 默认参数

默认配置在：

```text
config/default.yaml
```

关键参数：

| 参数 | 默认值 | 含义 |
|---|---:|---|
| `simulation.duration_s` | 30 | 仿真总时长，默认设为 30 秒，便于快速实验。 |
| `network.num_devices` | 50 | End Device 数量。 |
| `network.num_relays` | 25 | Relay Gateway 数量。 |
| `network.duplicate_factor` | 3 | 同一 End Device 上行被几个 Relay 同时收到。 |
| `mesh.max_hop_count` | 4 | Flooding 最大跳数。 |
| `mesh.data_rate_bps` | 6900 | Relay 间 Mesh 链路速率，近似 6.9 kbps。 |
| `mesh.channels` | 3 | Mesh 并行信道数量。 |
| `payload.lorawan_phy_payload_bytes` | 120 | 原始 PHYPayload 长度。 |
| `payload.mode` | structured | 结构化传感器明文，便于展示 LZW 收益。 |
| `algorithm.lzw_min_gain_ratio` | 0.03 | 压缩至少节省 3% 才启用。 |
| `algorithm.dedup_at_relay` | true | Relay 侧同源去重。 |
| `algorithm.dedup_at_border` | true | Border 侧同源去重。 |

---

## 6. 论文中建议对比哪些数据

主要看 `comparison.csv` 中这些字段：

| 字段 | 含义 | 越大越好 / 越小越好 |
|---|---|---|
| `mesh_tx_count` | Mesh 总广播次数 | 越小越好 |
| `mesh_tx_bytes` | Mesh 总传输字节数 | 越小越好 |
| `offered_airtime_s` | 估算总空中占用时间 | 越小越好 |
| `collision_failure_ratio` | 碰撞失败比例 | 越小越好 |
| `pdr_unique` | 按原始 End Device 帧统计的唯一投递率 | 越大越好 |
| `duplicate_uploads` | Border 重复上传数量 | 越小越好 |
| `avg_first_delivery_delay_s` | 原始帧首次到达 Border 的平均时延 | 越小越好 |
| `payload_compression_ratio` | LZW payload 压缩率 | 越大越好 |
| `relay_source_dedup_drops` | Relay 侧抑制的同源重复转发次数 | 用于解释去重收益 |
| `border_source_dedup_drops` | Border 侧抑制的重复上传次数 | 用于解释上传去重收益 |

自动生成的改进字段：

| 字段 | 含义 |
|---|---|
| `tx_count_reduction_vs_baseline` | 相比 baseline 的转发次数下降比例 |
| `tx_bytes_reduction_vs_baseline` | 相比 baseline 的总字节数下降比例 |
| `airtime_reduction_vs_baseline` | 相比 baseline 的空中占用下降比例 |
| `delay_reduction_vs_baseline` | 相比 baseline 的平均时延下降比例 |
| `pdr_gain_vs_baseline` | 相比 baseline 的 PDR 绝对提升 |
| `duplicate_upload_reduction_vs_baseline` | 相比 baseline 的重复上传下降比例 |

论文中最推荐的表格：

```text
算法 | Mesh转发次数 | 总传输字节数 | 空中占用时间 | 碰撞失败率 | PDR | 重复上传数 | 平均时延
```

---

## 7. 推荐实验一：默认场景四组算法对比

命令：

```bash
python run_compare.py --config config/default.yaml --output results/exp1_default --save-details
```

预期现象：

```text
baseline：转发次数和重复上传较高。
lzw：单包字节数下降，但不解决同源重复，提升有限。
dedup：明显降低 Mesh 转发次数和重复上传。
ldf_lzw：在 dedup 基础上进一步降低总字节数和 airtime，通常综合效果最好。
```

---

## 8. 推荐实验二：duplicate_factor 对原始 Mesh 和融合算法的影响

命令：

```bash
python -m src.sweep \
  --config config/default.yaml \
  --output results/exp2_dup_factor \
  --duplicate-factors 1,2,3,4,5 \
  --num-devices 50 \
  --payload-modes structured \
  --payload-sizes 120 \
  --seeds 1,2,3
```

观察：

```text
随着 duplicate_factor 增大，baseline 的转发次数、总字节数、重复上传通常快速增加。
dedup 和 ldf_lzw 的增长幅度更小，说明同源去重能抑制多 Relay 重复接收造成的冗余扩散。
```

重点图：

```text
tx_count_vs_dup_devices_50.png
tx_bytes_vs_dup_devices_50.png
airtime_vs_dup_devices_50.png
pdr_vs_dup_devices_50.png
```

---

## 9. 推荐实验三：网络规模 num_devices 的影响

命令：

```bash
python -m src.sweep \
  --config config/default.yaml \
  --output results/exp3_num_devices \
  --duplicate-factors 3 \
  --num-devices 20,50,100 \
  --payload-modes structured \
  --payload-sizes 120 \
  --seeds 1,2,3
```

观察：

```text
设备越多，baseline 的负载和碰撞越严重。
ldf_lzw 通过减少转发和字节数，通常能保持更高 PDR 或更低时延。
```

---

## 10. 推荐实验四：payload 类型对 LZW 的影响

命令：

```bash
python -m src.sweep \
  --config config/default.yaml \
  --output results/exp4_payload_modes \
  --duplicate-factors 3 \
  --num-devices 50 \
  --payload-modes structured,random,mixed,pattern \
  --payload-sizes 40,80,120 \
  --seeds 1,2,3
```

四种 payload：

| mode | 含义 | 预期 LZW 效果 |
|---|---|---|
| `structured` | 模拟结构化传感器明文 | 中等到明显收益 |
| `pattern` | 高重复模式 | 收益最高 |
| `mixed` | 部分结构化、部分随机 | 中等收益 |
| `random` | 模拟加密 PHYPayload | 基本不启用 LZW |

这组实验非常重要，因为它可以支撑论文里的科学表述：

```text
LZW 不是对所有 LoRaWAN 负载都有效。
对加密/随机负载，自适应策略会回退原始发送，避免负收益；
对结构化明文或网关侧二次封装数据，LZW 能降低单包字节数。
真正稳定的 Mesh 优化收益主要来自同源去重融合。
```

---

## 11. 推荐实验五：信道数量和碰撞

命令：

```bash
python run_compare.py --config config/default.yaml --output results/exp5_channels_1 --set mesh.channels=1
python run_compare.py --config config/default.yaml --output results/exp5_channels_3 --set mesh.channels=3
python run_compare.py --config config/default.yaml --output results/exp5_channels_8 --set mesh.channels=8
```

观察：

```text
信道越少，碰撞越严重。
LDF-LZW 通过减少发送数量和 airtime，在低信道数量时提升更明显。
```

---

## 12. 代码文件说明

```text
run_simulation.py       单算法运行入口
run_compare.py          四组算法公平对比入口
src/sweep.py            参数扫描入口
src/mesh_simulator.py   Mesh 离散事件仿真核心
src/lzw.py              LZW 编码/解码
src/fusion.py           自适应压缩封装、FNV-1a source_key 函数
src/traffic.py          End Device 上行流量和 payload 生成
src/topology.py         Relay/Border/Device 拓扑生成
src/metrics.py          指标统计和 CSV/JSON 输出
src/plotting.py         画图
config/default.yaml     默认配置
```

---

## 13. 写进论文的结论模板

你可以按真实实验结果改写：

```text
实验结果表明，在 duplicate_factor=3、50 个 End Device、25 个 Relay Gateway 的默认场景下，原始 Mesh Flooding 会产生大量重复转发和重复上传。相比 baseline，本文提出的 LDF-LZW 算法通过 source_key 同源去重抑制了 Relay 侧重复扩散，并通过自适应 LZW 降低可压缩 payload 的单包字节数，使 Mesh 总传输字节数、总空中占用时间和重复上传数量明显下降，同时唯一投递率有所提升。
```

同时建议加一句限制：

```text
当 payload.mode=random 时，LZW 压缩模块因检测不到有效压缩收益而自动回退到原始 payload，因此随机/加密负载场景下主要收益来自同源去重，而非压缩本身。
```
