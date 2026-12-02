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
CATEGORY_FIELD_MAP = {
    'material': 'material_code',
    'bundling': 'bundling_number',
    'big_type': 'big_type',
    'big_type_1': 'big_type_1',
    'pro_2': 'pro_2',
    'pro_3': 'pro_3',
}

# 实际故障口径：测试结论命中以下任一值视为真实故障，与supply_defect_rate的sjgz口径保持一致
ACTUAL_FAULT_CSJL = ('故障件确认故障', '介质保留', '新件测试正常', '新件测试故障', '新件存在故障')
ACTUAL_FAULT_CSJL_SQL = ', '.join("'%s'" % value for value in ACTUAL_FAULT_CSJL)


class WarrantyDefectRate(models.Model):
    _name = 'warranty.defect.rate'
    _description = '逐年在保不良率'

    year_mode = fields.Selection([
        ('natural', '自然年'),
        ('nth_year', '汇总第几年')
    ], string='年份模式', default='natural')
    category_mode = fields.Selection([
        ('material', '物料号'),
        ('bundling', '捆绑料号'),
        ('big_type', '备件大类'),
        ('big_type_1', '备件大类Ⅰ级'),
        ('pro_2', '产品Ⅱ级分类'),
        ('pro_3', '产品Ⅲ级分类')
    ], string='维度模式', default='material')
    category = fields.Char('维度')
    material_desc = fields.Char('描述')
    big_type = fields.Char('备件大类')
    big_type_1 = fields.Char('备件大类Ⅰ级')
    pro_2 = fields.Char('产品Ⅱ级分类')
    pro_3 = fields.Char('产品Ⅲ级分类')
    sales_year = fields.Integer('销售年份')
    natural_year = fields.Integer('自然年份')
    years = fields.Integer('第几年')
    sales_num = fields.Integer('销量')
    warranty_num = fields.Integer('在保数量')
    repair_num = fields.Integer('报修数量')
    actual_fault_num = fields.Integer('实际故障数量')
    defect_rate = fields.Char('在保报修率')
    actual_fault_rate = fields.Char('在保实际故障率')

    @api.model
    def fields_get(self, allfields=None, attributes=None):
        res = super(WarrantyDefectRate, self).fields_get(allfields, attributes)
        remove_fields = ['create_uid', 'create_date', 'write_uid', 'write_date',
                         'year_mode', 'category_mode']
        for field in res.keys():
            res[field]['sortable'] = False
            if field in remove_fields:
                res[field]['searchable'] = False
        return res

    @api.model
    def search_read(self, domain=None, fields=None, offset=0, limit=None, order=None):
        year_mode = self._context.get('year_mode', 'natural')
        category_mode = self._context.get('category_mode', 'material')
        if domain is None:
            domain = []
        domain = list(domain)
        domain.append(('year_mode', '=', year_mode))
        domain.append(('category_mode', '=', category_mode))
        return super(WarrantyDefectRate, self).search_read(domain, fields, offset, limit, order)

    @api.model
    def search_count(self, args):
        year_mode = self._context.get('year_mode', 'natural')
        category_mode = self._context.get('category_mode', 'material')
        domain = list(args) if args else []
        domain.append(('year_mode', '=', year_mode))
        domain.append(('category_mode', '=', category_mode))
        return super(WarrantyDefectRate, self).search_count(domain)

    @api.model
    def _get_category_field(self, category_mode):
        """获取维度字段名（白名单校验防SQL注入）"""
        field = CATEGORY_FIELD_MAP.get(category_mode, 'material_code')
        if not re.match(r'^[a-z_]+$', field):
            raise ValueError('无效的类别字段: %s' % field)
        return field

    @api.model
    def refresh_data(self):
        """刷新逐年在保不良率数据：更新分子表和分母表，并预计算全部12种组合结果

        12种组合 = 2种year_mode × 6种category_mode，刷新后一次性入库，
        下拉框切换时直接查询已有结果，无需重复计算。
        """
        try:
            self._refresh_numerator()
            self._refresh_denominator()
            # 预计算全部12种组合
            self._compute_all_combinations()
            _logger.info('[warranty_defect_rate] 刷新成功，已预计算全部12种组合')
            return True
        except Exception as e:
            _logger.error('[warranty_defect_rate] 刷新失败: %s', str(e), exc_info=True)
            raise

    @api.model
    def _refresh_numerator(self):
        """刷新逐年在保不良率分子表

        数据来源：compute_product_report（维修收发货表）
        逻辑：以物料号+销售年份为基础，生成从销售年份到当前年份的报修年份序列，
        左关联报修数量与实际故障数量（csjl命中ACTUAL_FAULT_CSJL的条数）。
        """
        sql = f'''
            WITH base_data AS(
                SELECT
                    cpr.wlh,
                    cpr.sales_year,
                    gs.repair_year,
                    (gs.repair_year - cpr.sales_year + 1) AS years
                FROM (
                    SELECT DISTINCT
                        gzjwlh as wlh,
                        EXTRACT(YEAR FROM field_131ea__c)::int AS sales_year    -- "服务开始时间"的年份
                    FROM compute_product_report
                    WHERE gzjwlh IS NOT NULL
                      AND gzjwlh NOT LIKE '304-%'    -- 业务口径：排除304-开头的物料
                ) cpr
                CROSS JOIN LATERAL generate_series(
                    cpr.sales_year,
                    EXTRACT(YEAR FROM CURRENT_DATE)::int
                ) AS gs(repair_year)
            ),
            cpr_data AS(
                SELECT
                    gzjwlh,
                    EXTRACT(YEAR FROM field_131ea__c)::int AS sales_year,
                    EXTRACT(YEAR FROM create_time)::int AS repair_year,
                    count(*) AS repair_num,
                    SUM(CASE WHEN csjl IN ({ACTUAL_FAULT_CSJL_SQL}) THEN 1 ELSE 0 END) AS actual_fault_num
                FROM compute_product_report
                WHERE gzjwlh IS NOT NULL
                  AND gzjwlh NOT LIKE '304-%'
                GROUP BY gzjwlh, sales_year, repair_year
            )
            SELECT
                bd.wlh AS material_code,
                bm.material_desc,
                bm.bundling_number,
                bm.spare_parts_category AS big_type,
                bm.spare_parts_category_1 AS big_type_1,
                bm.name AS pro_2,
                bm.product_category3 AS pro_3,
                bd.sales_year,
                bd.repair_year,
                bd.years,
                COALESCE(cd.repair_num, 0) AS repair_num,
                COALESCE(cd.actual_fault_num, 0) AS actual_fault_num
            FROM base_data bd
            LEFT JOIN base_material bm ON bm.material_code = bd.wlh
            LEFT JOIN cpr_data cd
                ON cd.gzjwlh = bd.wlh
                AND cd.sales_year = bd.sales_year
                AND cd.repair_year = bd.repair_year
        '''
        self._cr.execute(sql)
        records = self._cr.dictfetchall()

        # 清空分子表
        self._cr.execute('DELETE FROM warranty_defect_rate_numerator')
        if records:
            columns = ['material_code', 'material_desc', 'bundling_number', 'big_type', 'big_type_1',
                        'pro_2', 'pro_3', 'sales_year', 'repair_year', 'years', 'repair_num',
                        'actual_fault_num']
            values_list = [tuple(rec.get(col) for col in columns) for rec in records]
            insert_sql = "INSERT INTO warranty_defect_rate_numerator (%s) VALUES %%s" % ','.join(columns)
            execute_values(self._cr, insert_sql, values_list)
        self.env.cr.commit()
        _logger.info('[warranty_defect_rate] 分子表刷新完成，共 %d 条', len(records))

    @api.model
    def _refresh_denominator(self):
        """刷新逐年在保不良率分母表

        数据来源：bom_total_table（BOM总表）
        逻辑：
        1. sql_base_data: 以物料号+销售年份为基础，生成报修年份序列
        2. sql_bom_data: 按物料号+销售年份+服务结束年份汇总销量
        3. Python计算：在base_data基础上补充销量和在保数量
           - 销量：material_mode匹配且sales_year=stare_year的销量汇总
           - 在保数量：在上面的基础上，repair_year<=end_year的销量汇总
        """
        # 1. 获取基础数据
        sql_base_data = '''
            SELECT
                btt.material_mode,
                btt.material_desc,
                btt.bundling_number, btt.big_type, btt.big_type_1,
                btt.pro_2, btt.pro_3,
                btt.sales_year, gs.repair_year,
                (gs.repair_year - btt.sales_year + 1) AS years
            FROM (
                SELECT DISTINCT
                    material_mode,
                    bm.material_desc,
                    bm.bundling_number,
                    bm.spare_parts_category AS big_type,
                    bm.spare_parts_category_1 AS big_type_1,
                    bm.name AS pro_2,
                    bm.product_category3 AS pro_3,
                    EXTRACT(YEAR FROM server_stare_time)::int AS sales_year
                FROM bom_total_table btt
                LEFT JOIN base_material bm ON bm.material_code = btt.material_mode
                WHERE btt.material_mode IS NOT NULL
                  AND btt.material_mode NOT LIKE '304-%'    -- 业务口径：排除304-开头的物料
            ) btt
            CROSS JOIN LATERAL generate_series(
                btt.sales_year,
                EXTRACT(YEAR FROM CURRENT_DATE)::int
            ) AS gs(repair_year)
        '''
        self._cr.execute(sql_base_data)
        base_data = self._cr.dictfetchall()

        # 2. 获取BOM销量数据
        sql_bom_data = '''
            SELECT
                material_mode,
                sum(sum_count) AS sales_num,
                EXTRACT(YEAR FROM server_stare_time)::int AS stare_year,
                EXTRACT(YEAR FROM server_end_time)::int AS end_year
            FROM bom_total_table
            WHERE material_mode IS NOT NULL
              AND material_mode NOT LIKE '304-%'
            GROUP BY material_mode, stare_year, end_year
            ORDER BY material_mode, stare_year, end_year
        '''
        self._cr.execute(sql_bom_data)
        bom_data_raw = self._cr.dictfetchall()

        # 按material_mode构建字典 {material_mode: [{sales_num, stare_year, end_year}, ...]}
        bom_data_map = defaultdict(list)
        for row in bom_data_raw:
            bom_data_map[row['material_mode']].append({
                'sales_num': row['sales_num'] or 0,
                'stare_year': row['stare_year'],
                'end_year': row['end_year'],
            })

        # 3. 计算销量和在保数量
        current_year = datetime.date.today().year
        result = []
        for bd in base_data:
            material_mode = bd['material_mode']
            sales_year = bd['sales_year']
            repair_year = bd['repair_year']

            bom_entries = bom_data_map.get(material_mode, [])
            sales_num = 0
            warranty_num = 0
            for entry in bom_entries:
                if entry['stare_year'] == sales_year:
                    sales_num += entry['sales_num']
                    # end_year为NULL时视为仍在保（用当前年份替代）
                    effective_end_year = entry['end_year'] if entry['end_year'] is not None else current_year
                    if repair_year <= effective_end_year:
                        warranty_num += entry['sales_num']

            result.append({
                'material_code': material_mode,
                'material_desc': bd['material_desc'],
                'bundling_number': bd['bundling_number'],
                'big_type': bd['big_type'],
                'big_type_1': bd['big_type_1'],
                'pro_2': bd['pro_2'],
                'pro_3': bd['pro_3'],
                'sales_year': sales_year,
                'warranty_year': repair_year,
                'years': bd['years'],
                'sales_num': sales_num,
                'warranty_num': warranty_num,
            })

        # 4. 清空并插入分母表
        self._cr.execute('DELETE FROM warranty_defect_rate_denominator')
        if result:
            columns = ['material_code', 'material_desc', 'bundling_number', 'big_type', 'big_type_1',
                        'pro_2', 'pro_3', 'sales_year', 'warranty_year', 'years',
                        'sales_num', 'warranty_num']
            values_list = [tuple(rec.get(col) for col in columns) for rec in result]
            insert_sql = "INSERT INTO warranty_defect_rate_denominator (%s) VALUES %%s" % ','.join(columns)
            execute_values(self._cr, insert_sql, values_list)
        self.env.cr.commit()
        _logger.info('[warranty_defect_rate] 分母表刷新完成，共 %d 条', len(result))

    @api.model
    def _compute_all_combinations(self):
        """预计算全部12种组合（2种year_mode × 6种category_mode）并入库"""
        # 清空结果表
        self._cr.execute('DELETE FROM warranty_defect_rate')
        self._cr.commit()

        year_modes = ['natural', 'nth_year']
        category_modes = list(CATEGORY_FIELD_MAP.keys())
        now = datetime.datetime.now()
        columns = ['year_mode', 'category_mode', 'create_date', 'category',
                   'material_desc', 'big_type', 'big_type_1', 'pro_2', 'pro_3',
                   'sales_year', 'natural_year', 'years',
                   'sales_num', 'warranty_num', 'repair_num', 'actual_fault_num',
                   'defect_rate', 'actual_fault_rate']
        all_values = []

        for year_mode in year_modes:
            for category_mode in category_modes:
                # category_field = self._get_category_field(category_mode)
                category_field = CATEGORY_FIELD_MAP.get(category_mode, '')
                if not category_field:
                    _logger.warning('[warranty_defect_rate] 组合 %s-%s 跳过，无效类别', year_mode, category_mode)
                    continue
                sql = self._build_aggregation_sql(year_mode, category_field, category_mode)
                self._cr.execute(sql)
                records = self._cr.dictfetchall()
                for rec in records:
                    row = [year_mode, category_mode, now]
                    for key in ['category', 'material_desc', 'big_type', 'big_type_1', 'pro_2', 'pro_3',
                                'sales_year', 'natural_year', 'years',
                                'sales_num', 'warranty_num', 'repair_num', 'actual_fault_num',
                                'defect_rate', 'actual_fault_rate']:
                        row.append(rec.get(key))
                    all_values.append(tuple(row))
                _logger.info('[warranty_defect_rate] 组合 %s-%s 计算完成，共 %d 条', year_mode, category_mode, len(records))

        if all_values:
            insert_sql = "INSERT INTO warranty_defect_rate (%s) VALUES %%s" % ','.join(columns)
            execute_values(self._cr, insert_sql, all_values)
        self.env.cr.commit()
        _logger.info('[warranty_defect_rate] 全部组合入库完成，共 %d 条', len(all_values))

    @api.model
    def _build_aggregation_sql(self, year_mode, category_field, category_mode):
        """构建聚合SQL：从分子表和分母表按维度聚合，计算在保报修率与在保实际故障率

        以分子表为主，分母表左连接到分子表。
        当维度为物料号时，额外查询描述、备件大类等字段。

        :param year_mode: 'natural' 或 'nth_year'
        :param category_field: 中间表中的维度字段名（已白名单校验）
        :param category_mode: 维度模式，'material'时查询额外字段
        :return: SQL字符串
        """
        # 物料号维度时，从分子表提取描述、备件大类等附加字段
        if category_mode == 'material':
            # 历史料号-后的00段统一替换为10，分子分母各自归一汇总后再连接，避免数量倍增。
            category_field = """CASE WHEN material_code ~ '^[^-]{2,3}-00[^-]{4}$'
                                    THEN OVERLAY(material_code PLACING '10' FROM POSITION('-' IN material_code) + 1 FOR 2)
                                    ELSE material_code END"""
            extra_numerator = ''',
                        MAX(material_desc) AS material_desc,
                        MAX(big_type) AS big_type,
                        MAX(big_type_1) AS big_type_1,
                        MAX(pro_2) AS pro_2,
                        MAX(pro_3) AS pro_3'''
            extra_select = ''',
                    n.material_desc AS material_desc,
                    n.big_type AS big_type,
                    n.big_type_1 AS big_type_1,
                    n.pro_2 AS pro_2,
                    n.pro_3 AS pro_3'''
        else:
            extra_numerator = ''
            extra_select = ''',
                    NULL::text AS material_desc,
                    NULL::text AS big_type,
                    NULL::text AS big_type_1,
                    NULL::text AS pro_2,
                    NULL::text AS pro_3'''

        if year_mode == 'natural':
            # 自然年模式：按维度、销售年份、报修年份(自然年份)聚合
            return '''
                WITH numerator AS (
                    SELECT
                        {cf} AS category{extra_num},
                        sales_year,
                        repair_year AS natural_year,
                        SUM(repair_num) AS repair_num,
                        SUM(actual_fault_num) AS actual_fault_num
                    FROM warranty_defect_rate_numerator
                    WHERE {cf} IS NOT NULL
                    GROUP BY {cf}, sales_year, repair_year
                ),
                denominator AS (
                    SELECT
                        {cf} AS category,
                        sales_year,
                        warranty_year AS natural_year,
                        SUM(sales_num) AS sales_num,
                        SUM(warranty_num) AS warranty_num
                    FROM warranty_defect_rate_denominator
                    WHERE {cf} IS NOT NULL
                    GROUP BY {cf}, sales_year, warranty_year
                )
                SELECT
                    n.category AS category{extra_sel},
                    n.sales_year AS sales_year,
                    n.natural_year AS natural_year,
                    NULL::int AS years,
                    COALESCE(d.sales_num, 0) AS sales_num,
                    COALESCE(d.warranty_num, 0) AS warranty_num,
                    COALESCE(n.repair_num, 0) AS repair_num,
                    COALESCE(n.actual_fault_num, 0) AS actual_fault_num,
                    CASE
                        WHEN COALESCE(d.warranty_num, 0) = 0 THEN '0.00%'
                        ELSE ROUND(COALESCE(n.repair_num, 0) * 100.0 / d.warranty_num, 2) || '%'
                    END AS defect_rate,
                    CASE
                        WHEN COALESCE(d.warranty_num, 0) = 0 THEN '0.00%'
                        ELSE ROUND(COALESCE(n.actual_fault_num, 0) * 100.0 / d.warranty_num, 2) || '%'
                    END AS actual_fault_rate
                FROM numerator n
                LEFT JOIN denominator d
                    ON n.category = d.category
                    AND n.sales_year = d.sales_year
                    AND n.natural_year = d.natural_year
                ORDER BY category, sales_year, natural_year
            '''.format(cf=category_field, extra_num=extra_numerator, extra_sel=extra_select)
        else:
            # 汇总第几年模式：按维度、汇总第几年聚合
            return '''
                WITH numerator AS (
                    SELECT
                        {cf} AS category{extra_num},
                        years,
                        SUM(repair_num) AS repair_num,
                        SUM(actual_fault_num) AS actual_fault_num
                    FROM warranty_defect_rate_numerator
                    WHERE {cf} IS NOT NULL
                    GROUP BY {cf}, years
                ),
                denominator AS (
                    SELECT
                        {cf} AS category,
                        years,
                        SUM(sales_num) AS sales_num,
                        SUM(warranty_num) AS warranty_num
                    FROM warranty_defect_rate_denominator
                    WHERE {cf} IS NOT NULL
                    GROUP BY {cf}, years
                )
                SELECT
                    n.category AS category{extra_sel},
                    NULL::int AS sales_year,
                    NULL::int AS natural_year,
                    n.years AS years,
                    COALESCE(d.sales_num, 0) AS sales_num,
                    COALESCE(d.warranty_num, 0) AS warranty_num,
                    COALESCE(n.repair_num, 0) AS repair_num,
                    COALESCE(n.actual_fault_num, 0) AS actual_fault_num,
                    CASE
                        WHEN COALESCE(d.warranty_num, 0) = 0 THEN '0.00%'
                        ELSE ROUND(COALESCE(n.repair_num, 0) * 100.0 / d.warranty_num, 2) || '%'
                    END AS defect_rate,
                    CASE
                        WHEN COALESCE(d.warranty_num, 0) = 0 THEN '0.00%'
                        ELSE ROUND(COALESCE(n.actual_fault_num, 0) * 100.0 / d.warranty_num, 2) || '%'
                    END AS actual_fault_rate
                FROM numerator n
                LEFT JOIN denominator d
                    ON n.category = d.category
                    AND n.years = d.years
                ORDER BY category, years
            '''.format(cf=category_field, extra_num=extra_numerator, extra_sel=extra_select)

    @api.model
    def excel_export(self, domain, year_mode, category_mode):
        """导出Excel"""
        try:
            year_mode = year_mode or 'natural'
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

            if year_mode == 'natural':
                headers = [category_labels.get(category_mode, '维度'), '销售年份', '自然年份',
                           '销量', '在保数量', '报修数量', '实际故障数量', '在保报修率', '在保实际故障率']
                field_keys = ['category', 'sales_year', 'natural_year',
                              'sales_num', 'warranty_num', 'repair_num', 'actual_fault_num',
                              'defect_rate', 'actual_fault_rate']
            else:
                headers = [category_labels.get(category_mode, '维度'), '汇总第几年',
                           '在保数量', '报修数量', '实际故障数量', '在保报修率', '在保实际故障率']
                field_keys = ['category', 'years',
                              'warranty_num', 'repair_num', 'actual_fault_num',
                              'defect_rate', 'actual_fault_rate']

            # 物料号维度时增加额外字段：描述放在维度列后，其他放在最后
            if category_mode == 'material':
                headers.insert(1, '描述')
                field_keys.insert(1, 'material_desc')
                headers.extend(['备件大类', '备件大类Ⅰ级', '产品Ⅱ级分类', '产品Ⅲ级分类'])
                field_keys.extend(['big_type', 'big_type_1', 'pro_2', 'pro_3'])

            # 获取数据
            records = self.with_context(year_mode=year_mode, category_mode=category_mode).search_read(domain)

            workbook = Workbook()
            sheet = workbook.active
            sheet.title = '逐年在保不良率'
            col_widths = [20 if h == category_labels.get(category_mode, '维度') else 15 for h in headers]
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
                ('Content-Disposition', content_disposition(u'逐年在保不良率.xlsx'))
            ])
        except Exception as e:
            logging.error('导出失败：原因：%s' % str(e))
            self.env.cr.rollback()
            return AjaxResult.error(msg='导出失败').str()
        return response


class WarrantyDefectRateNumerator(models.Model):
    _name = 'warranty.defect.rate.numerator'
    _description = '逐年在保不良率分子表'

    material_code = fields.Char('物料号', index=True)
    material_desc = fields.Char('物料描述')
    bundling_number = fields.Char('捆绑料号')
    big_type = fields.Char('备件大类')
    big_type_1 = fields.Char('备件大类Ⅰ级')
    pro_2 = fields.Char('产品Ⅱ级分类')
    pro_3 = fields.Char('产品Ⅲ级分类')
    sales_year = fields.Integer('销售年份')
    repair_year = fields.Integer('报修年份')
    years = fields.Integer('第几年')
    repair_num = fields.Integer('报修数量')
    actual_fault_num = fields.Integer('实际故障数量')


class WarrantyDefectRateDenominator(models.Model):
    _name = 'warranty.defect.rate.denominator'
    _description = '逐年在保不良率分母表'

    material_code = fields.Char('物料号', index=True)
    material_desc = fields.Char('物料描述')
    bundling_number = fields.Char('捆绑料号')
    big_type = fields.Char('备件大类')
    big_type_1 = fields.Char('备件大类Ⅰ级')
    pro_2 = fields.Char('产品Ⅱ级分类')
    pro_3 = fields.Char('产品Ⅲ级分类')
    sales_year = fields.Integer('销售年份')
    warranty_year = fields.Integer('在保年份')
    years = fields.Integer('第几年')
    sales_num = fields.Integer('销量')
    warranty_num = fields.Integer('在保数量')
