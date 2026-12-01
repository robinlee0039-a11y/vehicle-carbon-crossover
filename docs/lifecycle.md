# 参数化全生命周期清单

[简体中文](lifecycle.md) · [English](lifecycle.en.md)

0.3.0 支持在两辆车中同时附加 `lifecycle` 对象，将材料、整车制造、初始电池、分销、能源、维护、部件更换和寿命终点的报废／回收纳入参数化核算。旧版“制造＋使用”输入保持兼容。

“完整”只表示在**用户声明的边界和排除项内**具有完整清单，不表示经过 ISO 核验，也不表示 GREET 计算结果。随仓中国／美国生命周期清单全部为原创**合成假设**，不能当作实车官方全生命周期测量值。

```sh
python -m vehicle_carbon_crossover examples/lifecycle/hand-calculation.json --out results/lifecycle-hand
python -m vehicle_carbon_crossover examples/lifecycle/cn-ice-vs-bev.json --out results/lifecycle-cn
python -m vehicle_carbon_crossover examples/lifecycle/us-ice-vs-phev.json --lang en --units us --out results/lifecycle-us
```

中国与美国各有 ICE 对 BEV、HEV、PHEV 三组对照，覆盖四类动力。示例采用 200,000 公里、15 年，属于可编辑假设；中国金额为 2025 年人民币，美国为 2024 年美元。两地特意采用相同物理假设来检验单位换算，不代表两国平均水平。另附 10,000 公里／5 年的微型手算清单，仅用于算术验收。

## 清单和来源

所有排放数量均为：

```json
{"value":100,"source":"明确的情景假设","kind":"synthetic","year":2024,"region":"US"}
```

数值必须有限且非负，`kind` 为 `synthetic`、`user` 或 `public`，来源和地区非空，年份为 1900..2200 的整数。**缺失或 null 不是零**；零值也必须显式填写并提供来源。缺项时返回准确字段路径，不静默补零。

| 字段 | 单位与规则 |
| --- | --- |
| `schema_version` | 整数 1 |
| `boundary_id` | 双方相同的核算边界 ID |
| `lifetime_km`、`lifetime_years` | 正数；双方使用同一寿命公里数和年数 |
| `energy_factor_scope` | 双方一致，为 `well_to_wheel` 或 `split` |
| `production.materials_kg` | 材料开采及加工，kg CO₂e/辆，含来源 |
| `production.assembly_kg` | 整车制造与装配，排除单列的初始电池 |
| `production.battery_kg` | 初始电池制造；无相关排放时仍须显式填有来源的零 |
| `distribution_kg` | 分销排放，在里程零点计入 |
| `maintenance_kg_per_km` | 单车每公里维护排放，按实际行驶里程累计 |
| `replacement_events` | 更换事件数组；没有事件时显式填 `[]` |
| `end_of_life.processing_kg` | 寿命终点处理排放 |
| `end_of_life.recycling_credit_kg` | 有依据的回收抵扣量，填非负幅度，结果中以负号显示 |
| `end_of_life.allocation_method` | 双方一致：`cutoff` 或 `avoided_burden` |
| `excluded_processes` | 显式排除项列表，双方规范化后的集合须一致；空列表也须显式声明 |
| `maintenance_cost_includes_replacements` | 显式布尔值，保留财务口径，不自动推算成本 |

`materials_kg + assembly_kg + battery_kg` 必须等于车辆现有 `manufacturing_kg`。三项是制造标量的拆分，**不会再加一次制造排放**。`cutoff` 要求回收抵扣为零；`avoided_burden` 只在寿命终点减去明确提供的抵扣一次。回收碳抵扣和财务残值分别输入。

全部输入阶段里程须合计到声明的寿命；`evaluation_years` 须匹配 `lifetime_years`，未提供时从寿命清单派生。双方核算边界、排除项、分配方法和能源范围必须一致。比较排除项时忽略前后空格、大小写和顺序，原文仍完整保留。

### 更换事件

事件至少包含 `id`、`distance_km`、`category` 和有完整来源的 `emissions_kg`。ID 在每辆车内唯一，距离大于零且不超过寿命，可选 `cost` 为非负数。电池等更换排放包含该更换部件的生产和处置，不得把已处置的同一个部件再次计入最终报废。修改寿命不会自动移动事件；缩短寿命后须明确编辑或移除超期事件。

本工具不自动计算 TCO，事件成本只是来源记录。导出时的前期投入和全周期净成本由调用者明确给出，须在上游将相关财务部分各计一次；不能将缺少的更换成本当作零。

### 能源上游与运行

- `well_to_wheel`：现有因子 `value` 已包含上游与车辆运行，只使用一次；任何 `upstream_value`（包括零）都会作为重叠口径拒绝。无法拆分时，结果中的运行／上游细项为 null。
- `split`：`value` 仅是运行部分。每项非零能耗均须另提供同一分母单位下的非负 `upstream_value` 以及非空 `upstream_source`。计算采用两者之和，并分别报告细项。

原有因子的来源、年份、地区、单位和边界继续必填，有效因子完整记录在 `lifecycle_sources`。未标注的事实类型明确为未指定，不自动视为公开实值。原生美制输入会同时转换每 USgal 的运行值和上游值；生命周期的 `lifetime_km` 与事件 `distance_km` 始终为规范公里，不能同时填写冲突的英里字段。

## 事件、持平与缩短观察期

累计曲线是**右连续**的：在某里程发生的事件先计入，再报告该里程的累计值。`timeline` 保留事件前后两点，SVG 画出垂直跳变，不将换电池或报废排放摊进附近里程。

- `equality_points_km` 仅包含真实相等点，不在跳变中间捏造持平里程。
- 生命周期持平区间含 `start_inclusive` 和 `end_inclusive`；跳变前结束的持平区间可为开右端点。
- `jump_crossovers` 单独报告跳变导致的正负号变化。跳变里程可开始持续收益，但不必存在相等点。
- 持续持平要求从该里程到观察期末，按右连续累计值计算，改进车不再高于基准车；后续换电池可能打断先前收益。

`--horizon-km`／`--horizon-mi` 可缩短观察期，但**报废和回收只在声明的寿命终点发生**。提前结束会标为 `observation_period`，保留声明寿命，不允许导出为完整全生命周期措施。碳排放不做财务折现。

## 可手算验收

手算样例基准车为 `1600 制造 + 50 分销 + 1500 能源 + 100 维护 + 100 更换 + 100 处理 − 20 回收抵扣 = 3430 kg`；改进车为 `1800 + 70 + 800 + 80 + 500 + 120 − 200 = 3170 kg`，净减排 **260 kg/辆**。

真实持平里程为 **3055.5556** 和 **8611.1111 km**。5000 km 换电池使净减排从 +240 跳至 −260 kg，属于跳变越过基准，不是持平点。持续净收益从 8611.1111 km 开始。输入、逐段表、事件时间轴和汇总结果均可独立复核。

## 结果与车队交换

`lifecycle_breakdown_kg` 按 `baseline`／`improved` 返回材料、装配、初始电池、分销、能源合计、运行／上游细项、维护、更换、最终处理、负号回收抵扣以及总量。总量只加 `energy_total`，不再加其拆分细项。原始清单、全部来源与排除项保留在 `input`；`lifecycle_metadata` 明示边界、分配、寿命、能源范围、覆盖情况与是否已计入寿命终点事件。SVG 也显示排除项。

完整车队 CSV 增加 `emissions_basis=cradle_to_grave`、`lifecycle_boundary_id`、`lifecycle_allocation_method`、`lifecycle_energy_factor_scope`、`lifecycle_coverage=complete` 和 `lifetime_km`。保留原有场景、车辆数、评价期、币种和币值年；减排仍是整项**公吨** CO₂e，不是美制短吨。短期／不完整结果拒绝导出；旧版无生命周期 CSV 保持兼容。

CSV 的成本、`abatement_t`、`evaluation_years` 和 `lifetime_km` 采用最多八位小数的十进制半偶舍入，避免美制换算浮点尾差阻碍导入；JSON／API 保留精度。不要在同一预算查询中混用全生命周期与仅运行减排，或混用不同边界、分配、覆盖、币种和评价期。

## 方法背景

美国能源部 [AFDC 排放说明](https://afdc.energy.gov/vehicles/electric-emissions) 区分燃料周期和车辆周期；[R&D GREET 介绍](https://www.energy.gov/cmei/rd-greet-life-cycle-assessment-model) 提供更广泛的生命周期建模背景。这些是方法参考入口，**不是本仓库的数值默认来源**；随仓清单不声称出自 GREET 或已获 ISO 认证。
