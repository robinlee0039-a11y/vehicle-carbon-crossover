# 输入、输出与交换字段

[简体中文](fields.md) · [English / US reference](fields.en.md)

0.3 可选在双方车辆附加完整 `lifecycle` 清单，详见 [生命周期字段和事件规则](lifecycle.md)。旧版无清单输入仍按原制造＋使用口径计算。

0.2.0 新增 `input_units="us"` 适配：车辆使用 `energy_per_100mi`、阶段使用 `distance_mi`，液体燃料单位须明确 `USgal`，对应因子单位 `kg CO2e/USgal`；亦支持 kWh、kg、MJ。阶段能耗覆盖相应使用 `baseline_energy_per_100mi` / `improved_energy_per_100mi`。不允许同一美制对象混填公制字段。精确换算为 1 mi=1.609344 km、1 USgal=3.785411784 L，规范化后保留原始输入 `input.original_input` 和转换常数 `input.unit_conversion`。所有已有规范输出字段仍为公制；`--lang en|zh` 选择语言，`--units us|metric` 选择带单位的新增 `display` 摘要及图轴。详见 [美制字段说明](fields.en.md)。

所有 JSON 文件为 UTF-8；允许 UTF-8 BOM。CSV 输出为 UTF-8 BOM。JSON 数值必须有限，不接受 NaN、Infinity、布尔值或负能耗。未知元数据字段会保留在 `summary.json` 的 `input` 中。

## 场景根对象

| 字段 | 类型 / 单位 | 规则 |
| --- | --- | --- |
| `schema_version` | 整数 | 必须是 1 |
| `scenario_id` | 字符串 | 必填、非空；用于跨仓库关联 |
| `currency` | 字符串 | 可省略，默认 CNY；用于成本移交，不做汇率转换 |
| `currency_year` | 整数 / 年 | 可选，1900..2200；提供时原样保留在车队 CSV 中 |
| `vehicle_count` | 整数 / 辆 | 可省略，默认 1；必须大于 0 |
| `evaluation_years` | 数值 / 年 | 可省略，默认 1；必须大于 0 |
| `baseline`, `improved` | 车辆对象 | 必填 |
| `stages` | 阶段对象数组 | 至少一段，按时间顺序；两车采用同一里程表 |
| `data_status`, `provenance`, `boundary_note` | 元数据 | 可选，建议注明公开实值 / 用户输入 / 合成示例及核算缺口 |

## 车辆对象

| 字段 | 类型 / 单位 | 规则 |
| --- | --- | --- |
| `name` | 字符串 | 必填非空 |
| `powertrain` | 字符串 | 可选，ICE / BEV / HEV / PHEV / FCEV / other；标签不影响公式 |
| `manufacturing_kg` | 数值 / kg CO₂e/辆 | 必填，非负；从里程零点计入 |
| `energy_per_100km` | `{能源ID: 数值}` | 如 `{"gasoline":6.5,"electricity":0}`；必须有至少一种能源，值非负 |
| `energy_units` | `{能源ID: 单位}` | 如 `{"gasoline":"L","electricity":"kWh"}`；必须覆盖所有用量键；两车同名能源必须同单位 |

## 阶段对象

| 字段 | 类型 / 单位 | 规则 |
| --- | --- | --- |
| `name` | 字符串 | 可选 |
| `distance_km` | 数值 / km | 必填，大于 0 |
| `factors` | `{能源ID: 因子对象}` | 共享因子表，覆盖两车所有非零能耗 |
| `baseline_factors`, `improved_factors` | 同上 | 可选；对应车、对应能源的覆盖，缺省回退到共享因子 |
| `baseline_energy_per_100km`, `improved_energy_per_100km` | 能耗表 | 可选，整张替换对应车辆的该段用量表；必须已在车辆 `energy_units` 中定义单位 |

每个被实际使用的因子必须包含 `value`（非负数）、`unit`（严格为 `kg CO2e/` 加能源单位，也接受 CO₂e）、`source`（非空来源说明，可含表项及 URL）、`year`（1900..2200 整数）、`region` 和 `boundary`（非空字符串）。单位和所有有效因子的边界必须一致。零用量不要求因子。

来源字段属于审计记录；程序只验证完整性，不证明来源真实或两个系统边界科学等价。用户应记录燃烧排放、上游排放或电力碳足迹的具体边界，避免混用。

## 汇总输出

| 字段 | 含义 |
| --- | --- |
| `equality_points_km` | 期内所有孤立持平点，升序；持平区间内部及边界不重复列出 |
| `equality_intervals_km` | `start_km` / `end_km` 闭区间；相邻区间合并 |
| `sustained_breakeven_km` | 从此到期末不再高于基准的最早里程；不存在为 null |
| `net_abatement_kg` | 期末单车净减排，kg CO₂e/辆；允许负数 |
| `baseline_total_kg`, `improved_total_kg` | 期末每辆车累计排放 |
| `horizon_km` | 实际分析里程，`--horizon-km` 只能截短，不外推 |
| `points` | 零点及各有效阶段终点的累计排放 |
| `segments` | 分段表，与 CSV 同内容 |
| `input` | 完整输入快照，含 CLI 覆盖及来源元数据 |

`--horizon-km` 不自动改变 `evaluation_years`；若截短距离也改变评价年数，请同时传 `--evaluation-years`。没有平均车速或年里程时，软件不推断时间。

分段 CSV 每行含 `stage_index`（从 0 起）、`stage_name`、`start_km`、`end_km`、`distance_km`、两车 `*_kg_per_km`、该段 `*_use_kg`、段末 `*_total_kg`、段末 `net_abatement_kg`。

## 车队措施 CSV 契约

| 列 | 单位与规则 |
| --- | --- |
| `id`, `group`, `name` | 措施 ID、互斥组、名称；同一组最多选一项 |
| `upfront_cost` | 整项前期投入，输入币种，非负 |
| `net_cost` | 整项全周期净成本，包含前期投入；可为负 |
| `abatement_t` | `net_abatement_kg / 1000 × vehicle_count`，整项 t CO₂e |
| `scenario_id` | 原始场景 ID |
| `vehicle_count` | 适用车辆数 |
| `evaluation_years` | 评价期年数 |
| `currency` | 币种，例如 CNY |
| `currency_year` | 可选币值年，输入提供时输出；合并措施须统一币值年 |

CSV 不复制庞大的因子清单，保留同目录汇总 JSON 作为假设关联。优化器应按币种和评价期检验可比性；本工具不会把未来节省抵扣前期预算。

为兼容优化器，车队 CSV 的 `abatement_t`、`upfront_cost`、`net_cost`、`evaluation_years` 及可选 `lifetime_km` 使用 Decimal 十进制半偶舍入，最多保留 8 位小数；减排量导出分辨率为 1e-8 公吨（最大舍入差 5e-9 公吨），成本为 1e-8 输入币种单位。计算 API 和汇总 JSON 保留更高精度；整数导出为整数。

## 错误行为

正常退出码 0；无效输入或文件错误退出码 2，并在 stderr 中输出字段定位，例如 `stages[0].factors.gasoline`。在输入、计算和车队成本校验完成后才开始写报告。解析器不执行输入中的命令，不访问输入中的 URL。
