# -*- coding: utf-8 -*-
"""不良率开放接口 SQL 冒烟：连 odoo.conf 指向的库（只读）执行各报表的查询/聚合 SQL

用法：python xc_addons/xc_defect_rate/scripts/smoke_open_query_db.py
"""
import configparser
import importlib.util
import sys
from pathlib import Path

import psycopg2
import psycopg2.extras

ROOT = Path(__file__).resolve().parents[3]
ENGINE_PATH = Path(__file__).resolve().parents[1] / 'report_query_engine.py'

QUERIES = [
    ('supply', '项目维度默认', {}),
    ('supply', '物料维度默认', {'flag': '0'}),
    ('supply', '不良率异常项目', {'filters': [{'field': 'exceed_rate', 'op': 'gt', 'value': 0}],
                              'order': ['-exceed_rate'], 'page_size': 3,
                              'fields': 'proj_name_sn,crm_no_sn,wldm,xsnf,sjbll,gysllbll,exceed_rate,blbd'}),
    ('supply', 'NA客户预警', {'filters': [{'field': 'is_na_customer', 'op': 'eq', 'value': '是'},
                                        {'field': 'hw_gys_ratio', 'op': 'gte', 'value': 0.8},
                                        {'field': 'xsnf', 'op': 'neq', 'value': '汇总'}],
                       'fields': 'proj_name_sn,wldm,xsnf,hardware_rate,gysllbll,hw_gys_ratio'}),
    ('supply', '项目名称关键词(包含匹配)', {'filters': [{'field': 'proj_name_sn', 'op': 'like', 'value': '集中采购补充采购第二期'}],
                                  'order': ['proj_name_sn'], 'page_size': 3, 'fields': 'proj_name_sn,crm_no_sn,wldm,xsnf,xl,sjbll'}),
    ('warranty', '自然年-物料号', {}),
    ('warranty', '汇总第几年-备件大类Ⅰ级', {'year_mode': 'nth_year', 'category_mode': 'big_type_1', 'page_size': 3}),
    ('memory', 'DDR4-物料号-默认年份', {}),
    ('memory', 'DDR5-销售月份', {'memory_type': 'DDR5内存', 'category_mode': 'sales_month', 'page_size': 3}),
    ('rolling', '默认年份范围-物料号', {}),
    ('rolling', '产品Ⅱ级分类', {'category_mode': 'pro_2', 'page_size': 3}),
    ('rolling', '趋势上升物料Top', {'order': ['-trend_num'], 'page_size': 3,
                                'fields': 'category,month_01,month_12,trend_num,avg_num'}),
]

AGGREGATES = [
    ('supply', '项目实际不良率Top5', {'group_by': ['proj_name_sn'], 'filters': [{'field': 'xsnf', 'op': 'eq', 'value': '汇总'}],
                                 'metrics': [{'func': 'ratio', 'numerator': 'sjgz', 'denominator': 'xl'}], 'limit': 5}),
    ('warranty', '备件大类在保实际故障率Top5', {'category_mode': 'big_type', 'group_by': ['category'],
                                 'metrics': [{'func': 'ratio', 'numerator': 'repair_num', 'denominator': 'warranty_num'},
                                             {'func': 'sum', 'field': 'warranty_num'}], 'limit': 5}),
    ('rolling', '滚动窗口均值Top5', {'group_by': ['category'], 'metrics': [{'func': 'avg', 'field': 'avg_num', 'as': 'avg_rate'}], 'limit': 5}),
]


def load_engine():
    spec = importlib.util.spec_from_file_location('report_query_engine', ENGINE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def brief(row):
    return {key: (str(value)[:24] if value is not None else None) for key, value in row.items()}


def main():
    conf = configparser.ConfigParser()
    conf.read(str(ROOT / 'odoo.conf'), encoding='utf-8')
    opts = conf['options']
    conn = psycopg2.connect(
        host=opts['db_host'], port=opts.getint('db_port', 5432), dbname=opts['db_name'],
        user=opts['db_user'], password=opts['db_password'], options='-c default_transaction_read_only=on')
    conn.set_session(readonly=True, autocommit=True)
    engine = load_engine()
    failed = 0
    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        for report, title, params in QUERIES:
            try:
                spec = engine.build_query_sql(report, params)
                cur.execute(spec['count_sql'], spec['count_values'])
                total = cur.fetchone()['count']
                cur.execute(spec['data_sql'], spec['data_values'])
                rows = cur.fetchall()
                print('[OK]   %s / %s：total=%s，首行=%s' % (report, title, total, brief(rows[0]) if rows else None))
            except Exception as e:
                failed += 1
                print('[FAIL] %s / %s：%s' % (report, title, e))
        for report, title, params in AGGREGATES:
            try:
                spec = engine.build_aggregate_sql(report, params)
                cur.execute(spec['sql'], spec['values'])
                rows = cur.fetchall()
                print('[OK]   %s / %s：列=%s，首行=%s' % (report, title, [c['name'] for c in spec['columns']],
                                                   brief(rows[0]) if rows else None))
            except Exception as e:
                failed += 1
                print('[FAIL] %s / %s：%s' % (report, title, e))

        # 口径自检1：按展示值判断的异常集合必须是页面"不良比对=高"的子集
        inner = engine._inner_sql(engine.REPORTS['supply'])
        cur.execute('SELECT COUNT(*) AS c FROM (' + inner + ') t WHERE t."flag" = %s AND t."exceed_rate" > 0 AND t."blbd" <> %s',
                    ['1', '高'])
        mismatch = cur.fetchone()['c']
        print('[%s] 口径自检1：exceed_rate>0 但 blbd≠高 的行数=%s' % ('OK' if not mismatch else 'FAIL', mismatch))
        failed += 1 if mismatch else 0
        # 口径自检2：带数字的率值必须都能转成数值，否则筛选/排序会漏数据
        for col in ('sjbll', 'hardware_rate', 'gysllbll'):
            cur.execute('SELECT COUNT(*) AS c FROM (' + inner + ') t WHERE (t."%s" ~ \'[0-9]\') IS TRUE AND t."%s_num" IS NULL' % (col, col))
            unparsed = cur.fetchone()['c']
            print('[%s] 口径自检2：%s 含数字但数值列为空的行数=%s' % ('OK' if not unparsed else 'FAIL', col, unparsed))
            failed += 1 if unparsed else 0
        # 口径自检3：like 不带 % 也必须是"包含"匹配，与显式写 %关键词% 的结果一致
        keyword = '第二期'
        counts = {}
        for label, value in (('自动补通配符', keyword), ('显式写通配符', '%' + keyword + '%')):
            spec = engine.build_query_sql('supply', {'filters': [{'field': 'proj_name_sn', 'op': 'like', 'value': value}]})
            cur.execute(spec['count_sql'], spec['count_values'])
            counts[label] = cur.fetchone()['count']
        same = counts['自动补通配符'] == counts['显式写通配符'] and counts['自动补通配符'] > 0
        print('[%s] 口径自检3：项目名包含"%s"的行数=%s' % ('OK' if same else 'FAIL', keyword, counts))
        failed += 0 if same else 1
    conn.close()
    print('冒烟%s' % ('通过' if not failed else '失败 %d 项' % failed))
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
