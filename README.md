# 销售预测 Pro - 使用说明

## 快速开始（5分钟上手）

### 第1步：准备销售数据Excel
你的销售数据Excel需要包含这些列（列名可以不一样，在yaml里配置映射）：

| 必需列 | 说明 | 示例值 |
|---------|------|---------|
| SKU | 商品编码 | 4918116 |
| 时间 | 月份（支持202312或2023-12格式） | 202312 |
| 成交商品件数 | 销量（用于预测） | 1234 |
| 成交金额 | 金额（可选） | 56780 |

**你的数据文件**：`C:/Users/EDY/Desktop/23.1月-26.3月销售&退货数据-4.7(1).xlsx`
- sheet: `销售底表`
- 列名：`SKU`, `时间`, `成交商品件数`, `成交金额`
- ✅ 已配置在 `config/projects/sfxq.yaml`

---

### 第2步：维护影响因子Excel（手动调整）

**模板文件**：`templates/因子维护模板.xlsx`

**使用方法**：
1. 复制 `templates/因子维护模板.xlsx` 到你的工作目录
2. 重命名为 `影响因子_项目名.xlsx`
3. 每个SKU一个sheet，sheet名=SKU编码
4. 在C6:N28区域手动填 `-1`, `0`, `1`：
   - `-1` = 负向影响（抑制销售）
   - `0` = 无影响
   - `1` = 正向影响（促进销售）

**22个影响因子（a-v）**：
| 代码 | 因子名 | 说明 |
|------|--------|------|
| a | 促销 | 满减/折扣/买赠 |
| b | 定价策略 | 涨价/降价 |
| c | 广告活动 | 信息流/搜索广告 |
| d | 新品发布 | 新品上市 |
| e | 竞品行动 | 竞品大促/新品 |
| f | 市场趋势 | 品类整体增长/下滑 |
| g | 产品生命周期 | 导入期/成长期/成熟期/衰退期 |
| h | 历史同期对比 | 去年同期销量参考 |
| i | 增长百分比 | 增长% |
| j | 蚕食百分比 | 蚕食% |
| k | 节假日/大促 | 618/双11/春节 |
| l | 季节性 | 6-8月旺季=1 |
| m | 特殊天气 | 雨天/高温影响 |
| n | 社交媒体趋势 | 小红书/抖音爆文 |
| o | 经济环境 | 消费信心指数 |
| p | 政策变化 | 监管/税收政策 |
| q | 供应链状态 | 缺货/现货 |
| r | 库存水平 | 高库存/低库存 |
| s | 渠道变化 | 新渠道/渠道失效 |
| t | 客群变化 | 新客群/老客流失 |
| 自然销售预测 | 自然销售预测 | 人工填写或公式 |
| 市场信息预测 | 市场信息预测 | 人工填写或公式 |

**自动预判的因子**（无需手动填）：
- `k. 节假日/大促`：技能自动识别中国法定节假日和电商大促
- `l. 季节性`：根据月份自动填（6-8月=1，其他=0）

---

### 第3步：配置yaml（复制改参数）

**已有配置**：`config/projects/sfxq.yaml`（丝芙格芮项目）

**新建项目**：
```bash
# 复制模板
cp config/projects/template.yaml config/projects/新项目名.yaml

# 编辑新yaml，改这些参数：
# - project.name: 项目中文名
# - data_source.file: 销售数据Excel路径
# - data_source.sheet: sheet名
# - data_source.sku_col: SKU列名
# - data_source.date_col: 日期列名
# - data_source.sales_col: 销量列名
# - factors.file: 因子Excel路径
# - model.min_history_months: 最少历史月数（默认6）
```

**`template.yaml` 格式**：
```yaml
project:
  name: "项目中文名"
  forecast_lead: 2          # 提前2个月预测

data_source:
  file: "销售数据.xlsx"
  sheet: "销售底表"
  sku_col: "SKU"
  date_col: "时间"
  sales_col: "成交商品件数"
  amount_col: "成交金额"   # 可选

factors:
  file: "影响因子.xlsx"
  auto_predict:
    - name: "节假日/大促"
      method: "holiday_calendar"
    - name: "季节性"
      method: "month_auto"

model:
  min_history_months: 6
  algorithm: "xgboost"

output:
  output_file: "预测结果_{date}.xlsx"
```

---

### 第4步：运行预测

```bash
cd ~/.workbuddy/skills/sales-forecast-pro

# 预测指定SKU（推荐，快速测试）
python run.py --project sfxq --sku 4918116,6088552,100048222624 --months 3 --verbose

# 预测所有SKU（慢，需要因子Excel里有所有SKU的sheet）
python run.py --project sfxq --months 3 --verbose

# 输出文件：./output/预测结果_YYYYMMDD.xlsx
```

**参数说明**：
| 参数 | 说明 | 默认值 |
|------|------|--------|
| `--project` | 项目名（对应config/projects/项目名.yaml） | **必需** |
| `--months` | 预测未来N个月 | 3 |
| `--sku` | 只跑指定SKU，逗号分隔 | 全部 |
| `--min-history` | 覆盖yaml里的最少历史月数 | 读yaml |
| `--output` | 指定输出文件路径 | `./output/预测结果_日期.xlsx` |
| `--verbose` | 显示详细日志 | 关闭 |

---

### 第5步：解读输出Excel

输出文件包含4个Sheet：

#### Sheet1: 预测结果
| 列名 | 说明 |
|------|------|
| SKU | 商品编码 |
| SKU名称 | 商品名 |
| 月份 | 预测月份（YYYY-MM-01） |
| 历史销量 | 去年同期销量 |
| 基线预测 | 时间序列模型预测值（未考虑因子） |
| 调整后预测 | 基线 + 因子调整 |
| 置信下限 | 95%置信区间下限 |
| 置信上限 | 95%置信区间上限 |
| 异常标注 | 异常原因（如有） |

**条件格式**：
- 调整后预测 > 基线 → 绿色背景（因子正向影响）
- 调整后预测 < 基线 → 红色背景（因子负向影响）

#### Sheet2: 因子权重
每个SKU的22个因子权重（模型从历史数据中学出来的）

| 列名 | 说明 |
|------|------|
| SKU | 商品编码 |
| 因子名 | a~v + 自然销售预测 + 市场信息预测 |
| 权重 | 权重值（正=正向影响，负=负向影响） |
| 置信度 | 权重的可信度（0~1） |

#### Sheet3: 模型评估
| 列名 | 说明 |
|------|------|
| SKU | 商品编码 |
| MAPE | 历史拟合平均绝对百分比误差（越小越准） |
| 训练样本数 | 用于训练的月数 |
| 测试样本数 | 用于验证的月数 |

**MAPE参考**：
- < 20%：优秀
- 20~50%：良好
- 50~100%：一般
- > 100%：较差（需要更多历史数据或调整因子）

#### Sheet4: 预测解释
每个SKU每个预测月的自然语言解释

| 列名 | 说明 |
|------|------|
| SKU | 商品编码 |
| 月份 | 预测月份 |
| 基线预测 | 时间序列预测值 |
| 调整后预测 | 因子调整后预测值 |
| 解释 | 自然语言解释（例："预测XX件，主要驱动：节假日(+8%)、广告活动(+5%)"） |

---

## 高级用法

### 1. 新增项目（复用技能）

```bash
# 1. 复制模板
cp config/projects/template.yaml config/projects/新项目.yaml

# 2. 编辑新yaml（改data_source和factors路径）

# 3. 准备销售数据Excel和因子Excel

# 4. 运行
python run.py --project 新项目 --months 3 --verbose
```

### 2. 调整因子列表

**方法1：直接编辑因子Excel**
- 在Excel里增删行（a-v区域）
- 修改 `core/factors.py` 里的 `FACTOR_NAMES` 列表（第8-30行）

**方法2：在yaml里配置**
```yaml
factors:
  factor_names:
    - "促销"
    - "定价策略"
    # ... 自定义因子列表
```

### 3. 调整月份范围

**因子Excel的月份范围**：
- 默认：2025-06 ~ 2026-05（12个月）
- 修改 `core/factors.py` 的 `parse_factor_excel` 函数（第78行）

**预测月份范围**：
- 用 `--months` 参数控制：`--months 6`（预测未来6个月）

### 4. 手动填"自然销售预测"和"市场信息预测"

在因子Excel的：
- 第4行（编号1）：填"自然销售预测"数值
- 第5行（编号2）：填"市场信息预测"数值

这些值会作为**基线预测的参考**（技能会自动学习它们和销量的关系）

---

## 常见问题

### Q1: 为什么很多SKU被跳过？
A: 因为 `min_history_months=6`（默认），SKU需要至少6个月的历史数据才能预测。
- 解决：降低门槛 → `config/projects/sfxq.yaml` 里改 `min_history_months: 3`
- 或：只预测有因子的SKU → 用 `--sku` 参数

### Q2: MAPE很高（>100%）怎么办？
A: 
1. 增加历史数据量（当前只用了39个月）
2. 检查因子填写是否正确（-1/0/1）
3. 尝试手动填"自然销售预测"和"市场信息预测"（提供基线参考）
4. 调整XGBoost参数（`core/model.py` 第26-35行）

### Q3: 如何批量更新因子Excel？
A: 
1. 用Excel的"填充"功能批量填0（如果没有活动）
2. 用筛选功能快速找到有大促的月份，填1
3. 用条件格式标注正向/负向因子

### Q4: 预测结果保存在哪里？
A: `./output/预测结果_YYYYMMDD.xlsx`
- 修改输出路径：在yaml里配置 `output.output_dir` 和 `output.output_file`

---

## 文件结构

```
sales-forecast-pro/
├── SKILL.md              # 技能描述（给AI看的）
├── README.md             # 使用说明（给你看的）
├── run.py                # 主入口
├── config/
│   ├── projects/
│   │   ├── template.yaml      # 配置模板（复制改参数）
│   │   └── sfxq.yaml        # 丝芙格芮项目配置
│   └── factors.yaml          # 因子定义（可选）
├── core/
│   ├── parse.py         # 数据解析
│   ├── factors.py       # 因子管理
│   ├── model.py        # 预测引擎
│   ├── explain.py      # 解释生成
│   └── output.py      # Excel输出
├── templates/
│   └── 因子维护模板.xlsx    # Excel模板（手动填因子）
└── output/                 # 预测结果输出目录
```

---

## 技能更新记录

- 2026-05-20：初始版本，支持丝芙格芮项目
  - 数据解析：支持202312和2023-12日期格式
  - 因子管理：支持手动维护+自动预判（节假日/季节性）
  - 预测引擎：XGBoost回归 + 时间序列基线
  - 输出：4个Sheet（预测结果/因子权重/模型评估/预测解释）
