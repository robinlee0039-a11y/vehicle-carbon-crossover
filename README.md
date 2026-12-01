# Vehicle Carbon Crossover · 汽车减碳持平计算器

[简体中文](README.md) · [English / US guide](README.en.md)

比较基准车与改进车在相同行驶里程下的制造排放和使用排放。支持分阶段因子、混合能源、多个交点和持平区间，给出观察期内持续不再高于基准车的起始里程。

**Python 3.11+，运行时零第三方依赖，示例完全离线。MIT 许可证。**

0.3.0 新增参数化全生命周期清单、换电池等离散事件及寿命终点回收处理；保留 0.2 的英文、美制输入和原有制造＋使用场景。规范交换字段仍为公里、千克及公吨。

燃油车 **ICE**、纯电车 **BEV** 和混动车均可分析；混动覆盖不外接充电的 **HEV** 及同时使用汽油、电力的 **PHEV**。动力标签不代替能耗输入，实际排放按每种能源分别计算后相加。

![示例累计排放曲线](examples/expected/crossover.svg)

## 安装和演示

在仓库根目录执行；Windows 可将 `python` 换为 `py -3`：

```sh
python -m venv .venv
# Linux / macOS
. .venv/bin/activate
# Windows PowerShell 请改用：.venv\Scripts\Activate.ps1
python -m pip install .
python -m vehicle_carbon_crossover examples/lightweight.json --out results
python -m unittest discover -s tests -v
```

安装需要常规 Python 构建工具；下载仓库后，直接运行 `python -m vehicle_carbon_crossover ...` 和测试无需安装、联网或 API 密钥。安装后也可以使用 `vehicle-carbon-crossover` 命令。

合成验收样例：制造排放 6,000 / 6,600 kg CO₂e，油耗 6.5 / 5.5 L/100 km，因子 2.5 kg CO₂e/L。在 **24,000 km** 持平；60,000 km 时基准为 **15,750 kg**、改进为 **14,850 kg**，每辆车净减排 **900 kg CO₂e**。输入不是实际车型或官方因子。

输出包括：

- `summary.json`：全部持平点、全部持平区间、持续持平起点、期末排放、单位，以及完整输入和来源。
- `segments.csv`：各段里程、每公里排放、使用排放和累计排放，UTF-8 BOM，可用 Excel 打开。
- `crossover.svg`：两条累计排放曲线、交点与持平区间，可直接浏览和引用。

随仓预期输出在 [`examples/expected`](examples/expected)，可重新生成：

```sh
python -m vehicle_carbon_crossover examples/lightweight.json --out examples/expected --fleet-csv examples/expected/fleet_measure.csv --upfront-cost 7000 --net-cost 2800
```

## 燃油 / 纯电 / 混动对照

三个扩展示例均以同一合成燃油轿车为基准，共行驶 100,000 km，前后各 50,000 km 的电力因子分别假设为 0.55 / 0.40 kg CO₂e/kWh。制造排放、能耗和因子全部为合成示例，不能据此对实际车型排序。

| 改进动力 | 能耗 / 100 km | 制造排放 kg CO₂e/辆 | 期末累计排放 kg CO₂e/辆 | 相对燃油基准净减排 kg CO₂e/辆 |
| --- | --- | ---: | ---: | ---: |
| 燃油基准 ICE | 汽油 6.5 L | 6,000 | 22,250 | 0 |
| 纯电 BEV | 电力 15 kWh | 9,000 | 16,125 | 6,125 |
| 混动 HEV | 汽油 5 L | 7,000 | 19,500 | 2,750 |
| 插混 PHEV | 汽油 2.5 L + 电力 8 kWh | 7,500 | 17,550 | 4,700 |

```sh
python -m vehicle_carbon_crossover examples/fuel-vs-bev.json --out results/bev
python -m vehicle_carbon_crossover examples/fuel-vs-hev.json --out results/hev
python -m vehicle_carbon_crossover examples/fuel-vs-hybrid.json --out results/phev
```

PHEV 的两项能耗共同描述一个加权运行场景，必须同时提供，不能将两套全里程能耗重复计入。可编辑制造排放、能源因子和运行工况进行敏感性分析。纯电相对混动也可直接比较，只需将相应车辆对象放入 `baseline` 和 `improved`。

## 全生命周期分析

在双方车辆中附加有来源的 `lifecycle` 清单，即可核算材料、制造、初始电池、分销、能源上游与运行、维护、更换、最终报废和回收抵扣。制造拆分与 `manufacturing_kg` 互相核验，只计一次；缺项不当零。换电池按实际里程产生跳变，不捏造跳变中的相等点；报废及回收只发生在声明寿命终点。

```sh
python -m vehicle_carbon_crossover examples/lifecycle/hand-calculation.json --out results/lifecycle-hand
python -m vehicle_carbon_crossover examples/lifecycle/cn-ice-vs-bev.json --out results/lifecycle-cn
python -m vehicle_carbon_crossover examples/lifecycle/us-ice-vs-phev.json --lang en --units us --out results/lifecycle-us
```

手算例期末基准 3430、改进 3170 kg CO₂e/辆，净减排 260 kg；5000 km 有更换跳变，持续持平为 8611.1111 km。中国／美国各三组生命周期对照覆盖 ICE、BEV、HEV、PHEV，均为明确标识的原创合成清单，**不代表 GREET 结果或 ISO 核验**。完整仅指声明边界与排除项内完整；短期观察结果不包含提前报废抵扣，也不能导出为完整生命周期投资。

完整字段、事件边界、WTW／拆分因子防重叠、来源和可手算分解见 [生命周期说明](docs/lifecycle.md)／[English lifecycle guide](docs/lifecycle.en.md)。

## 英文和美国使用场景

```sh
python -m vehicle_carbon_crossover examples/us/ice-vs-bev.json --lang en --units us --out results/us-bev
python -m vehicle_carbon_crossover examples/us/ice-vs-hev.json --lang en --units us --out results/us-hev
python -m vehicle_carbon_crossover examples/us/ice-vs-phev.json --lang en --units us --out results/us-phev
python -m vehicle_carbon_crossover --lang en --help
```

三个美国示例使用 2024 年美元、10 辆车、5 年及 100,000 英里，覆盖燃油、纯电、非插混和插混。车辆能耗、制造排放和共同全能源链因子均为**合成假设**，不代表官方 CO₂e 因子或实车评级；未将 EPA 尾气 CO₂ 因子重标为 CO₂e。

原生美制输入设 `input_units="us"`，能耗用 `energy_per_100mi`，阶段里程用 `distance_mi`，汽油单位明确为 `USgal`，对应因子为 `kg CO2e/USgal`。1 英里=1.609344 公里，1 美制液体加仑=3.785411784 升。制造排放仍为 kg CO₂e/辆。MPG 请先换成 `100/mpg` USgal/100mi，MPGe 不作为实物燃油量输入。

`--units us` 控制图轴与新增 `display` 摘要，`--lang en` 控制帮助和报告语言；现有 `*_km`、分段 CSV 及车队 `abatement_t` 单位不变。后者恒为公吨，不能误读为美制短吨。`--horizon-mi` 可按英里截短，不能与 `--horizon-km` 同用。原生美制输入的 `--improved-energy`、`--factor` 也沿用原始美制单位。完整规则和美国示例解释见 [English / US guide](README.en.md) 及 [字段说明](docs/fields.en.md)。

## 修改假设

```sh
# 改进车油耗改成 6.0 L/100km：应在 48,000 km 持平
python -m vehicle_carbon_crossover examples/lightweight.json --improved-energy gasoline=6 --out results/less-savings

# 截止 20,000 km：期内未持平
python -m vehicle_carbon_crossover examples/lightweight.json --improved-energy gasoline=6 --horizon-km 20000 --out results/short

# 相对基准车节油 15%，并改变第 0 段因子
python -m vehicle_carbon_crossover examples/lightweight.json --savings-percent 15 --factor 0:gasoline=2.6 --out results/sensitivity
```

`--factor` 只修改现有共享因子的值，保留单位和其他元数据，并将来源标记为用户覆盖。若输入包含分车因子覆盖，它仍具有较高优先级。分阶段能耗请直接编辑 JSON，CLI 会拒绝用全局能耗参数覆盖分段能耗，避免歧义。

## 如何计算

每段每辆车的使用排放为：

```text
段里程 / 100 × Σ(各能源百公里用量 × 该能源排放因子)
累计排放 = 制造排放 + 累计使用排放
净减排 = 基准累计排放 − 改进累计排放
```

在每个阶段内做线性解析求交，不做按整数公里扫描。持续持平包含相等，定义为“从该里程起直到输入观察期末，改进车累计排放始终不高于基准”。期末负减排时返回 `null`；初始就较好且以后不变差时返回 0；期末恰好第一次相等时可返回期末里程。程序不外推期末以后的表现。

`status` 只描述期内是否出现过相等；初始就更好且全程没有相等时，仍可能为“期内未持平”，此时请结合 `sustained_breakeven_km=0` 解读。数值比较的绝对容差为 1e-8 kg CO₂e；输入应使用有意义的工程精度。

当前边界由用户输入决定，要求所有有效能源因子的 `boundary` 一致。制造排放由用户直接提供；维护、报废、回收、道路建设等只会在输入中被明确计入时反映。不同地区或年份的阶段可使用不同因子，但两辆车要采用一致的核算方法。

## 和另外两个项目交换数据

[`china-vehicle-benchmark`](https://github.com/robinlee0039-a11y/china-vehicle-benchmark) 导出的对照场景可直接作为本工具输入。JSON 契约见 [`docs/fields.md`](docs/fields.md)。

```sh
python -m vehicle_carbon_crossover examples/lightweight.json --out results --fleet-csv results/fleet_measure.csv --vehicle-count 10 --upfront-cost 7000 --net-cost 2800 --group city-sedan
```

导出的整项车队措施减排为 `900 / 1000 × 10 = 9 t CO₂e`。成本参数均为**整项车队措施成本**，不会再次乘以车辆数；`net_cost` 包含前期成本，负数代表节省。`scenario_id`、车辆数、评价年数、币种一起保留。CSV 可导入 [`abatement-budget`](https://github.com/robinlee0039-a11y/abatement-budget)，完整假设保留在同目录 `summary.json`。将多项措施合并时须使用相同评价期、币种和边界，确认跨组减排可相加。

负净减排方案可以分析，但不能作为正向减排措施导出。本工具不自行推断财务成本。

## 数据和测试范围

本仓库提供原有 4 组公制及 3 组美国对照，另有 6 组中美生命周期对照和 1 组生命周期手算例，均为合成数据，不收录真实车型全生命周期清单。50 项测试覆盖原有功能，以及制造防重计、能源上游拆分、防重叠、离散事件真交点／开区间、寿命终点抵扣、短期观察、不完整清单拒绝、边界／排除项／时期一致性、美制上游转换和完整车队交换。CLI 输出统一 UTF-8，保留 Windows 旧编码子进程回归。GitHub Actions 在 Linux / Windows 的 Python 3.11、3.12、3.13 上运行测试和演示。

欢迎通过 Issue 或 Pull Request 提供可复现输入、期望结果和来源。代码许可证见 [LICENSE](LICENSE)。
