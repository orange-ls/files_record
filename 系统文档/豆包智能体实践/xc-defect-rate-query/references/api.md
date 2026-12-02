# 不良率开放接口说明

面向接口维护者，以及 skill 脚本报错时需要排查的人。调用方一般只需用 `scripts/dr_query.py`，不必直接拼请求。

## 1. 协议

- 全部为 `POST`，`Content-Type: application/json`，请求体是**扁平 JSON**，参数直接放在顶层：`{"report": "supply", "flag": "1"}`。
  不要包成 JSON-RPC 2.0 的 `{"jsonrpc": "2.0", "params": {...}}`：`quotationApi` 下的接口都从请求体顶层取参，包起来服务端取不到（表现为认证返回「入参d不能为空」）。
- 响应：`{"jsonrpc": "2.0", "id": null, "result": {"code": 200, "message": "查询成功", "data": {...}}}`。
- 出错时 `result.code` 为 400（入参不合法，`message` 说明原因）或 500（服务端异常，细节只在服务日志）；未登录或会话过期时返回 JSON-RPC `error`：`{"code": 100, "message": "Odoo Session Expired"}`。
- 沿用《溯源系统对接官网接口文档》的登录方式：先调认证接口拿 `session_id`，之后请求头带 `Cookie: session_id=...`。

| 接口 | 路径 | 作用 |
|---|---|---|
| 认证（已有，xc_sn 模块） | `/quotationApi/sn/authenticate` | 入参 `l` 用户名、`p` 密码、`d` 数据库；返回 `data.session_id` |
| 元数据 | `/quotationApi/defect_rate/meta` | 报表清单、维度选项、字段字典、行数、数据刷新时间 |
| 明细查询 | `/quotationApi/defect_rate/query` | 与页面一致的明细，支持筛选/排序/分页 |
| 聚合查询 | `/quotationApi/defect_rate/aggregate` | 分组 + 指标，用于 Top N |

curl 示例（把主机和账号换成实际值；**不要把密码写进会提交的文件**）：

```bash
# 1) 登录，取 result.data.session_id
curl -s -X POST "$BASE_URL/quotationApi/sn/authenticate" -H "Content-Type: application/json" \
  -d '{"l":"用户名","p":"密码","d":"库名"}'

# 2) 查询不良率异常的项目+物料
curl -s -X POST "$BASE_URL/quotationApi/defect_rate/query" -H "Content-Type: application/json" \
  -H "Cookie: session_id=上一步返回的值" \
  -d '{"report":"supply","flag":"1","page_size":20,
      "filters":[{"field":"exceed_rate","op":"gt","value":0}],"order":["-exceed_rate"],
      "fields":["proj_name_sn","wldm","xsnf","xl","sjbll","gysllbll","exceed_rate"]}'
```

## 2. meta

无入参。`data.reports[]` 每项：

| 键 | 说明 |
|---|---|
| `report` / `name` / `menu` | 报表标识、名称、对应菜单 |
| `dims[]` | 维度参数：`name`（入参名）、`label`、`default`、`options[{value,label}]` |
| `fields[]` | 全部可查询字段：`name`、`label`（中文名）、`type`（text/int/num）、`derived` |
| `default_fields` / `notes` | 默认返回字段、口径说明 |
| `row_count` / `refreshed_at` | 行数、数据刷新时间（北京时间） |

另外 `data.filter_ops`、`data.agg_funcs`、`data.limits` 列出支持的操作符与限制。

## 3. query

| 入参 | 必填 | 说明 |
|---|---|---|
| `report` | 是 | `supply` / `warranty` / `memory` / `rolling` |
| 维度参数 | 否 | supply：`flag`（0 物料维度 / 1 项目维度，默认 1）；warranty：`year_mode`（natural / nth_year）、`category_mode`；memory：`memory_type`、`category_mode`、`year`；rolling：`year_range`（如 `2025-2026`）、`category_mode`。取值见 meta，缺省用默认值 |
| `filters[]` | 否 | 元素为 `{"field": 字段, "op": 操作符, "value": 值}`，或字段间比较 `{"field": A, "op": "gt", "value_field": B}`；也接受 `[字段, 操作符, 值]` 数组简写 |
| `order[]` | 否 | `"字段"` 升序、`"-字段"` 降序，或 `{"field", "dir"}`；空值恒排最后。缺省按页面顺序 |
| `fields[]` | 否 | 返回字段；缺省为页面展示字段。也可传逗号分隔字符串 |
| `page` / `page_size` | 否 | 从 1 开始；`page_size` 默认 100、上限 1000 |

`filters` 操作符：

| op | SQL 含义 | 备注 |
|---|---|---|
| `eq` / `neq` | `=` / `<>` | `neq` 同时保留字段为空的行 |
| `gt` / `gte` / `lt` / `lte` | 大小比较 | 文本率值请用对应的 `_num` 派生字段 |
| `like` | `ILIKE` | **包含匹配**：值里没有 `%` 时服务端自动两侧补 `%`，并把值里的 `_`、`\` 当字面量；值里带了 `%` 则按你写的模式匹配。只能用于文本字段 |
| `in` / `not_in` | `= ANY(...)` / `<> ALL(...)` | `value` 为数组，最多 500 个；空数组匹配不到任何行 |
| `is_null` / `not_null` | `IS NULL` / `IS NOT NULL` | 无需 `value` |

`data` 返回：`total`、`page`、`page_size`、`pages`、`records[]`、`fields`、`field_labels`、`context`（实际生效的维度）、`notes`、`refreshed_at`。

## 4. aggregate

| 入参 | 必填 | 说明 |
|---|---|---|
| `report`、维度参数、`filters` | 同 query | 先筛选再分组 |
| `group_by[]` | 是 | 1~3 个非派生字段，也可传逗号分隔字符串 |
| `metrics[]` | 否 | 缺省为记录数。元素可以是对象或字符串简写（见下） |
| `order[]` | 否 | 只能用分组字段或指标别名；缺省按第一个指标降序 |
| `limit` | 否 | 默认 50，上限 500 |

指标写法：

| 写法 | 含义 | 结果列名 |
|---|---|---|
| `{"func": "count"}` 或 `"count"` | 记录数 | `count` |
| `{"func": "sum", "field": "sjgz"}` 或 `"sum_sjgz"` 或 `"sjgz"` | 求和（`avg` / `max` / `min` 同理） | `sum_sjgz` |
| `{"func": "ratio", "numerator": "sjgz", "denominator": "xl"}` | `SUM(分子)*100 / SUM(分母)`，分母合计为 0 时为空 | `rate_sjgz_per_xl` |

- 任何指标都可用 `"as": "别名"` 改名，别名需满足 `^[a-z_][a-z0-9_]*$`，且不能与分组字段或其他指标重名。
- 字段名、操作符、聚合函数、表名全部走服务端白名单；入参值只进入 SQL 参数，不参与拼接。

`data` 返回：`columns[{name,label}]`、`records[]`、`context`、`limit`、`refreshed_at`。

## 5. 限制与口径

- 单页最多 1000 行；筛选条件最多 20 个；排序字段最多 5 个；聚合最多返回 500 行、分组最多 3 个字段。
- 接口只读，不提供数据刷新；数据新鲜度看 `refreshed_at`，刷新由系统定时任务负责。
- 字段口径、派生字段含义见 `data-dictionary.md`。
- 维修品质报表同一「项目+物料」有年份行和 `汇总` 行，聚合时注意用 `xsnf` 限定，避免重复累计。

## 6. 服务端实现与部署

| 内容 | 位置（仓库 `xc_addons/xc_defect_rate/`） |
|---|---|
| 报表定义（表、字段、派生表达式、口径） | `report_query_engine.py` 的 `REPORTS` |
| SQL 构建（白名单、参数化） | `report_query_engine.py` 的 `build_query_sql` / `build_aggregate_sql` |
| 执行与结果组装 | `models/defect_rate_open_query.py`（`xc.defect.rate.open.query`） |
| 路由、统一返回、日志、异常回滚 | `controllers/defect_rate_open_api.py` |

- 路由 `auth='user'`：任意能登录的内部账号均可查询（按需求确认的口径），未做菜单权限组校验。
- 安全措施：表名/字段/操作符白名单 + 占位符参数；入参、出参摘要写日志；500 不向前端暴露异常细节。
- 存量风险提醒：认证接口 `/quotationApi/sn/authenticate`（xc_sn 模块）会把入参连同密码明文写进日志，不在本次改动范围内，建议单独治理。
- 新增或调整字段：改 `REPORTS` 里对应报表的 `fields` / `default_fields`，meta、查询、聚合自动生效，无需改控制器。
- 上线步骤：功能分支合并 → 升级模块 `python odoo-bin -c odoo.conf -d <库> -u xc_defect_rate --stop-after-init` → 网关放行 `/quotationApi/defect_rate/*`（认证接口已对外） → 用 `dr_query.py ping` 验证。

## 7. 测试

```bash
# 离线单测（不需要数据库）
python xc_addons/xc_defect_rate/scripts/test_defect_rate_open_api.py
# 连开发库的只读冒烟：执行各报表查询/聚合 SQL，并做口径自检
python xc_addons/xc_defect_rate/scripts/smoke_open_query_db.py
# skill 脚本自测（本地假服务，按真实服务端的方式从请求体顶层取参）
python scripts/test_dr_query.py
```
