# 查询配方

命令中的 `scripts/` 指本 skill 的 `scripts/` 目录。示例里的物料号、项目关键词、年份请替换为用户给的值。
每条配方后的「展示要点」是回答时需要额外说明的内容，通用规范见 SKILL.md 第八节。

## 零、按项目名称等文本字段查询（先做这一步）

### R0 确认库里的完整名称

用户给了项目名称（或物料描述、故障件名称）要查数据时，**先查名称，再查数据**。表格、邮件里的名称常是简写或另一种写法，直接拿去筛选会查空或查错。

```bash
python scripts/dr_query.py lookup --report supply --field proj_name_sn --keyword "PC服务器集中采购"
```

- 关键词选库里**稳定的核心词**：客户名 + 批次词（如 `PC服务器集中采购`、`鲲鹏服务器`），不要带年份区间、括号、空格和简写。
- 命中多个名称（同客户的兄弟项目）时，列给用户确认是哪一个；确认后用返回的 `value` 原样做精确筛选：

```bash
python scripts/dr_query.py query --report supply --flag 1 --filter "proj_name_sn=中国移动2021年至2022年PC服务器集中采购补充采购第二期（IT云四期）" --filter "xsnf=汇总" --order "-sjbll_num" --fields "proj_name_sn,crm_no_sn,wldm,wlms,xl,bxsl,sjgz,sjbll,gysllbll,exceed_rate" --preview 30
```

- 简写可能命中不相干项目：实际数据里「集采」命中 131 个项目，但目标项目写的是「集中采购」。所以关键词要用全称里的核心词。
- 同一个 CRM 立项编号可能对应多个项目名（如 `XTBYS230810096` 下有两个名称），按编号查时要在回答里注明。

## 一、维修品质不良率报表（supply）

### R1 不良率异常的项目/物料

"哪些项目不良率超标"、"实际不良率高于供应商理论不良率的物料"。

```bash
python scripts/dr_query.py query --report supply --flag 1 --filter "exceed_rate>0" --order "-exceed_rate" --fields "proj_name_sn,crm_no_sn,wldm,wlmc,xsnf,xl,sjgz,sjbll,gysllbll,exceed_rate" --preview 20
```

- 口径：`exceed_rate = 实际不良率 − 供应商理论不良率`，按页面两位小数比较；**未配置供应商理论不良率的行不计入**。
- 默认同时包含年份行和 `汇总` 行；只看合计加 `--filter "xsnf=汇总"`，只看分年加 `--filter "xsnf!=汇总"`。
- 展示要点：按项目归并说明；高亮销量很小（如 `xl < 10`）的行并询问是否加销量阈值（`--filter "xl>=10"`）。

### R2 异常按项目汇总

"每个项目有多少异常物料、超标最多的是哪个项目"。

```bash
python scripts/dr_query.py aggregate --report supply --group-by proj_name_sn --metrics "count,max_exceed_rate,sum_sjgz" --filter "exceed_rate>0" --limit 30
```

- 默认按记录数降序；想按超标幅度排加 `--order "-max_exceed_rate"`。
- 项目名为空的分组是溯源信息缺失的数据，回答时单独说明。

### R3 物料维度的异常

不区分项目，看某个物料整体是否超标。

```bash
python scripts/dr_query.py query --report supply --flag 0 --filter "exceed_rate>0" --order "-exceed_rate" --fields "wldm,wlms,wlmc,xsnf,xl,bxsl,sjgz,sjbll,gysllbll,exceed_rate" --preview 20
```

### R4 NA 客户预警

与系统每日邮件告警同口径：NA 客户，且 硬件更换不良率 / 供应商理论不良率 ≥ 80%。

```bash
python scripts/dr_query.py query --report supply --flag 1 --filter "is_na_customer=是" --filter "hw_gys_ratio>=0.8" --filter "xsnf!=汇总" --order "-hw_gys_ratio" --fields "proj_name_sn,crm_no_sn,wldm,wlmc,xsnf,xl,sjgh,hardware_rate,gysllbll,hw_gys_ratio" --preview 20
```

- `hw_gys_ratio` 是倍数：`0.98` 即达到基线的 98%，`48.7` 即约为基线的 49 倍。
- 只看 NA 客户的全部项目（不设阈值）去掉 `hw_gys_ratio>=0.8`。

### R5 项目实际不良率 Top N

```bash
python scripts/dr_query.py aggregate --report supply --group-by proj_name_sn --metrics "sum_sjgz,sum_xl,ratio:sjgz/xl:rate" --filter "xsnf=汇总" --filter "xl>=100" --order "-rate" --limit 10
```

- 用 `xsnf=汇总` 的合计行做分子分母，避免年份行重复累计。
- `xl>=100` 是示例阈值，按用户口径调整；阈值越小越容易出现虚高。
- 硬件更换口径把指标换成 `ratio:sjgh/xl:rate`。

### R6 某项目下的物料明细

先按 R0 用 `lookup` 确认完整项目名称，再用返回的名称精确筛选（下面用关键词 `~` 的写法只适合名称核心词唯一、且已确认没有同名兄弟项目的情况）：

```bash
python scripts/dr_query.py query --report supply --flag 1 --filter "proj_name_sn~PC服务器集中采购第二期" --filter "xsnf=汇总" --order "-sjbll_num" --fields "proj_name_sn,crm_no_sn,wldm,wlms,wlmc,xl,bxsl,sjgh,sjgz,sjbll,hardware_rate,gysllbll,blbd" --preview 30
```

- `~` 是包含匹配：名称里的「集中采购」「至」等写法与关键词不同就匹配不到，所以关键词只取核心词，不要照抄用户的简写或年份区间。
- 已知 CRM 立项编号时用 `--filter "crm_no_sn=编号"` 更稳。
- 注意：`-sjbll_num` 排序时空值（销量缺失）排在最后。

### R7 未配置供应商理论不良率的物料

"哪些物料没有基线"。

```bash
python scripts/dr_query.py query --report supply --flag 0 --filter "gysllbll is null" --filter "xsnf=汇总" --order "-bxsl" --fields "wldm,wlms,wlmc,xl,bxsl,sjgz,sjbll,blbd" --preview 20
```

- 这些行页面上显示为"不良比对=高"（红字），但并非超标，属于缺基线，建议补充供应商理论不良率。

### R8 有报修但算不出不良率的记录

```bash
python scripts/dr_query.py query --report supply --flag 1 --filter "sjbll is null" --filter "bxsl>0" --order "-bxsl" --fields "proj_name_sn,crm_no_sn,wldm,wlmc,xsnf,xl,bxsl,sjgz,blbd" --preview 20
```

- 原因是销量缺失（BOM 中找不到对应年份的销量），属于基础数据问题。

### R9 按故障件名称汇总故障

"哪类部件故障最多、未复现占比高"。

```bash
python scripts/dr_query.py aggregate --report supply --flag 0 --group-by wlmc --metrics "sum_bxsl,sum_sjgz,sum_sjgh,sum_wfxgz,ratio:sjgz/bxsl:fault_rate,ratio:wfxgz/bxsl:nfr_rate" --filter "xsnf=汇总" --order "-sum_sjgz" --limit 20
```

- 用物料维度（`--flag 0`）的汇总行统计，不会因同一物料出现在多个项目里而重复。
- `fault_rate` 是确认故障占报修数量的百分比，`nfr_rate` 是未复现占比；别名只能用英文。
- 维修品质报表没有备件分类字段，要按备件大类/产品分类分析请用 warranty 报表（见 R13）。

### R10 物料 360°

同一个物料在四个报表里的表现，适合"这个物料质量怎么样"。

```bash
python scripts/dr_query.py query --report supply --flag 0 --filter "wldm=302-001644" --fields "wldm,wlms,xsnf,xl,bxsl,sjgh,sjgz,sjbll,hardware_rate,gysllbll,exceed_rate"
python scripts/dr_query.py query --report warranty --category-mode material --filter "category=302-001644" --order natural_year --fields "category,sales_year,natural_year,sales_num,warranty_num,repair_num,actual_fault_num,defect_rate,actual_fault_rate"
python scripts/dr_query.py query --report rolling --category-mode material --filter "category=302-001644" --fields "category,month_01,month_06,month_12,trend_num,avg_num"
python scripts/dr_query.py query --report memory --category-mode material --filter "category=302-001644" --order sales_month --fields "category,sales_month,sales_num,repair_num,actual_fault_num,defect_rate,actual_fault_rate"
```

- 在保/内存/滚动报表对历史料号做了归一（`-00` 段按 `-10` 段汇总），查询时用归一后的物料号。
- 内存报表只有内存类物料有数据，非内存物料返回空属正常。

## 二、逐年在保不良率（warranty）

### R11 某物料的逐年趋势

```bash
python scripts/dr_query.py query --report warranty --category-mode material --filter "category=302-001644" --order natural_year --fields "category,material_desc,sales_year,natural_year,sales_num,warranty_num,repair_num,actual_fault_num,defect_rate,actual_fault_rate" --preview 50
```

- 每一行是"某年销售的机器在第几年"的在保与报修情况，回答时按销售年份分组看趋势。
- 三个以上销售年份时输出较长，可加 `--save` 后再按年份汇总。

### R12 "第几年"故障率曲线

不区分销售年份，看机器出厂后第几年的在保故障率最高。

```bash
python scripts/dr_query.py query --report warranty --year-mode nth_year --category-mode material --filter "category=302-001644" --order years --fields "category,years,sales_num,warranty_num,repair_num,actual_fault_num,defect_rate,actual_fault_rate"
```

### R13 备件分类在保故障率 Top N

```bash
python scripts/dr_query.py aggregate --report warranty --category-mode big_type_1 --group-by category --metrics "sum_repair_num,sum_warranty_num,ratio:actual_fault_num/warranty_num:rate" --filter "natural_year=2026" --filter "warranty_num>=100" --order "-rate" --limit 15
```

- 把 `2026` 换成要分析的自然年；不加年份条件会把多个自然年的在保数量累加。
- 其他维度把 `--category-mode` 换成 `big_type` / `pro_2` / `pro_3` / `bundling`。

## 三、今年内存不良率（memory）

### R14 内存月度趋势与物料排名

```bash
python scripts/dr_query.py query --report memory --memory-type "DDR5内存" --category-mode sales_month --order sales_month --fields "sales_month,sales_num,repair_num,actual_fault_num,defect_rate,actual_fault_rate"
python scripts/dr_query.py aggregate --report memory --memory-type "DDR5内存" --category-mode material --group-by category --metrics "sum_sales_num,sum_actual_fault_num,ratio:actual_fault_num/sales_num:rate" --filter "sales_num>=50" --order "-rate" --limit 15
```

- 第一条看整体逐月走势，第二条找问题物料；DDR4 把 `--memory-type` 换成 `DDR4内存`。
- 比较两种内存时各查一次再对比，不要把两次结果混在一张表里。

## 四、滚动12月不良率（rolling）

### R15 趋势上升的物料 / 分类

```bash
python scripts/dr_query.py query --report rolling --category-mode material --filter "trend_num>0" --order "-trend_num" --fields "category,month_01,month_06,month_12,trend_num,avg_num" --preview 20
python scripts/dr_query.py aggregate --report rolling --category-mode pro_2 --group-by category --metrics "max_avg_num,max_trend_num" --order "-max_avg_num" --limit 15
```

- `trend_num = 最近窗口 − 首窗口`，大于 0 表示最近 12 个月比两年前同期上升。
- 表头用 `field_labels` 里每个窗口对应的时间范围，不要直接写 month_01。
- 想看上一个年份范围加 `--year-range`，可选值用 `meta --report rolling` 查。

## 五、导出

```bash
python scripts/dr_export.py --report supply --flag 1 --filter "exceed_rate>0" --out "不良率异常项目.xlsx"
python scripts/dr_export.py --report warranty --category-mode material --filter "natural_year=2026" --filter "warranty_num>0" --out "2026年在保不良率.xlsx"
```

导出默认最多 5 万行，超出会报错提示缩窄条件（或用 `--max-rows` 放宽）。
