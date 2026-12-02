---
name: xc-defect-rate-query
description: 查询与分析信创不良率系统的数据，覆盖「维修品质不良率报表」和「在保不良率」（逐年在保不良率、今年内存不良率、滚动12月不良率）两个菜单。当用户提到不良率、实际不良率、硬件更换不良率、供应商理论不良率、不良比对、不良率异常/超标、NA客户不良率、项目或物料不良率、在保报修率、在保实际故障率、内存不良率（DDR4/DDR5）、滚动12月不良率、故障率趋势，或要求筛选、排名、导出不良率数据时使用。通过不良率系统开放接口取数（只读），支持条件筛选、分组聚合 Top N、趋势对比和 Excel 导出。
---

# 不良率查询助手（xc-defect-rate-query）

```text
用户问题
  └─ 本 skill（运行在公网机器）
       └─ scripts/dr_query.py ──HTTP──> 不良率系统公网入口
            ├─ POST /quotationApi/sn/authenticate      登录换取 session_id（复用接口文档的认证接口）
            └─ POST /quotationApi/defect_rate/*         meta / query / aggregate（只读）
```

- 数据来自系统里**已预计算好的报表**，与页面展示一致；接口不提供刷新功能。
- 不直连数据库，所有取数都走上面的接口。

## 一、首次使用

1. 配置连接信息（二选一，**账号密码不写进对话、不写进命令**）：
   - 把 `scripts/config.ini.template` 复制为 `scripts/config.ini`，填写 `[api]` 下的 `base_url`、`l`、`p`、`d`；
   - 或设置环境变量 `DR_BASE_URL` / `DR_LOGIN` / `DR_PASSWORD` / `DR_DB`（优先级更高）。
   - `base_url`、账号由系统管理员提供；不清楚时向用户索要，不要猜。
2. 自检：`python scripts/dr_query.py ping`，返回 4 个报表的行数和数据刷新时间即表示连通。

下文命令中的 `scripts/` 指本 skill 目录下的 `scripts/`，执行时请换成实际路径。

## 二、命令速查

| 命令 | 用途 | 何时用 |
|---|---|---|
| `dr_query.py ping` | 登录 + 各报表行数、刷新时间 | 首次使用、怀疑数据旧了 |
| `dr_query.py meta --report <报表>` | 该报表的维度选项、字段字典、口径说明 | 不确定字段名/维度取值时 |
| `dr_query.py lookup --report <报表> --field <字段> --keyword <关键词>` | 列出库里**实际存在**的名称及行数 | 按项目名称、物料描述等文本字段筛选**之前** |
| `dr_query.py query --report <报表> ...` | 明细查询（与页面一致） | 看具体行、按条件筛选 |
| `dr_query.py aggregate --report <报表> --group-by ... --metrics ...` | 分组聚合 / Top N | "哪些最…"、按项目/分类汇总 |
| `dr_export.py --report <报表> ... --out x.xlsx` | 拉全量并导出 Excel | 用户要导出、要完整清单 |

**输出约定**（所有命令都输出一行 JSON）：

- 成功 `{"ok": true, "data": {...}}`；失败 `{"ok": false, "error": {"type": "...", "message": "..."}}`，退出码 1。
- `query`/`aggregate` 终端默认只输出前 50 条（`data.omitted` 为省略条数）。数据多时：缩窄条件，或加 `--save 文件.json` 保存完整结果，或 `--preview N` / `--raw`。
- `data.field_labels`（query）/`data.columns`（aggregate）给出字段中文名，`data.refreshed_at` 是数据刷新时间，`data.notes` 是该报表的口径说明。

## 三、报表与维度

| report | 页面 | 维度选项（命令行） | 默认 |
|---|---|---|---|
| `supply` | 维修品质不良率报表 | `--flag 0`（物料维度）/ `--flag 1`（项目维度） | 项目维度 |
| `warranty` | 逐年在保不良率 | `--year-mode natural`（自然年）/ `nth_year`（汇总第几年）；`--category-mode material/bundling/big_type/big_type_1/pro_2/pro_3` | 自然年 + 物料号 |
| `memory` | 今年内存不良率 | `--memory-type "DDR4内存"/"DDR5内存"`；`--category-mode material/bundling/sales_month`；`--year 2026` | DDR4 + 物料号 + 当年 |
| `rolling` | 滚动12月不良率 | `--year-range 2025-2026`；`--category-mode` 同 warranty | 上一年-当年 + 物料号 |

- **类别字段的含义随维度变化**：warranty/memory/rolling 的 `category` 列就是当前维度的值（物料号/备件大类…），中文名见返回的 `field_labels`。
- rolling 的 `month_01`…`month_12` 是 12 个滚动窗口，每个窗口的时间范围见 `field_labels`（如 `2025/12-2026/11`）。

## 四、筛选与排序语法

`--filter "字段 操作符 值"`，可重复写多个（AND）。值一律按文本写，服务端按字段类型转换。

| 写法 | 含义 |
|---|---|
| `exceed_rate>0`、`xl>=100`、`sjgz>0` | `>` `>=` `<` `<=` `=` |
| `xsnf!=汇总`、`xsnf<>汇总` | 不等于（**保留该字段为空的行**） |
| `proj_name_sn~银行`、`wldm~302-` | 包含匹配，不区分大小写（服务端自动两侧补 `%`）；值里自己写了 `%` 则按你写的模式匹配 |
| `wldm in (302-001,302-002)`、`xsnf not in (汇总)` | 集合 |
| `gysllbll is null`、`xl is not null` | 空值 |

- 排序：`--order "-exceed_rate"`（降序）/ `--order "proj_name_sn,wldm"`（多字段升序）；值以 `-` 开头时请加引号。
- 只返回需要的列：`--fields "proj_name_sn,wldm,sjbll,gysllbll,exceed_rate"`，能显著减少输出。
- 字段间比较等高级写法用 JSON：`--filters '[{"field":"sjbll_num","op":"gt","value_field":"gysllbll_num"}]'`。
- 全部字段见 `references/data-dictionary.md`。

**按项目名称等文本字段筛选（必读）** —— 查空、查错最常见的原因就是名称对不上：

- **不凭记忆、简写或口头简称构造查询条件。** 库里的项目名常与表格、邮件里的写法不同。例：库里是「…2021年至2022年PC服务器**集中采购**补充采购第二期（IT云四期）」，表格里写「2021-2022年PC服务器**集采**补充采购第二期」，两者互相搜不到。简写还会命中不相干的项目（实际数据里「集采」命中 131 个项目，却不包含这个目标项目），查出来的不是空而是一批错误结果。
- **先 `lookup` 再查。** 用短关键词（客户名 + 批次词，如 `--keyword "PC服务器集中采购"`）列出库里实际存在的名称，再把返回的 `value` **原样**作为 `=` 的值，保留空格、括号、全半角、下划线。关键词里不要带年份区间（「2021-2022」/「2021年至2022年」写法不一）、括号、空格和简写；需要多个词时写成多个 `~` 条件（多个条件是 AND）。
- **命中多个名称先确认，不要自己挑一个。** 同一客户常有名称相近的兄弟项目（如「…第二期-1100台」「…第二期-FZ项目」）。把候选名称连同行数列给用户确认；用户明确要全部时再全部展示，并逐行注明各属哪个项目。
- 已知 CRM 立项编号时优先用 `crm_no_sn=编号`；但同一编号仍可能对应多个项目名，回答时注明。
- `lookup` 返回 `truncated: true` 表示命中数达到上限、没有列全，要细化关键词。

**派生字段（重点）** —— 率值在库里是带 `%` 的文本，筛选/排序请用下面这些数值字段：

| 报表 | 字段 | 含义 |
|---|---|---|
| supply | `exceed_rate` | 实际不良率 − 供应商理论不良率（百分点）。`> 0` 即"不良率异常"；**基线未配置时为空，不计入** |
| supply | `hw_exceed_rate` | 硬件更换不良率 − 供应商理论不良率 |
| supply | `hw_gys_ratio` | 硬件更换不良率 / 供应商理论不良率；`>= 0.8` 且 `is_na_customer=是` 为 NA 客户告警口径 |
| supply | `sjbll_num` `hardware_rate_num` `gysllbll_num` | 三个率值的数值形式 |
| warranty | `defect_rate_num` `actual_fault_rate_num` | 在保报修率、在保实际故障率的数值形式 |
| memory | `defect_rate_num` `actual_fault_rate_num` | 月报修率、月实际故障率的数值形式 |
| rolling | `month_01_num`…`month_12_num` | 各窗口数值形式 |
| rolling | `avg_num` / `trend_num` | 12 个窗口均值 / 最近窗口 − 首窗口（`> 0` 表示趋势上升） |

聚合指标（`--metrics`，逗号分隔）：`count`、`sum_sjgz`（累计实际故障）、`avg_xl`、`max_exceed_rate`、字段名（默认求和，如 `xl`）、`ratio:分子/分母`（加权比率，百分数，可加 `:别名`）。

## 五、处理流程

```text
用户问题
  ├─ 不知道用哪个字段/维度？ ──────────────> meta --report <报表>
  ├─ 看具体明细（某项目/物料/年份…） ───────> query（--filter 缩小范围，--fields 精简列）
  ├─ "哪些最…" / 按项目、分类、故障件汇总 ──> aggregate（group_by + metrics + --limit）
  ├─ 需要全量或本地再计算 ──────────────────> query --all --save 文件.json
  └─ 要 Excel ──────────────────────────────> dr_export.py
```

1. 把问题映射到报表与维度（见第三节），不确定维度取值先 `meta`。
2. 能用服务端筛选/排序/聚合就不要把全量拉回来算。
3. **查空处理**（`total` 为 0）：查空不等于系统里没有数据。
   - 按名称、描述等文本字段筛选的：用 `lookup` 确认库里的完整名称后重查；
   - 其他条件：用 `meta` 核对维度取值，或去掉部分 `--filter` 逐个放宽排查；
   - 仍为空：如实说明用了哪些条件、均未匹配，以及可能的原因（如项目名为空的行无法按名称查到，可另查 `proj_name_sn is null` 的行数），**不要直接回答"没有数据"**。
4. 更多的分析套路见 `references/query-recipes.md`（按需读取，不必每次都读）。

## 六、常用配方

```bash
# 0) 按项目名称查询：先确认库里的完整名称，再用返回的名称原样查询（不要用表格里的简写）
python scripts/dr_query.py lookup --report supply --field proj_name_sn --keyword "PC服务器集中采购"
python scripts/dr_query.py query --report supply --flag 1 --filter "proj_name_sn=中国移动2021年至2022年PC服务器集中采购补充采购第二期（IT云四期）" --filter "xsnf=汇总" --order "-sjbll_num" --fields "proj_name_sn,crm_no_sn,wldm,wlms,xl,bxsl,sjgz,sjbll,gysllbll,exceed_rate" --preview 30

# 1) 不良率异常的项目+物料（实际不良率 > 供应商理论不良率），超标幅度降序
python scripts/dr_query.py query --report supply --flag 1 --filter "exceed_rate>0" --order "-exceed_rate" --fields "proj_name_sn,crm_no_sn,wldm,wlmc,xsnf,xl,sjgz,sjbll,gysllbll,exceed_rate" --preview 20

# 2) 每个异常项目有多少条异常记录、最大超标幅度
python scripts/dr_query.py aggregate --report supply --group-by proj_name_sn --metrics "count,max_exceed_rate" --filter "exceed_rate>0" --limit 30

# 3) NA 客户预警（与系统邮件告警同口径：NA客户 且 硬件更换不良率/供应商理论不良率 ≥ 80%）
python scripts/dr_query.py query --report supply --flag 1 --filter "is_na_customer=是" --filter "hw_gys_ratio>=0.8" --filter "xsnf!=汇总" --order "-hw_gys_ratio" --fields "proj_name_sn,crm_no_sn,wldm,wlmc,xsnf,xl,sjgh,hardware_rate,gysllbll,hw_gys_ratio" --preview 20

# 4) 项目实际不良率 Top 10（按"汇总"合计行，销量≥100 避免小样本虚高）
python scripts/dr_query.py aggregate --report supply --group-by proj_name_sn --metrics "sum_sjgz,sum_xl,ratio:sjgz/xl:rate" --filter "xsnf=汇总" --filter "xl>=100" --order "-rate" --limit 10

# 5) 某物料在四个报表中的表现（物料 360°）
python scripts/dr_query.py query --report supply --flag 0 --filter "wldm=302-001644" --fields "wldm,wlms,xsnf,xl,bxsl,sjgz,sjbll,gysllbll,exceed_rate"
python scripts/dr_query.py query --report warranty --category-mode material --filter "category=302-001644" --order natural_year --fields "category,sales_year,natural_year,sales_num,warranty_num,repair_num,actual_fault_num,defect_rate,actual_fault_rate"
python scripts/dr_query.py query --report rolling --category-mode material --filter "category=302-001644" --fields "category,month_01,month_06,month_12,trend_num,avg_num"
```

- 聚合指标的别名只能用英文（如 `ratio:sjgz/xl:rate`）。
- 在保不良率按"在保数量"做分母：排名类查询请加 `warranty_num>=100` 之类的条件，排在最前的往往是分母极小的行。

## 七、导出 Excel

```bash
# 直接按条件拉全量导出（自动翻页，默认上限 5 万行）
python scripts/dr_export.py --report supply --flag 1 --filter "exceed_rate>0" --out "不良率异常项目.xlsx"

# 或把 dr_query.py --save 的结果文件转成 Excel（不重复请求接口）
python scripts/dr_export.py --from-json anomaly.json --out "anomaly.xlsx"
```

导出文件带「查询说明」页，记录维度、筛选条件、数据刷新时间。未安装 openpyxl 时自动导出 CSV。成功后把文件路径告诉用户。

## 八、回答规范

1. **先结论后明细**：第一句给出命中条数（`total`）和最关键的 1~3 个发现，再给表格。
2. **每次都交代口径**：末尾注明数据刷新时间（`refreshed_at`）、所用报表与维度、筛选条件。
3. **表格**：表头用 `field_labels` 里的中文名；默认每页不超过 20 行，超出时说明总数并建议导出或翻页（`--page N`）。
4. **率值与差值**：率值保留原样（如 `46.88%`）；`exceed_rate` 说成"高出 x.xx 个百分点"；`hw_gys_ratio` 转成百分比或倍数表述。
5. **必须提示小样本**：不良率类指标在销量很小时会虚高（实际数据中存在销量 2 台、不良率 5000% 的行）。异常/排名类回答默认带上销量列，并单独指出销量很小的行，询问是否要加销量阈值。
6. **区分空值含义**：`sjbll` 为空或 `/` 表示销量缺失无法计算；`gysllbll` 为空表示未配置供应商理论不良率（按既定口径不算异常，不要说成"达标"）。
7. **不臆造**：只基于接口返回的数据作答；接口报错时如实说明 `error.message` 与处理建议。
8. 涉及"项目名称"时以 `proj_name_sn`（项目名称_溯源）为准；`crm_no_sn` 为 `暂无` 或项目名为空的行要如实说明是溯源信息缺失。
9. **名称对不上要明说**：用户给的名称在库里找不到、或匹配到多个相近项目时，先把系统里的准确名称（连同行数）和差异点告诉用户，再给数据；数据范围以确认后的名称为准，并在口径说明里写明实际使用的名称。

## 九、排障

| error.type | 常见原因 | 处理 |
|---|---|---|
| `config` | 未配置 `config.ini` / 环境变量，或 ini 格式错误 | 按第一节配置；不要把密码回显给用户 |
| `auth` | 账号/密码/库名不对，或会话失效 | 核对 `l` `p` `d`；脚本已自动重登一次 |
| `network` | 公网入口不通、超时 | 用 `ping` 复测，向用户确认 `base_url` 与网络 |
| `param` | 字段名/维度取值/筛选写法有误 | 按 `message` 修正，或 `meta --report` 查字段 |
| `server` | 服务端异常 | 告知用户联系系统管理员查服务日志 |

排障需要堆栈时设置 `DR_DEBUG=1`（堆栈输出到 stderr）。

## 参考资料

- `references/data-dictionary.md`：四个报表的全部字段、中文名、口径说明
- `references/query-recipes.md`：按场景整理的查询配方（异常、NA 预警、Top N、趋势、物料 360° 等）
- `references/api.md`：接口协议、参数语法、限制与服务端实现位置（维护接口时看）
