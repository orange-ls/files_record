# -*- coding: utf-8 -*-
import decimal

from odoo import api, models

from ..report_query_engine import (
    AGG_FUNCS, FILTER_OPS, MAX_AGG_ROWS, MAX_PAGE_SIZE, REPORTS, REPORT_MEMORY, REPORT_ROLLING,
    build_aggregate_sql, build_query_sql, describe_report,
)


class DefectRateOpenQuery(models.AbstractModel):
    _name = 'xc.defect.rate.open.query'
    _description = '不良率开放接口查询'

    @api.model
    def get_meta(self):
        """报表元数据：维度选项、字段字典、行数、数据刷新时间"""
        reports = []
        for report in REPORTS:
            info = describe_report(report, self._dynamic_options(report))
            info.update(self._get_stat(REPORTS[report]['table']))
            reports.append(info)
        return {
            'reports': reports,
            'filter_ops': list(FILTER_OPS),
            'agg_funcs': list(AGG_FUNCS),
            'limits': {'max_page_size': MAX_PAGE_SIZE, 'max_agg_rows': MAX_AGG_ROWS},
        }

    @api.model
    def query(self, report, params=None):
        """明细查询：与页面数据一致，额外提供派生数值字段用于筛选/排序"""
        spec = build_query_sql(report, params)
        # 表名、字段均来自引擎白名单，入参全部走占位符；仅读本模块报表表，无需 sudo
        self._cr.execute(spec['count_sql'], spec['count_values'])
        total = self._cr.fetchone()[0]
        records = []
        if (spec['page'] - 1) * spec['page_size'] < total:
            self._cr.execute(spec['data_sql'], spec['data_values'])
            records = [self._convert_row(row) for row in self._cr.dictfetchall()]
        stat = self._get_stat(REPORTS[report]['table'])
        return {
            'report': report,
            'name': REPORTS[report]['name'],
            'context': spec['context'],
            'notes': list(REPORTS[report]['notes']),
            'total': total,
            'page': spec['page'],
            'page_size': spec['page_size'],
            'pages': -(-total // spec['page_size']),
            'fields': spec['fields'],
            'field_labels': spec['field_labels'],
            'records': records,
            'refreshed_at': stat['refreshed_at'],
        }

    @api.model
    def aggregate(self, report, params=None):
        """聚合查询：分组 + 求和/平均/极值/比率，用于 Top N 等分析"""
        spec = build_aggregate_sql(report, params)
        self._cr.execute(spec['sql'], spec['values'])
        # 必须先取聚合结果再查刷新时间：同一游标上再执行 SQL 会覆盖未取走的聚合结果
        records = [self._convert_row(row) for row in self._cr.dictfetchall()]
        stat = self._get_stat(REPORTS[report]['table'])
        return {
            'report': report,
            'name': REPORTS[report]['name'],
            'context': spec['context'],
            'columns': spec['columns'],
            'records': records,
            'limit': spec['limit'],
            'refreshed_at': stat['refreshed_at'],
        }

    def _dynamic_options(self, report):
        """年份/年份范围随数据变化，从库里取已有选项"""
        if report == REPORT_MEMORY:
            self._cr.execute('SELECT DISTINCT year FROM memory_defect_rate WHERE year IS NOT NULL ORDER BY year')
        elif report == REPORT_ROLLING:
            self._cr.execute('SELECT DISTINCT year_range FROM rolling_defect_rate '
                             'WHERE year_range IS NOT NULL ORDER BY year_range')
        else:
            return {}
        key = 'year' if report == REPORT_MEMORY else 'year_range'
        return {key: [{'value': row[0], 'label': row[0]} for row in self._cr.fetchall()]}

    def _get_stat(self, table):
        # 表名为引擎白名单常量；服务器时间为 UTC，转北京时间便于使用方阅读
        self._cr.execute(
            "SELECT COUNT(*), to_char(MAX(create_date) + interval '8 hour', 'YYYY-MM-DD HH24:MI:SS') FROM %s" % table)
        count, refreshed_at = self._cr.fetchone()
        return {'row_count': count, 'refreshed_at': refreshed_at}

    @staticmethod
    def _convert_row(row):
        # numeric 列返回 Decimal，JSON 无法直接序列化
        return {key: float(value) if isinstance(value, decimal.Decimal) else value
                for key, value in row.items()}
