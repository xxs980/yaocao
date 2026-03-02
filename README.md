# 四川卷烟周配额多Agent决策系统

本系统用于根据最近30周历史数据，给出“四川省每个区县、每个卷烟品类”的下周建议配额与预计毛利率。

核心目标：
- 稳定市场价格，避免倒挂。
- 提升结构（高毛利品类占比）与利润。
- 控制库存和资金占压风险。

## 1. 功能概览

- Web页面上传CSV，直接生成建议结果。
- 多Agent决策链路：
  - `DataValidationAgent`：数据清洗、字段校验、缺失假设处理。
  - `InternalAnalysisAgent`：库存健康、动销率、利润贡献、波动率分析。
  - `ExternalAnalysisAgent`：需求动量、价格倒挂、零售户意愿、外部风险分析。
  - `StrategyAgent`：投放节奏与方向规则引擎。
  - `AllocationOptimizerAgent`：区县总量约束下的品类配额优化。
  - `MarginEstimatorAgent`：预计毛利率与置信度估计。
- 输出字段：
  - `recommended_quota` 建议配额
  - `expected_margin_rate` 预计毛利率
  - `confidence` 置信度
  - `strategy_tags` 策略标签
  - `explanation` 可解释说明

## 2. 快速启动

```bash
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

浏览器打开：
- `http://127.0.0.1:8000/` Web界面
- `http://127.0.0.1:8000/docs` Swagger API文档

## 3. 输入数据格式

至少必须包含以下列：
- `week`
- `district_county`
- `cigarette_type`
- `quota`
- `actual_sales`
- `gross_margin_rate`

推荐附加列（用于增强策略质量）：
- `city`
- `inventory`
- `retail_price`
- `wholesale_price`
- `retailer_order_index`
- `policy_index`
- `competitor_index`

模板文件：
- `app/static/template.csv`

示例数据（30周）：
- `app/static/sample_data.csv`
- `app/static/history_30w_mock_sichuan.csv`（更贴近四川区县分布的模拟历史）
- `app/static/history_52w_mock_sichuan.csv`（52周模拟历史）
- `app/static/desensitized_field_sample.csv`（脱敏字段样例）

可重新生成模拟历史：

```bash
python app/data/build_mock_history.py --weeks 30 --output app/static/history_30w_mock_sichuan.csv
python app/data/build_mock_history.py --weeks 52 --output app/static/history_52w_mock_sichuan.csv
```

## 4. API

1. 健康检查
- `GET /api/health`

2. CSV上传预测
- `POST /api/recommendations/upload`
- `form-data` 字段：`file`（CSV）

3. JSON预测
- `POST /api/recommendations/json`
- Body:

```json
{
  "rows": [
    {
      "week": 1,
      "district_county": "锦江区",
      "cigarette_type": "大众A",
      "quota": 420,
      "actual_sales": 398,
      "gross_margin_rate": 0.082
    }
  ]
}
```

## 5. 当前策略逻辑（可继续迭代）

- 需求上行且动销接近满销：适度扩量。
- 价格倒挂或库存压力高：收紧投放优先稳价去库。
- 区县层面总量做二次平衡，防止局部过热或过冷。
- 毛利率估计结合趋势、倒挂风险、超配惩罚项。

## 6. 重要说明

- 本系统是“策略决策支持系统”，不是行政或法规替代。
- 若需生产化建议增加：
  - 真实工商协同约束（工业供给上限、合同量、调拨周期）
  - 节假日与事件特征
  - 更严格的A/B策略回测与在线监控
  - 权限审计和多角色审批流

# 安装环境
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
## 7. 策略参数配置化（新增）

你现在可以直接修改以下文件来调整策略，而不需要改代码：
- `app/config/segment_params.json`

配置内容包括：
- 档位与烟规映射（`premium` / `mid` / `mass`）
- 档位策略参数（稳价阈值、库存阈值、利润权重、配额上下限）
- 档位毛利预测参数（超配惩罚、趋势权重）

生效方式：
- 重新启动服务后自动生效。
- `StrategyAgent` 与 `MarginEstimatorAgent` 已统一从该配置读取参数。

## 8. 预设策略切换（新增）

已内置3套可切换预设：
- `stability_first` 稳价优先
- `profit_first` 利润优先
- `volume_first` 冲量优先

预设文件目录：
- `app/config/presets/`

一键应用：

```bash
python app/tools/apply_preset.py stability_first
python app/tools/apply_preset.py profit_first
python app/tools/apply_preset.py volume_first
```

执行后会覆盖：
- `app/config/segment_params.json`

并自动备份到：
- `app/config/segment_params.backup.json`

建议应用预设后重启服务。

## 9. 毛利率最大化目标（新增）

当前优化器已改为“毛利导向分配”：
- 在区县总量约束下，不再按比例平摊。
- 每个品规先锁定安全下限（保障动销与供给稳定），再把剩余配额优先分给高毛利、高需求、低倒挂风险品规。
- 同时受每品规上限约束，避免过量投放。

内部使用的毛利代理评分（用于分配权重）：
- 历史毛利率 × 需求强度 × 价格稳定性 × 利润贡献信号

## 10. 预设接口（新增）

- `GET /api/config/presets`：查询可用预设与当前预设
- `POST /api/config/preset/{preset_name}`：应用预设

前端已支持直接选择并应用预设。

## 11. 执行报告接口（新增）

接口：`POST /api/execution/report`

输入：
- `form-data` 上传历史CSV（与推荐接口相同字段）

输出：
- 汇总指标：总配额变化%、预计毛利变化%、动作分布
- 4个可下载文件路径：
  - 区县Top10重点品规
  - 品规毛利贡献变化
  - 区县一页式动作表
  - 执行摘要Markdown

前端已接入“生成执行报告”按钮，可直接一键生成并下载。

- 执行报告已新增地市维度文件：
  - `execution_city_summary.csv`（地市总量、毛利变化、建议动作）

## 12. 一键虚构并生成报告（新增）

接口：`POST /api/fabricate/report`

参数（Query）：
- `weeks`：历史周数，默认30
- `seed`：随机种子，默认20260302
- `preset`：策略预设，默认`profit_first`

返回内容：
- 执行汇总指标
- 报告文件下载链接（含地市汇总）
- 预览数据（地市Top、品规Top）
- 虚构源数据下载链接

前端已新增“虚构数据并生成报告”按钮，可直接运行全流程。

## 13. 多智能体协同（新增）

已定义5个协同智能体：
- `demand_agent` 需求洞察智能体
- `inventory_agent` 库存健康智能体
- `price_agent` 价盘稳定智能体
- `profit_agent` 利润优化智能体
- `coordinator_agent` 协同决策智能体

接口：`POST /api/agents/collaboration`
- 输入：历史CSV
- 输出：
  - 智能体角色定义
  - 协同消息轨迹（每个智能体的结构化结论）
  - 最终协同策略（weekly_strategy / allocation_rules / risks / kpis）

## 14. Qwen API 配置

默认已接入你提供的API参数；也可通过环境变量覆盖：
- `QWEN_MODEL`（默认: `qwen3-235b-instruct`）
- `QWEN_API_BASE`（默认: `http://10.200.30.101:60080/v1`）
- `QWEN_API_KEY`（默认: 你提供的key）

示例（PowerShell）：

```powershell
$env:QWEN_MODEL='qwen3-235b-instruct'
$env:QWEN_API_BASE='http://10.200.30.101:60080/v1'
$env:QWEN_API_KEY='gpustack_1ef7db4d8df8d48a_f56f3dc0aabd39aa0b00f79a6d531dbd'
```
