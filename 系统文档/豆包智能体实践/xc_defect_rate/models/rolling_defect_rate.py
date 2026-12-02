import datetime
import logging
import re
from collections import defaultdict
from io import BytesIO

from psycopg2.extras import execute_values

from openpyxl import Workbook
from openpyxl.styles import Alignment, Side, Border, PatternFill, Font, NamedStyle

from odoo import models, fields, api, http
from odoo.http import content_disposition
from odoo.tools.ajax_result import AjaxResult

_logger = logging.getLogger(__name__)

# 维度模式与中间表字段名的映射（用于SQL聚合，白名单防注入）
ROLLING_CATEGORY_FIELD_MAP = {
    'material': 'material_mode',
    'bundling': 'bundling_number',
    'big_type': 'big_type',
    'big_type_1': 'big_type_1',
    'pro_2': 'pro_2',
    'pro_3': 'pro_3',
}

# 12个滚动窗口列字段名
MONTH_FIELDS = ['month_%02d' % i for i in range(1, 13)]


class RollingDefectRate(models.Model):
    _name = 'rolling.defect.rate'
    _description = '滚动12月不良率'

    year_range = fields.Char('年份范围')
    category_mode = fields.Selection([
        ('material', '物料号'),
        ('bundling', '捆绑料号'),
        ('big_type', '备件大类'),
        ('big_type_1', '备件大类Ⅰ级'),
        ('pro_2', '产品Ⅱ级分类'),
        ('pro_3', '产品Ⅲ级分类')
    ], string='维度模式', default='material')
    category = fields.Char('维度')
    month_01 = fields.Char('滚动窗口1')
    month_02 = fields.Char('滚动窗口2')
    month_03 = fields.Char('滚动窗口3')
    month_04 = fields.Char('滚动窗口4')
    month_05 = fields.Char('滚动窗口5')
    month_06 = fields.Char('滚动窗口6')
    month_07 = fields.Char('滚动窗口7')
    month_08 = fields.Char('滚动窗口8')
    month_09 = fields.Char('滚动窗口9')
    month_10 = fields.Char('滚动窗口10')
    month_11 = fields.Char('滚动窗口11')
    month_12 = fields.Char('滚动窗口12')

    @api.model
    def _default_year_range(self):
        """默认年份范围：前一年-当前年"""
        year = datetime.date.today().year
        return '%d-%d' % (year - 1, year)

    @api.model
    def _get_year_ranges(self):
        """全部年份范围选项：[前两年-前一年, 前一年-当前年]"""
        year = datetime.date.today().year
        return ['%d-%d' % (year - 2, year - 1), '%d-%d' % (year - 1, year)]

    @api.model
    def _parse_year_range(self, year_range):
        """解析年份范围字符串，非法时回退默认值，返回起始年份int"""
        if not year_range or not re.match(r'^\d{4}-\d{4}$', year_range):
            year_range = self._default_year_range()
        return int(year_range.split('-')[0])

    @api.model
    def _get_window_labels(self, year_range):
        """生成12个滚动窗口标签，如 ['2024/01-2024/12', ..., '2024/12-2025/11']"""
        start_year = self._parse_year_range(year_range)
        labels = []
        for i in range(1, 13):
            end_total = i + 11
            if end_total > 12:
                end_year, end_month = start_year + 1, end_total - 12
            else:
                end_year, end_month = start_year, end_total
            labels.append('%d/%02d-%d/%02d' % (start_year, i, end_year, end_month))
        return labels

    @api.model
    def fields_get(self, allfields=None, attributes=None):
        res = super(RollingDefectRate, self).fields_get(allfields, attributes)
        remove_fields = ['create_uid', 'create_date', 'write_uid', 'write_date',
                         'year_range', 'category_mode']
        for field in res.keys():
            res[field]['sortable'] = False
            if field in remove_fields:
                res[field]['searchable'] = False
        return res

    @api.model
    def search_read(self, domain=None, fields=None, offset=0, limit=None, order=None):
        year_range = self._context.get('year_range') or self._default_year_range()
        category_mode = self._context.get('category_mode', 'material')
        if domain is None:
            domain = []
        domain = list(domain)
        domain.append(('year_range', '=', year_range))
        domain.append(('category_mode', '=', category_mode))
        return super(RollingDefectRate, self).search_read(domain, fields, offset, limit, order)

    @api.model
    def search_count(self, args):
        year_range = self._context.get('year_range') or self._default_year_range()
        category_mode = self._context.get('category_mode', 'material')
        domain = list(args) if args else []
        domain.append(('year_range', '=', year_range))
        domain.append(('category_mode', '=', category_mode))
        return super(RollingDefectRate, self).search_count(domain)

    @api.model
    def refresh_data(self):
        """刷新滚动12月不良率数据：更新中间表并预计算全部12种组合结果

        12种组合 = 2个年份范围 × 6种维度，刷新后一次性入库，
        下拉框切换时直接查询已有结果，无需重复计算。
        """
        try:
            self._refresh_rolling_data()
            self._compute_all_combinations()
            _logger.info('[rolling_defect_rate] 刷新成功，已预计算全部12种组合')
            return True
        except Exception as e:
            _logger.error('[rolling_defect_rate] 刷新失败: %s', str(e), exc_info=True)
            raise

    @api.model
    def _refresh_rolling_data(self):
        """刷新中间表：基础数据（报修数量）左连接在保数量，按物料号+自然年月存储

        数据来源：
        - compute_product_report（维修收发货表）：报修数量（主表）
        - base_material：捆绑料号、备件大类等维度字段
        - bom_total_table（BOM总表）：在保数量

        时间跨度：从前两年1月到当前月（覆盖两个年份范围选项的全部滚动窗口）
        """
        current_year = datetime.date.today().year
        # 覆盖两个年份范围选项所需的三个自然年
        years = tuple(str(y) for y in range(current_year - 2, current_year + 1))
        start_month = '%d/01' % (current_year - 2)

        # 1. 基础数据SQL：物料号×自然年月序列，左连接报修数量
        sql_base = '''
            WITH comp_repair_num AS (
                SELECT
                    gzjwlh,
                    TO_CHAR(cpr.create_time, 'YYYY/MM') AS repair_month,
                    count(*) AS repair_num
                FROM compute_product_report cpr
                LEFT JOIN base_material bm ON cpr.gzjwlh = bm.material_code
                WHERE TO_CHAR(cpr.create_time, 'YYYY') IN %s
                GROUP BY gzjwlh, repair_month
            ),
            comp_base AS (
                SELECT
                    rd.gzjwlh AS material_mode,
                    rd.bundling_number,
                    rd.big_category,
                    rd.big_category1,
                    rd.pro2,
                    rd.pro3,
                    TO_CHAR(gs.natural_month, 'YYYY/MM') AS natural_month
                FROM (
                    SELECT
                        cpr.gzjwlh,
                        max(bm.bundling_number) bundling_number,
                        max(bm.spare_parts_category) AS big_category,
                        max(bm.spare_parts_category_1) AS big_category1,
                        max(bm.name) AS pro2,
                        max(bm.product_category3) AS pro3
                    FROM compute_product_report cpr
                    LEFT JOIN base_material bm ON bm.material_code = cpr.gzjwlh
                    WHERE cpr.gzjwlh IS NOT NULL
                        AND TO_CHAR(cpr.create_time, 'YYYY') IN %s
                    GROUP BY cpr.gzjwlh
                ) rd
                CROSS JOIN LATERAL generate_series(
                    to_date(%s, 'YYYY/MM')::timestamp,
                    date_trunc('month', CURRENT_DATE),
                    interval '1 month'
                ) AS gs(natural_month)
            )
            SELECT
                material_mode,
                bundling_number,
                big_category AS big_type,
                big_category1 AS big_type_1,
                pro2 AS pro_2,
                pro3 AS pro_3,
                natural_month,
                COALESCE(repair_num, 0) AS repair_num
            FROM comp_base cb
            LEFT JOIN comp_repair_num crn
                ON cb.material_mode = crn.gzjwlh
                AND cb.natural_month = crn.repair_month
            ORDER BY material_mode
        '''
        self._cr.execute(sql_base, (years, years, start_month))
        base_data = self._cr.dictfetchall()

        # 2. 在保数量SQL：物料号×自然年月序列，按 stare_month<=natural_month<=end_month 汇总在保数量
        sql_warranty = '''
            WITH bom_num AS (
                SELECT
                    material_mode,
                    TO_CHAR(server_stare_time, 'YYYY/MM') stare_month,
                    TO_CHAR(server_end_time, 'YYYY/MM') end_month,
                    sum_count
                FROM bom_total_table
            ),
            bom_base AS (
                SELECT
                    material_mode,
                    TO_CHAR(gs.natural_month, 'YYYY/MM') AS natural_month
                FROM (
                    SELECT DISTINCT material_mode
                    FROM bom_total_table
                ) rd
                CROSS JOIN LATERAL generate_series(
                    to_date(%s, 'YYYY/MM')::timestamp,
                    date_trunc('month', CURRENT_DATE),
                    interval '1 month'
                ) AS gs(natural_month)
            )
            SELECT
                a.material_mode,
                a.natural_month,
                COALESCE(SUM(b.sum_count), 0) AS total_sum_count
            FROM bom_base a
            LEFT JOIN bom_num b
                ON a.material_mode = b.material_mode
                AND b.stare_month <= a.natural_month
                AND a.natural_month <= b.end_month
            GROUP BY a.material_mode, a.natural_month
        '''
        self._cr.execute(sql_warranty, (start_month,))
        warranty_data = self._cr.dictfetchall()

        # 3. 以基础数据为左表左连接在保数量：{(物料号, 自然年月): 在保数量}
        warranty_map = {
            (row['material_mode'], row['natural_month']): row['total_sum_count']
            for row in warranty_data
        }
        now = fields.Datetime.now()
        values_list = []
        for rd in base_data:
            warranty_num = warranty_map.get((rd['material_mode'], rd['natural_month']), 0)
            values_list.append((
                rd['material_mode'], rd['bundling_number'],
                rd['big_type'], rd['big_type_1'], rd['pro_2'], rd['pro_3'],
                rd['natural_month'], warranty_num, rd['repair_num'], now,
            ))

        # 4. 清空并分批插入中间表（每批500条）
        self._cr.execute('DELETE FROM rolling_defect_rate_data')
        if values_list:
            columns = ['material_mode', 'bundling_number', 'big_type', 'big_type_1',
                       'pro_2', 'pro_3', 'natural_month', 'warranty_num', 'repair_num',
                       'create_date']
            insert_sql = "INSERT INTO rolling_defect_rate_data (%s) VALUES %%s" % ','.join(columns)
            execute_values(self._cr, insert_sql, values_list, page_size=500)
        self.env.cr.commit()
        _logger.info('[rolling_defect_rate] 中间表刷新完成，共 %d 条', len(values_list))

    @api.model
    def _compute_all_combinations(self):
        """预计算全部12种组合（2个年份范围 × 6种维度）并入库

        计算规则：
        - 月故障率 = 报修数量/在保数量×100（在保为0时记0）
        - 窗口值 = 窗口内12个月故障率之和/12（缺失/未来月份按0计入），保留两位小数
        """
        # 清空结果表
        self._cr.execute('DELETE FROM rolling_defect_rate')
        self._cr.commit()

        year_ranges = self._get_year_ranges()
        now = datetime.datetime.now()
        columns = ['year_range', 'category_mode', 'create_date', 'category'] + MONTH_FIELDS
        all_values = []

        for category_mode, category_field in ROLLING_CATEGORY_FIELD_MAP.items():
            sql = self._build_aggregation_sql(category_field)
            self._cr.execute(sql)
            records = self._cr.dictfetchall()

            # 构建月故障率字典 {维度值: {自然年月: 故障率}}
            rate_map = defaultdict(dict)
            for rec in records:
                warranty_num = rec['warranty_num'] or 0
                repair_num = rec['repair_num'] or 0
                rate = repair_num * 100.0 / warranty_num if warranty_num else 0.0
                rate_map[rec['category']][rec['natural_month']] = rate

            # 对两个年份范围分别计算12个滚动窗口的平均故障率
            for year_range in year_ranges:
                start_year = self._parse_year_range(year_range)
                for category, month_rates in rate_map.items():
                    row = [year_range, category_mode, now, category]
                    for i in range(1, 13):
                        # 窗口 = 首年第i月起连续12个自然月，缺失月份按0计入
                        total = 0.0
                        for offset in range(12):
                            month_total = i + offset
                            year = start_year + (month_total - 1) // 12
                            month = (month_total - 1) % 12 + 1
                            total += month_rates.get('%d/%02d' % (year, month), 0.0)
                        row.append('%.2f%%' % round(total / 12, 2))
                    all_values.append(tuple(row))
            _logger.info('[rolling_defect_rate] 维度 %s 计算完成，共 %d 个维度值',
                         category_mode, len(rate_map))

        if all_values:
            insert_sql = "INSERT INTO rolling_defect_rate (%s) VALUES %%s" % ','.join(columns)
            execute_values(self._cr, insert_sql, all_values, page_size=500)
        self.env.cr.commit()
        _logger.info('[rolling_defect_rate] 全部组合入库完成，共 %d 条', len(all_values))

    @api.model
    def _build_aggregation_sql(self, category_field):
        """构建聚合SQL：按维度+自然年月汇总在保数量和报修数量

        :param category_field: 中间表中的维度字段名（白名单校验防SQL注入）
        :return: SQL字符串
        """
        if category_field not in ROLLING_CATEGORY_FIELD_MAP.values() \
                or not re.match(r'^[a-z_0-9]+$', category_field):
            raise ValueError('无效的类别字段: %s' % category_field)

        if category_field == 'material_mode':
            # 历史料号-后的00段统一替换为10，在保量独立从BOM归一汇总，避免跨料号匹配时漏计。
            return '''
                WITH repair_data AS (
                    SELECT
                        CASE WHEN material_mode ~ '^[^-]{2,3}-00[^-]{4}$'
                             THEN OVERLAY(material_mode PLACING '10' FROM POSITION('-' IN material_mode) + 1 FOR 2)
                             ELSE material_mode END AS category,
                        natural_month,
                        SUM(repair_num) AS repair_num
                    FROM rolling_defect_rate_data
                    WHERE material_mode IS NOT NULL
                    GROUP BY 1, 2
                ),
                bom_data AS (
                    SELECT
                        CASE WHEN material_mode ~ '^[^-]{2,3}-00[^-]{4}$'
                             THEN OVERLAY(material_mode PLACING '10' FROM POSITION('-' IN material_mode) + 1 FOR 2)
                             ELSE material_mode END AS category,
                        TO_CHAR(server_stare_time, 'YYYY/MM') AS stare_month,
                        TO_CHAR(server_end_time, 'YYYY/MM') AS end_month,
                        SUM(sum_count) AS sum_count
                    FROM bom_total_table
                    WHERE material_mode IS NOT NULL
                    GROUP BY 1, 2, 3
                ),
                warranty_data AS (
                    SELECT
                        r.category,
                        r.natural_month,
                        COALESCE(SUM(b.sum_count), 0) AS warranty_num
                    FROM repair_data r
                    LEFT JOIN bom_data b
                        ON r.category = b.category
                        AND b.stare_month <= r.natural_month
                        AND r.natural_month <= b.end_month
                    GROUP BY r.category, r.natural_month
                )
                SELECT
                    r.category,
                    r.natural_month,
                    w.warranty_num,
                    r.repair_num
                FROM repair_data r
                LEFT JOIN warranty_data w
                    ON r.category = w.category AND r.natural_month = w.natural_month
                ORDER BY r.category, r.natural_month
            '''

        return '''
            SELECT
                {cf} AS category,
                natural_month,
                SUM(warranty_num) AS warranty_num,
                SUM(repair_num) AS repair_num
            FROM rolling_defect_rate_data
            WHERE {cf} IS NOT NULL
            GROUP BY {cf}, natural_month
            ORDER BY {cf}, natural_month
        '''.format(cf=category_field)

    @api.model
    def excel_export(self, domain, year_range, category_mode):
        """导出Excel"""
        try:
            year_range = year_range if year_range and re.match(r'^\d{4}-\d{4}$', year_range) \
                else self._default_year_range()
            category_mode = category_mode or 'material'

            # 维度模式对应的列头
            category_labels = {
                'material': '物料号',
                'bundling': '捆绑料号',
                'big_type': '备件大类',
                'big_type_1': '备件大类Ⅰ级',
                'pro_2': '产品Ⅱ级分类',
                'pro_3': '产品Ⅲ级分类',
            }

            headers = [category_labels.get(category_mode, '维度')] + self._get_window_labels(year_range)
            field_keys = ['category'] + MONTH_FIELDS

            # 获取数据
            records = self.with_context(year_range=year_range, category_mode=category_mode).search_read(domain)

            workbook = Workbook()
            sheet = workbook.active
            sheet.title = '滚动12月不良率'
            col_widths = [20 if h == category_labels.get(category_mode, '维度') else 16 for h in headers]
            for i, w in enumerate(col_widths):
                sheet.column_dimensions[chr(65 + i)].width = w

            font = Font(name=u"Microsoft YaHei Light", bold=True, color="FFFFFF", size=12)
            font1 = Font(name=u"宋体", size=11, color='000000')
            alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
            thin = Side(border_style="thin")
            border = Border(top=thin, left=thin, right=thin, bottom=thin)
            fill = PatternFill(fill_type='solid', fgColor="808080")
            fill1 = PatternFill(fill_type='solid', fgColor="FFFFFF")
            head_style = NamedStyle(name="head_style", font=font, border=border, alignment=alignment, fill=fill)
            data_style = NamedStyle(name="data_style", font=font1, border=border, alignment=alignment, fill=fill1)

            for i in range(len(headers)):
                sheet.cell(1, i + 1, value=headers[i]).style = head_style

            start_row = 2
            for record in records:
                start_cell = 1
                for key in field_keys:
                    value = record.get(key)
                    if isinstance(value, str):
                        sheet.cell(start_row, start_cell,
                                   value=re.sub('^=', ' =', value) if value else '').style = data_style
                    elif isinstance(value, (int, float)):
                        sheet.cell(start_row, start_cell, value=value if value else 0).style = data_style
                    else:
                        sheet.cell(start_row, start_cell, value=value if value else '').style = data_style
                    start_cell += 1
                start_row += 1

            fp = BytesIO()
            workbook.save(fp)
            fp.seek(0)
            data = fp.read()
            fp.close()
            response = http.request.make_response(data, [
                ('Content-Type', 'application/vnd.ms-excel'),
                ('Content-Disposition', content_disposition(u'滚动12月不良率.xlsx'))
            ])
        except Exception as e:
            logging.error('导出失败：原因：%s' % str(e))
            self.env.cr.rollback()
            return AjaxResult.error(msg='导出失败').str()
        return response


class RollingDefectRateData(models.Model):
    _name = 'rolling.defect.rate.data'
    _description = '滚动12月不良率中间表'

    material_mode = fields.Char('物料号', index=True)
    bundling_number = fields.Char('捆绑料号')
    big_type = fields.Char('备件大类')
    big_type_1 = fields.Char('备件大类Ⅰ级')
    pro_2 = fields.Char('产品Ⅱ级分类')
    pro_3 = fields.Char('产品Ⅲ级分类')
    natural_month = fields.Char('自然年月')
    warranty_num = fields.Integer('在保数量')
    repair_num = fields.Integer('报修数量')
