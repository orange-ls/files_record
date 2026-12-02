# -*- coding: utf-8 -*-
"""不良率开放接口查询引擎（纯 Python，不依赖 Odoo，便于离线单测）

表名、字段、操作符、聚合函数全部走白名单；外部入参只会进入占位符参数，不参与 SQL 拼接。
"""
import datetime
import json
import re

REPORT_SUPPLY = 'supply'
REPORT_WARRANTY = 'warranty'
REPORT_MEMORY = 'memory'
REPORT_ROLLING = 'rolling'

FILTER_OPS = ('eq', 'neq', 'gt', 'gte', 'lt', 'lte', 'like', 'in', 'not_in', 'is_null', 'not_null')
AGG_FUNCS = ('count', 'sum', 'avg', 'max', 'min', 'ratio')
AGG_FUNC_LABELS = {'sum': '累计', 'avg': '平均', 'max': '最大', 'min': '最小'}
MAX_PAGE_SIZE = 1000
DEFAULT_PAGE_SIZE = 100
MAX_AGG_ROWS = 500
DEFAULT_AGG_ROWS = 50
MAX_IN_VALUES = 500
MAX_GROUP_BY = 3
MAX_FILTERS = 20
MAX_ORDER_FIELDS = 5
MAX_TEXT_LEN = 200
ALIAS_PATTERN = r'^[a-z_][a-z0-9_]*$'


class QueryParamError(ValueError):
    """入参不合法，接口层转成 400 返回"""


def _field(name, label, ftype='text', expr=None, label_from=None, window_index=None):
    return {
        'name': name,
        'label': label,
        'type': ftype,
        'expr': expr or '"%s"' % name,
        'derived': expr is not None,
        'label_from': label_from,
        'window_index': window_index,
    }


def _rate_num(col):
    # '12.34%' → 12.34；'/'、空串截取不到数字即为 NULL，避免转 numeric 报错
    # 必须用非捕获分组：PG 的 substring(text from pattern) 遇捕获分组时只返回分组内容（如 '46.88%' → '.88'）
    return "ROUND(NULLIF(substring(\"%s\" from '^[0-9]+(?:[.][0-9]+)?'), '')::numeric, 2)" % col


def _default_year_range():
    year = datetime.date.today().year
    return '%d-%d' % (year - 1, year)


def _window_labels(year_range):
    """滚动窗口标签，与 RollingDefectRate._get_window_labels 口径一致"""
    start_year = int(year_range.split('-')[0])
    labels = []
    for i in range(1, 13):
        end_total = i + 11
        if end_total > 12:
            end_year, end_month = start_year + 1, end_total - 12
        else:
            end_year, end_month = start_year, end_total
        labels.append('%d/%02d-%d/%02d' % (start_year, i, end_year, end_month))
    return labels


CATEGORY_OPTIONS = [
    ('material', '物料号'), ('bundling', '捆绑料号'), ('big_type', '备件大类'),
    ('big_type_1', '备件大类Ⅰ级'), ('pro_2', '产品Ⅱ级分类'), ('pro_3', '产品Ⅲ级分类'),
]
CATEGORY_LABELS = dict(CATEGORY_OPTIONS)
MEMORY_CATEGORY_OPTIONS = [('material', '物料号'), ('bundling', '捆绑料号'), ('sales_month', '销售月份')]
MEMORY_CATEGORY_LABELS = dict(MEMORY_CATEGORY_OPTIONS)

_SUPPLY_PAGE_FIELDS = ['wldm', 'wlms', 'wlmc', 'xsnf', 'xl', 'bxsl', 'sjgh', 'sjfc', 'jzbl',
                       'wfxgz', 'sjgz', 'sjbll', 'hardware_rate', 'gysllbll', 'blbd']
_ROLLING_MONTH_FIELDS = ['month_%02d' % i for i in range(1, 13)]

REPORTS = {
    REPORT_SUPPLY: {
        'name': '维修品质不良率报表',
        'menu': '信创不良率报表 / 维修品质不良率报表',
        'table': 'supply_defect_rate',
        'dims': [{
            'name': 'flag', 'label': '维度', 'default': '1',
            'options': [('0', '物料维度'), ('1', '项目维度')],
        }],
        'fields': [
            _field('proj_name_sn', '项目名称_溯源'),
            _field('crm_no_sn', 'CRM立项编号'),
            _field('is_na_customer', '是否NA客户'),
            _field('wldm', '故障件物料号'),
            _field('wlms', '物料描述'),
            _field('wlmc', '故障件名称'),
            _field('xsnf', '销售年份'),
            _field('xl', '销量', 'int'),
            _field('bxsl', '报修数量', 'int'),
            _field('sjgh', '实际更换', 'int'),
            _field('sjfc', '实际返厂', 'int'),
            _field('jzbl', '介质保留', 'int'),
            _field('wfxgz', '未复现故障', 'int'),
            _field('sjgz', '实际故障', 'int'),
            _field('sjbll', '实际不良率'),
            _field('hardware_rate', '硬件更换不良率'),
            _field('gysllbll', '供应商理论不良率'),
            _field('blbd', '不良比对'),
            _field('sjbll_num', '实际不良率数值', 'num', _rate_num('sjbll')),
            _field('hardware_rate_num', '硬件更换不良率数值', 'num', _rate_num('hardware_rate')),
            _field('gysllbll_num', '供应商理论不良率数值', 'num', _rate_num('gysllbll')),
            # 基线未配置(空)时为 NULL，条件 > 0 自然排除，与邮件告警 gys > 0 口径一致
            _field('exceed_rate', '实际不良率-供应商理论不良率', 'num',
                   '%s - %s' % (_rate_num('sjbll'), _rate_num('gysllbll'))),
            _field('hw_exceed_rate', '硬件更换不良率-供应商理论不良率', 'num',
                   '%s - %s' % (_rate_num('hardware_rate'), _rate_num('gysllbll'))),
            _field('hw_gys_ratio', '硬件更换不良率/供应商理论不良率', 'num',
                   'ROUND(%s / NULLIF(%s, 0), 4)' % (_rate_num('hardware_rate'), _rate_num('gysllbll'))),
        ],
        'default_fields_dim': 'flag',
        'default_fields': {
            '0': list(_SUPPLY_PAGE_FIELDS),
            '1': ['proj_name_sn', 'crm_no_sn'] + _SUPPLY_PAGE_FIELDS + ['is_na_customer'],
        },
        'default_order': 'COALESCE(t."proj_name_sn", \'\'), t."wldm", '
                         'CASE WHEN t."xsnf" = \'汇总\' THEN 3 WHEN t."xsnf" IS NULL THEN 2 ELSE 1 END, t."xsnf"',
        'notes': [
            '实际不良率 = 实际故障 / 销量 × 100%；硬件更换不良率 = 实际更换 / 销量 × 100%；销量缺失时显示 "/"',
            '不良比对"高"按未四舍五入的实际不良率 > 供应商理论不良率判定，基线未配置时也显示"高"',
            'exceed_rate > 0 表示实际不良率高于供应商理论不良率（按页面两位小数比较）；基线未配置时为 NULL',
            'hw_gys_ratio ≥ 0.8 且 is_na_customer = "是" 为 NA 客户邮件告警口径',
            '销售年份"汇总"是该项目+物料的合计行，NULL 表示整机无销售年份',
            '物料维度(flag=0)不含项目字段；项目维度(flag=1)以 proj_name_sn 为项目名称',
        ],
    },
    REPORT_WARRANTY: {
        'name': '逐年在保不良率',
        'menu': '在保不良率 / 逐年在保不良率',
        'table': 'warranty_defect_rate',
        'dims': [
            {'name': 'year_mode', 'label': '年份模式', 'default': 'natural',
             'options': [('natural', '自然年'), ('nth_year', '汇总第几年')]},
            {'name': 'category_mode', 'label': '维度', 'default': 'material', 'options': CATEGORY_OPTIONS},
        ],
        'fields': [
            _field('category', '维度', label_from=('category_mode', CATEGORY_LABELS)),
            _field('material_desc', '描述'),
            _field('big_type', '备件大类'),
            _field('big_type_1', '备件大类Ⅰ级'),
            _field('pro_2', '产品Ⅱ级分类'),
            _field('pro_3', '产品Ⅲ级分类'),
            _field('sales_year', '销售年份', 'int'),
            _field('natural_year', '自然年份', 'int'),
            _field('years', '第几年', 'int'),
            _field('sales_num', '销量', 'int'),
            _field('warranty_num', '在保数量', 'int'),
            _field('repair_num', '报修数量', 'int'),
            _field('actual_fault_num', '实际故障数量', 'int'),
            _field('defect_rate', '在保报修率'),
            _field('actual_fault_rate', '在保实际故障率'),
            _field('defect_rate_num', '在保报修率数值', 'num', _rate_num('defect_rate')),
            _field('actual_fault_rate_num', '在保实际故障率数值', 'num', _rate_num('actual_fault_rate')),
        ],
        'default_fields': ['category', 'sales_year', 'natural_year', 'years', 'sales_num', 'warranty_num',
                           'repair_num', 'actual_fault_num', 'defect_rate', 'actual_fault_rate',
                           'material_desc', 'big_type', 'big_type_1', 'pro_2', 'pro_3'],
        'default_order': 't."category", COALESCE(t."sales_year", 0), COALESCE(t."natural_year", 0), t."years"',
        'notes': [
            '在保报修率 = 报修数量 / 在保数量；在保实际故障率 = 实际故障数量 / 在保数量；在保数量为 0 时为 0.00%',
            '自然年模式有销售年份+自然年份；汇总第几年模式只有"第几年"有值',
            '描述/分类字段仅物料号维度有值，其他维度为空',
            '已排除 304- 开头的物料',
        ],
    },
    REPORT_MEMORY: {
        'name': '今年内存不良率',
        'menu': '在保不良率 / 今年内存不良率',
        'table': 'memory_defect_rate',
        'dims': [
            {'name': 'memory_type', 'label': '内存类型', 'default': 'DDR4内存',
             'options': [('DDR4内存', 'DDR4内存'), ('DDR5内存', 'DDR5内存')]},
            {'name': 'category_mode', 'label': '维度', 'default': 'material', 'options': MEMORY_CATEGORY_OPTIONS},
            {'name': 'year', 'label': '年份', 'default': 'today_year', 'pattern': r'^\d{4}$', 'pattern_label': 'YYYY'},
        ],
        'fields': [
            _field('category', '维度', label_from=('category_mode', MEMORY_CATEGORY_LABELS)),
            _field('sales_month', '销售月份'),
            _field('sales_num', '销量', 'int'),
            _field('repair_num', '报修数量', 'int'),
            _field('actual_fault_num', '实际故障数量', 'int'),
            _field('defect_rate', '月报修率'),
            _field('actual_fault_rate', '月实际故障率'),
            _field('defect_rate_num', '月报修率数值', 'num', _rate_num('defect_rate')),
            _field('actual_fault_rate_num', '月实际故障率数值', 'num', _rate_num('actual_fault_rate')),
        ],
        'default_fields': ['category', 'sales_month', 'sales_num', 'repair_num', 'actual_fault_num',
                           'defect_rate', 'actual_fault_rate'],
        'default_order': 't."category", t."sales_month"',
        'notes': [
            '月报修率 = 报修数量 / 销量；月实际故障率 = 实际故障数量 / 销量',
            '数据自 2026 年起，按年份分别统计；可选年份见 meta 中 year 的 options',
            '销售月份维度下 category 与 sales_month 相同',
        ],
    },
    REPORT_ROLLING: {
        'name': '滚动12月不良率',
        'menu': '在保不良率 / 滚动12月不良率',
        'table': 'rolling_defect_rate',
        'dims': [
            {'name': 'year_range', 'label': '年份范围', 'default': 'prev_cur_range',
             'pattern': r'^\d{4}-\d{4}$', 'pattern_label': 'YYYY-YYYY'},
            {'name': 'category_mode', 'label': '维度', 'default': 'material', 'options': CATEGORY_OPTIONS},
        ],
        'fields': [_field('category', '维度', label_from=('category_mode', CATEGORY_LABELS))] + [
            _field(name, '滚动窗口%d' % i, window_index=i - 1) for i, name in enumerate(_ROLLING_MONTH_FIELDS, 1)
        ] + [
            _field(name + '_num', '滚动窗口%d数值' % i, 'num', _rate_num(name))
            for i, name in enumerate(_ROLLING_MONTH_FIELDS, 1)
        ] + [
            _field('avg_num', '12个滚动窗口均值', 'num',
                   'ROUND((%s) / 12, 2)' % ' + '.join('COALESCE(%s, 0)' % _rate_num(name) for name in _ROLLING_MONTH_FIELDS)),
            # month_12 是最近一个完整窗口，与首窗口之差用于筛“趋势上升”
            _field('trend_num', '最近窗口-首窗口', 'num', '%s - %s' % (_rate_num('month_12'), _rate_num('month_01'))),
        ],
        'default_fields': ['category'] + list(_ROLLING_MONTH_FIELDS),
        'default_order': 't."category"',
        'notes': [
            '月故障率 = 报修数量 / 在保数量；窗口值 = 连续 12 个自然月故障率的平均值，缺失月份按 0 计入',
            'month_01 为首年 1 月起，month_12 为首年 12 月至次年 11 月；各窗口的时间范围见返回的 field_labels',
            'avg_num 为 12 个窗口的均值，可用于排名；trend_num = month_12 - month_01，> 0 表示最近窗口较首窗口上升',
        ],
    },
}


def get_report(report):
    cfg = REPORTS.get(report)
    if not cfg:
        raise QueryParamError('不支持的报表 report：%s，可选值：%s' % (report, ' / '.join(REPORTS)))
    return cfg


def _dim_default(dim):
    default = dim['default']
    if default == 'today_year':
        return str(datetime.date.today().year)
    if default == 'prev_cur_range':
        return _default_year_range()
    return default


def default_context(cfg):
    return {dim['name']: _dim_default(dim) for dim in cfg['dims']}


def field_label(cfg, fc, context=None):
    context = context or {}
    if fc.get('label_from'):
        dim, mapping = fc['label_from']
        return mapping.get(context.get(dim), fc['label'])
    if fc.get('window_index') is not None:
        return _window_labels(context.get('year_range') or _default_year_range())[fc['window_index']]
    return fc['label']


def report_columns(cfg, context=None):
    context = context or default_context(cfg)
    return [{
        'name': fc['name'],
        'label': field_label(cfg, fc, context),
        'type': fc['type'],
        'derived': fc['derived'],
    } for fc in cfg['fields']]


def _dim_options(dim, dynamic_options=None):
    if dim.get('options') is not None:
        return [{'value': value, 'label': label} for value, label in dim['options']]
    return list((dynamic_options or {}).get(dim['name'], []))


def describe_report(report, dynamic_options=None):
    """报表元数据：维度选项、字段字典、默认口径"""
    cfg = get_report(report)
    return {
        'report': report,
        'name': cfg['name'],
        'menu': cfg['menu'],
        'dims': [{
            'name': dim['name'],
            'label': dim['label'],
            'default': default_context(cfg)[dim['name']],
            'options': _dim_options(dim, dynamic_options),
        } for dim in cfg['dims']],
        'fields': report_columns(cfg),
        'default_fields': _default_fields(cfg, default_context(cfg)),
        'notes': list(cfg['notes']),
    }


def _as_list(raw, name):
    """filters/order/group_by/fields 允许直接传 JSON 字符串，方便 curl 调试"""
    if raw is None or raw == '':
        return []
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            raise QueryParamError('%s 不是合法的 JSON 数组：%s' % (name, raw[:80]))
    if not isinstance(raw, list):
        raise QueryParamError('%s 必须是数组' % name)
    return raw


def _coerce(fc, value, where):
    ftype = fc['type']
    if ftype == 'int':
        if isinstance(value, bool):
            raise QueryParamError('%s 必须是整数：%r' % (where, value))
        try:
            if isinstance(value, float) and not value.is_integer():
                raise ValueError
            return int(value)
        except (ValueError, TypeError):
            raise QueryParamError('%s 必须是整数：%r' % (where, value))
    if ftype == 'num':
        if isinstance(value, bool):
            raise QueryParamError('%s 必须是数字：%r' % (where, value))
        try:
            return float(value)
        except (ValueError, TypeError):
            raise QueryParamError('%s 必须是数字：%r' % (where, value))
    text = value if isinstance(value, str) else str(value)
    if len(text) > MAX_TEXT_LEN:
        raise QueryParamError('%s 超过 %d 个字符' % (where, MAX_TEXT_LEN))
    return text


def _dim_conditions(cfg, params, values):
    conditions = []
    context = {}
    for dim in cfg['dims']:
        raw = params.get(dim['name'])
        value = str(_dim_default(dim) if raw is None or raw == '' else raw).strip()
        if dim.get('options') is not None:
            labels = dict(dim['options'])
            if value not in labels:
                raise QueryParamError('%s 取值不合法：%s，可选值：%s' % (
                    dim['label'], value, '、'.join('%s(%s)' % (v, l) for v, l in dim['options'])))
        elif not re.match(dim['pattern'], value):
            raise QueryParamError('%s 取值不合法：%s，格式应为 %s' % (dim['label'], value, dim['pattern_label']))
        conditions.append('t."%s" = %%s' % dim['name'])
        values.append(value)
        context[dim['name']] = value
    return conditions, context


def _filter_conditions(cfg, params, values):
    raw_filters = _as_list(params.get('filters'), 'filters')
    if len(raw_filters) > MAX_FILTERS:
        raise QueryParamError('筛选条件最多 %d 个' % MAX_FILTERS)
    fields = {fc['name']: fc for fc in cfg['fields']}
    conditions = []
    for index, item in enumerate(raw_filters, 1):
        where = '第%d个筛选条件' % index
        if isinstance(item, (list, tuple)) and len(item) == 3:
            item = {'field': item[0], 'op': item[1], 'value': item[2]}
        if not isinstance(item, dict):
            raise QueryParamError('%s 必须是对象：{"field": 字段, "op": 操作符, "value": 值}' % where)
        name = item.get('field')
        op = str(item.get('op', 'eq')).strip().lower()
        if name not in fields:
            raise QueryParamError('%s的字段不存在或不可查询：%s' % (where, name))
        if op not in FILTER_OPS:
            raise QueryParamError('%s的操作符不合法：%s，可选值：%s' % (where, op, ' / '.join(FILTER_OPS)))
        fc = fields[name]
        if op == 'like' and fc['type'] != 'text':
            raise QueryParamError('%s：like 只能用于文本字段：%s' % (where, name))
        col = 't."%s"' % name
        if op == 'is_null':
            conditions.append('%s IS NULL' % col)
            continue
        if op == 'not_null':
            conditions.append('%s IS NOT NULL' % col)
            continue
        other = item.get('value_field')
        if other:
            # 字段间比较：右侧为白名单字段列，仅限同类型
            if other not in fields:
                raise QueryParamError('%s的 value_field 不存在：%s' % (where, other))
            if fields[other]['type'] != fc['type']:
                raise QueryParamError('%s的 value_field 与 field 类型不一致：%s / %s' % (where, name, other))
            if op in ('like', 'in', 'not_in'):
                raise QueryParamError('%s：字段间比较（value_field）不支持操作符 %s' % (where, op))
            right = 't."%s"' % other
        else:
            if 'value' not in item:
                raise QueryParamError('%s缺少 value 或 value_field' % where)
            right = '%s'
            if op in ('in', 'not_in'):
                if not isinstance(item['value'], list):
                    raise QueryParamError('%s：in / not_in 的 value 必须是数组' % where)
                if len(item['value']) > MAX_IN_VALUES:
                    raise QueryParamError('%s：in 的取值最多 %d 个' % (where, MAX_IN_VALUES))
                if not item['value']:
                    conditions.append('FALSE')
                    continue
                values.append([_coerce(fc, v, where) for v in item['value']])
            else:
                value = _coerce(fc, item['value'], where)
                if op == 'like':
                    # 值直接交给 ILIKE 等于不区分大小写的全等，必须补通配符才是"包含"匹配
                    value = _like_pattern(value)
                values.append(value)
        if op == 'eq':
            conditions.append('%s = %s' % (col, right))
        elif op == 'neq':
            # 与页面筛选习惯一致：不等同时保留空值行
            conditions.append('(%s <> %s OR %s IS NULL)' % (col, right, col))
        elif op == 'gt':
            conditions.append('%s > %s' % (col, right))
        elif op == 'gte':
            conditions.append('%s >= %s' % (col, right))
        elif op == 'lt':
            conditions.append('%s < %s' % (col, right))
        elif op == 'lte':
            conditions.append('%s <= %s' % (col, right))
        elif op == 'like':
            conditions.append('(%s ILIKE %s)' % (col, right))
        elif op == 'in':
            conditions.append('(%s = ANY(%s))' % (col, right))
        else:
            conditions.append('(%s <> ALL(%s) OR %s IS NULL)' % (col, right, col))
    return conditions


def _like_pattern(value):
    """like 统一按"包含"匹配：未带 % 的值两侧自动补 %，已带 % 的视为调用方自定义模式"""
    if '%' in value:
        return value
    # 值里的 \ 和 _ 转义成字面量，物料号等项目名中的下划线不会被当成单字符通配
    return '%' + value.replace('\\', '\\\\').replace('_', '\\_') + '%'


def _default_fields(cfg, context):
    default = cfg['default_fields']
    if isinstance(default, dict):
        default = default[context[cfg['default_fields_dim']]]
    return list(default)


def _resolve_fields(cfg, params, context):
    raw = params.get('fields')
    if raw is None or raw == '':
        return _default_fields(cfg, context)
    if isinstance(raw, str):
        raw = [name.strip() for name in raw.split(',') if name.strip()]
    if not isinstance(raw, list) or not raw:
        raise QueryParamError('fields 必须是非空数组或逗号分隔的字符串')
    names = {fc['name'] for fc in cfg['fields']}
    result = []
    for name in raw:
        if name not in names:
            raise QueryParamError('fields 中不存在或不可查询的字段：%s' % name)
        if name not in result:
            result.append(name)
    return result


def _parse_order_item(item, index):
    if isinstance(item, str):
        tokens = item.split()
        name = tokens[0]
        direction = tokens[1].lower() if len(tokens) > 1 else ('desc' if name.startswith('-') else 'asc')
        if name.startswith('-'):
            name = name[1:]
    elif isinstance(item, dict):
        name = item.get('field')
        direction = str(item.get('dir', 'asc')).strip().lower()
    else:
        raise QueryParamError('第%d个排序项必须是字符串或 {"field", "dir"} 对象' % index)
    if direction not in ('asc', 'desc'):
        raise QueryParamError('第%d个排序项的 dir 不合法：%s，可选值：asc / desc' % (index, direction))
    return name, direction


def _parse_order(params, allowed):
    """解析 order 为 [(字段, 方向)]，字段必须在可选范围内（白名单）"""
    items = _as_list(params.get('order'), 'order')
    if len(items) > MAX_ORDER_FIELDS:
        raise QueryParamError('排序字段最多 %d 个' % MAX_ORDER_FIELDS)
    result = []
    for index, item in enumerate(items, 1):
        name, direction = _parse_order_item(item, index)
        if name not in allowed:
            raise QueryParamError(
                '第%d个排序项不可用：%s，仅支持：%s' % (index, name, ' / '.join(sorted(allowed))))
        result.append((name, direction))
    return result


def _pagination(params):
    try:
        page = int(params.get('page') or 1)
        page_size = int(params.get('page_size') or DEFAULT_PAGE_SIZE)
    except (ValueError, TypeError):
        raise QueryParamError('page / page_size 必须是整数')
    if page < 1:
        raise QueryParamError('page 必须 >= 1：%s' % page)
    if page_size < 1 or page_size > MAX_PAGE_SIZE:
        raise QueryParamError('page_size 必须在 1 ~ %s 之间：%s' % (MAX_PAGE_SIZE, page_size))
    return page, page_size


def _inner_sql(cfg):
    # 维度列一并带出，供外层按维度过滤
    columns = ['%s AS "%s"' % (fc['expr'], fc['name']) for fc in cfg['fields']]
    columns += ['"%s"' % dim['name'] for dim in cfg['dims']]
    return 'SELECT %s FROM %s' % (', '.join(columns), cfg['table'])


def build_query_sql(report, params=None):
    """构建明细查询：返回 count/data 两条 SQL 及其参数，全部为参数化占位符"""
    cfg = get_report(report)
    params = params if isinstance(params, dict) else {}
    values = []
    conditions, context = _dim_conditions(cfg, params, values)
    conditions += _filter_conditions(cfg, params, values)
    out_fields = _resolve_fields(cfg, params, context)
    page, page_size = _pagination(params)
    inner = _inner_sql(cfg)
    where = (' WHERE ' + ' AND '.join(conditions)) if conditions else ''
    # 排序显式 NULLS LAST：空值行不占前排
    order_items = _parse_order(params, {fc['name'] for fc in cfg['fields']})
    order = ', '.join('t."%s" %s NULLS LAST' % (name, direction.upper()) for name, direction in order_items) \
        if order_items else cfg['default_order']
    return {
        'report': report,
        'context': context,
        'fields': out_fields,
        'field_labels': {fc['name']: field_label(cfg, fc, context) for fc in cfg['fields'] if fc['name'] in out_fields},
        'count_sql': 'SELECT COUNT(*) FROM (%s) t%s' % (inner, where),
        'count_values': list(values),
        'data_sql': 'SELECT %s FROM (%s) t%s ORDER BY %s LIMIT %%s OFFSET %%s' % (
            ', '.join('t."%s"' % name for name in out_fields), inner, where, order),
        'data_values': values + [page_size, (page - 1) * page_size],
        'page': page,
        'page_size': page_size,
    }


def _group_by_fields(cfg, params):
    raw = params.get('group_by')
    if isinstance(raw, str):
        raw = [name.strip() for name in raw.split(',') if name.strip()]
    if not isinstance(raw, list) or not raw:
        raise QueryParamError('group_by 不能为空，格式：["字段", ...]')
    if len(raw) > MAX_GROUP_BY:
        raise QueryParamError('group_by 最多 %d 个字段' % MAX_GROUP_BY)
    fields = {fc['name']: fc for fc in cfg['fields']}
    for name in raw:
        if name not in fields or fields[name]['derived']:
            raise QueryParamError('group_by 中不存在或不可用的字段：%s' % name)
    return raw


def _metric_spec(cfg, item, index, group_by, used):
    fields = {fc['name']: fc for fc in cfg['fields']}
    where = '第%d个指标' % index
    if isinstance(item, str):
        # 字符串简写：count / sum_sjgz / sjgz（数值字段默认求和）
        short = re.match(r'^(sum|avg|max|min)_([a-z0-9_]+)$', item)
        if item in AGG_FUNCS:
            item = {'func': item}
        elif short and short.group(2) in fields:
            item = {'func': short.group(1), 'field': short.group(2)}
        elif item in fields and fields[item]['type'] in ('int', 'num'):
            item = {'func': 'sum', 'field': item}
        else:
            raise QueryParamError('%s不合法：%s' % (where, item))
    if not isinstance(item, dict):
        raise QueryParamError('%s必须是对象或字符串简写' % where)
    func = str(item.get('func', '')).strip().lower()
    if func not in AGG_FUNCS:
        raise QueryParamError('%s的 func 不合法：%s，可选值：%s' % (where, func, ' / '.join(AGG_FUNCS)))

    def numeric(name, key):
        if name not in fields or fields[name]['type'] not in ('int', 'num'):
            raise QueryParamError('%s的 %s 必须是数值字段：%s' % (where, key, name))
        return name

    if func == 'count':
        target = item.get('field')
        if target:
            if target not in fields:
                raise QueryParamError('%s的 field 不存在：%s' % (where, target))
            name, expr, label = 'count_%s' % target, 'COUNT(t."%s")' % target, '%s计数' % field_label(cfg, fields[target])
        else:
            name, expr, label = 'count', 'COUNT(*)', '记录数'
    elif func == 'ratio':
        numerator = numeric(item.get('numerator'), 'numerator')
        denominator = numeric(item.get('denominator'), 'denominator')
        name = 'rate_%s_per_%s' % (numerator, denominator)
        expr = 'ROUND(SUM(t."%s") * 100.0 / NULLIF(SUM(t."%s"), 0), 2)' % (numerator, denominator)
        label = '%s/%s(%%)' % (field_label(cfg, fields[numerator]), field_label(cfg, fields[denominator]))
    else:
        target = numeric(item.get('field'), 'field')
        name = '%s_%s' % (func, target)
        expr = '%s(t."%s")' % (func.upper(), target)
        label = '%s%s' % (AGG_FUNC_LABELS[func], field_label(cfg, fields[target]))
    if item.get('as'):
        name = str(item['as'])
    if not re.match(ALIAS_PATTERN, name):
        raise QueryParamError('%s的别名不合法：%s' % (where, name))
    if name in group_by or name in used:
        raise QueryParamError('%s的别名重复：%s' % (where, name))
    used.add(name)
    return name, expr, label


def build_aggregate_sql(report, params=None):
    """构建聚合查询：按 1~3 个字段分组，对数值字段求和/平均/极值或计算比率，用于 Top N 等分析"""
    cfg = get_report(report)
    params = params if isinstance(params, dict) else {}
    values = []
    conditions, context = _dim_conditions(cfg, params, values)
    conditions += _filter_conditions(cfg, params, values)
    group_by = _group_by_fields(cfg, params)
    fields = {fc['name']: fc for fc in cfg['fields']}
    columns = [{'name': name, 'label': field_label(cfg, fields[name], context)} for name in group_by]
    selects = ['t."%s"' % name for name in group_by]
    used = set()
    metrics = _as_list(params.get('metrics'), 'metrics') or [{'func': 'count'}]
    for index, item in enumerate(metrics, 1):
        name, expr, label = _metric_spec(cfg, item, index, group_by, used)
        selects.append('%s AS "%s"' % (expr, name))
        columns.append({'name': name, 'label': label})
    # 未指定排序时按第一个指标降序，符合 Top N 的使用习惯；聚合结果的排序键是输出列，不带表别名
    first_metric = columns[len(group_by)]['name']
    order_items = _parse_order(params, {column['name'] for column in columns}) or [(first_metric, 'desc')]
    order = ', '.join('"%s" %s NULLS LAST' % (name, direction.upper()) for name, direction in order_items)
    try:
        limit = int(params.get('limit') or DEFAULT_AGG_ROWS)
    except (ValueError, TypeError):
        raise QueryParamError('limit 必须是整数')
    if limit < 1 or limit > MAX_AGG_ROWS:
        raise QueryParamError('limit 必须在 1 ~ %s 之间：%s' % (MAX_AGG_ROWS, limit))
    where = (' WHERE ' + ' AND '.join(conditions)) if conditions else ''
    sql = 'SELECT %s FROM (%s) t%s GROUP BY %s ORDER BY %s LIMIT %%s' % (
        ', '.join(selects), _inner_sql(cfg), where,
        ', '.join(str(index) for index in range(1, len(group_by) + 1)), order)
    return {
        'report': report,
        'context': context,
        'columns': columns,
        'sql': sql,
        'values': values + [limit],
        'limit': limit,
    }
