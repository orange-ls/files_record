import datetime
import logging
import re
from io import BytesIO

from psycopg2.extras import execute_values

from openpyxl import Workbook
from openpyxl.styles import Alignment, Side, Border, PatternFill, Font, NamedStyle

from odoo import models, fields, api, http
from odoo.http import content_disposition
from odoo.tools.ajax_result import AjaxResult
# 实际故障口径与逐年在保不良率共用同一份定义
from .warranty_defect_rate import ACTUAL_FAULT_CSJL_SQL

_logger = logging.getLogger(__name__)

# 维度模式与中间表字段名的映射（用于SQL聚合，白名单防注入）；
# sales_month 维度按销售月份自身分组，字段自映射
MEMORY_CATEGORY_FIELD_MAP = {
    'material': 'material_mode',
    'bundling': 'bundling_number',
    'sales_month': 'sales_month',
}

# 年份下拉框起始年份（含），选项列表自此枚举至当前系统年份（含）
MEMORY_YEAR_START = 2026


class MemoryDefectRate(models.Model):
    _name = 'memory.defect.rate'
    _description = '今年内存不良率'

    memory_type = fields.Selection([
        ('DDR4内存', 'DDR4内存'),
        ('DDR5内存', 'DDR5内存')
    ], string='内存类型', default='DDR4内存')
    category_mode = fields.Selection([
        ('material', '物料号'),
        ('bundling', '捆绑料号'),
        ('sales_month', '销售月份')
    ], string='维度模式', default='material')
    year = fields.Char('年份')
    category = fields.Char('维度')
    sales_month = fields.Char('销售月份')
    sales_num = fields.Integer('销量')
    repair_num = fields.Integer('报修数量')
    actual_fault_num = fields.Integer('实际故障数量')
    defect_rate = fields.Char('月报修率')
    actual_fault_rate = fields.Char('月实际故障率')

    @api.model
    def _get_memory_year(self):
        """年份口径：优先取页面context，否则默认当前系统年份（导出等无下拉框场景）"""
        return str(self._context.get('memory_year') or datetime.datetime.now().year)

    @api.model
    def fields_get(self, allfields=None, attributes=None):
        res = super(MemoryDefectRate, self).fields_get(allfields, attributes)
        remove_fields = ['create_uid', 'create_date', 'write_uid', 'write_date',
                         'memory_type', 'category_mode', 'year']
        for field in res.keys():
            res[field]['sortable'] = False
            if field in remove_fields:
                res[field]['searchable'] = False
        return res

    @api.model
    def search_read(self, domain=None, fields=None, offset=0, limit=None, order=None):
        memory_type = self._context.get('memory_type', 'DDR4内存')
        category_mode = self._context.get('category_mode', 'material')
        if domain is None:
            domain = []
        domain = list(domain)
        domain.append(('memory_type', '=', memory_type))
        domain.append(('category_mode', '=', category_mode))
        domain.append(('year', '=', self._get_memory_year()))
        return super(MemoryDefectRate, self).search_read(domain, fields, offset, limit, order)

    @api.model
    def search_count(self, args):
        memory_type = self._context.get('memory_type', 'DDR4内存')
        category_mode = self._context.get('category_mode', 'material')
        domain = list(args) if args else []
        domain.append(('memory_type', '=', memory_type))
        domain.append(('category_mode', '=', category_mode))
        domain.append(('year', '=', self._get_memory_year()))
        return super(MemoryDefectRate, self).search_count(domain)

    @api.model
    def refresh_data(self):
        """刷新内存不良率数据：更新中间表并预计算全部组合结果

        全部组合 = 各年份(2026至当前年) × 2种内存类型(DDR4/DDR5) × 3种维度(物料号/捆绑料号/销售月份)，
        每个年份只计算一次，刷新后一次性入库，年份/下拉框切换时直接查询已有结果。
        """
        try:
            self._refresh_memory_data()
            self._compute_all_combinations()
            _logger.info('[memory_defect_rate] 刷新成功，已预计算全部年份×内存类型×维度组合')
            return True
        except Exception as e:
            _logger.error('[memory_defect_rate] 刷新失败: %s', str(e), exc_info=True)
            raise

    @api.model
    def _refresh_memory_data(self):
        """刷新中间表：以BOM销量数据为主表，左连接报修数量数据计算各指标

        数据来源：
        - bom_total_table（BOM总表）：销量数据、捆绑料号（主表）
        - base_material：内存类型
        - compute_product_report（维修收发货表）：报修数量（子表）

        逻辑：
        1. BOM销量为主表：按material_mode+bundling_number+销售月份+内存类型汇总sum_count
        2. 报修数量为子表：按gzjwlh+销售月份汇总count，左连接到主表，无匹配时置0
        3. 年份范围取年份下拉框口径：2026（含）至当前系统年份，与预计算保持一致
        """
        # 1. 获取BOM销量数据（主表），关联base_material过滤内存类型
        sql_bom_data = f'''
            SELECT
                btt.material_mode,
                btt.bundling_number,
                TO_CHAR(btt.server_stare_time, 'YYYY-MM') AS sales_month,
                sum(btt.sum_count) AS sum_num,
                bm.spare_parts_category AS big_category
            FROM bom_total_table btt
            LEFT JOIN base_material bm ON bm.material_code = btt.material_mode
            WHERE btt.material_mode IS NOT NULL
                AND EXTRACT(YEAR FROM btt.server_stare_time) >= {MEMORY_YEAR_START}
                AND bm.spare_parts_category IN ('DDR4内存', 'DDR5内存')
            GROUP BY btt.material_mode, btt.bundling_number, sales_month, big_category
            ORDER BY btt.material_mode
        '''
        self._cr.execute(sql_bom_data)
        bom_data = self._cr.dictfetchall()

        # 2. 获取报修数量、实际故障数量数据（子表），按物料号+销售月份汇总
        sql_repair = f'''
            SELECT
                cpr.gzjwlh AS material_mode,
                CASE
                    WHEN cpr.create_time <= cpr.field_131ea__c THEN TO_CHAR(cpr.create_time, 'YYYY-MM')
                    ELSE TO_CHAR(cpr.field_131ea__c, 'YYYY-MM')
                END sales_month,
                count(*) AS repair_num,
                SUM(CASE WHEN cpr.csjl IN ({ACTUAL_FAULT_CSJL_SQL}) THEN 1 ELSE 0 END) AS actual_fault_num
            FROM compute_product_report cpr
            LEFT JOIN base_material bm ON bm.material_code = cpr.gzjwlh
            WHERE cpr.gzjwlh IS NOT NULL
                AND EXTRACT(YEAR FROM cpr.field_131ea__c) >= {MEMORY_YEAR_START}
                AND bm.spare_parts_category IN ('DDR4内存', 'DDR5内存')
            GROUP BY cpr.gzjwlh, sales_month
        '''
        self._cr.execute(sql_repair)
        repair_data_raw = self._cr.dictfetchall()

        # 构建报修/实际故障数量字典 {(material_mode, sales_month): (repair_num, actual_fault_num)}
        repair_map = {(row['material_mode'], row['sales_month']):
                      (row['repair_num'], row['actual_fault_num']) for row in repair_data_raw}

        # 3. 以BOM销量为主，左连接报修数据计算报修数量与实际故障数量
        result = []
        for bd in bom_data:
            repair_num, actual_fault_num = repair_map.get((bd['material_mode'], bd['sales_month']), (0, 0))
            result.append({
                'material_mode': bd['material_mode'],
                'bundling_number': bd['bundling_number'],
                'big_category': bd['big_category'],
                'sales_month': bd['sales_month'],
                'sales_num': bd['sum_num'] or 0,
                'repair_num': repair_num or 0,
                'actual_fault_num': actual_fault_num or 0,
            })

        # 4. 清空并插入中间表
        self._cr.execute('DELETE FROM memory_defect_rate_data')
        if result:
            columns = ['material_mode', 'bundling_number', 'big_category',
                       'sales_month', 'sales_num', 'repair_num', 'actual_fault_num']
            values_list = [tuple(rec.get(col) for col in columns) for rec in result]
            insert_sql = "INSERT INTO memory_defect_rate_data (%s) VALUES %%s" % ','.join(columns)
            execute_values(self._cr, insert_sql, values_list)
        self.env.cr.commit()
        _logger.info('[memory_defect_rate] 中间表刷新完成，共 %d 条', len(result))

    @api.model
    def _compute_all_combinations(self):
        """预计算全部组合（各年份 × 2种内存类型 × 3种维度）并入库

        年份列表与页面下拉框一致：2026（含）至当前系统年份（含）；
        每个年份独立计算一次，先整体清空再入库，保证各年份数据均已持久化且无重复。
        """
        # 清空结果表
        self._cr.execute('DELETE FROM memory_defect_rate')
        self._cr.commit()

        memory_types = ['DDR4内存', 'DDR5内存']
        category_modes = list(MEMORY_CATEGORY_FIELD_MAP.keys())
        current_year = datetime.datetime.now().year
        years = [str(y) for y in range(MEMORY_YEAR_START, current_year + 1)]
        now = datetime.datetime.now()
        columns = ['year', 'memory_type', 'category_mode', 'create_date', 'category',
                   'sales_month', 'sales_num', 'repair_num', 'actual_fault_num',
                   'defect_rate', 'actual_fault_rate']
        all_values = []

        for year in years:
            for memory_type in memory_types:
                for category_mode in category_modes:
                    category_field = MEMORY_CATEGORY_FIELD_MAP.get(category_mode, '')
                    if not category_field:
                        _logger.warning('[memory_defect_rate] 组合 %s-%s-%s 跳过，无效类别',
                                        year, memory_type, category_mode)
                        continue
                    sql = self._build_aggregation_sql(category_field)
                    # material分支直查源表，需同时限定BOM与报修两个子查询的年份；
                    # 占位符顺序：BOM年份、内存类型、报修年份
                    if category_field == 'material_mode':
                        self._cr.execute(sql, (year, memory_type, year))
                    else:
                        self._cr.execute(sql, (memory_type, year))
                    records = self._cr.dictfetchall()
                    for rec in records:
                        row = [year, memory_type, category_mode, now]
                        for key in ['category', 'sales_month',
                                    'sales_num', 'repair_num', 'actual_fault_num',
                                    'defect_rate', 'actual_fault_rate']:
                            row.append(rec.get(key))
                        all_values.append(tuple(row))
                    _logger.info('[memory_defect_rate] 组合 %s-%s-%s 计算完成，共 %d 条',
                                 year, memory_type, category_mode, len(records))

        if all_values:
            insert_sql = "INSERT INTO memory_defect_rate (%s) VALUES %%s" % ','.join(columns)
            execute_values(self._cr, insert_sql, all_values)
        self.env.cr.commit()
        _logger.info('[memory_defect_rate] 全部组合入库完成，共 %d 条', len(all_values))

    @api.model
    def _build_aggregation_sql(self, category_field):
        """构建聚合SQL：按维度聚合销量及报修数量，计算月报修率与月实际故障率

        :param category_field: 中间表中的维度字段名（已白名单校验）
        :return: SQL字符串（参数化查询传入memory_type与year；
                 material分支直查源表需两个年份参数，中间表分支需一个）
        """
        # 白名单校验防SQL注入
        if not re.match(r'^[a-z_]+$', category_field):
            raise ValueError('无效的类别字段: %s' % category_field)

        if category_field == 'material_mode':
            # 历史料号-后的00段统一替换为10，两侧独立汇总后连接，避免多捆绑行重复计入报修数量。
            # SQL含正则花括号，不能用f-string/format，实际故障口径表达式单独拼接
            actual_fault_expr = 'SUM(CASE WHEN cpr.csjl IN (%s) THEN 1 ELSE 0 END)' % ACTUAL_FAULT_CSJL_SQL
            return '''
                WITH bom_data AS (
                    SELECT
                        CASE WHEN btt.material_mode ~ '^[^-]{2,3}-00[^-]{4}$'
                             THEN OVERLAY(btt.material_mode PLACING '10' FROM POSITION('-' IN btt.material_mode) + 1 FOR 2)
                             ELSE btt.material_mode END AS category,
                        TO_CHAR(btt.server_stare_time, 'YYYY-MM') AS sales_month,
                        COALESCE(SUM(btt.sum_count), 0) AS sales_num
                    FROM bom_total_table btt
                    LEFT JOIN base_material bm ON bm.material_code = btt.material_mode
                    WHERE btt.material_mode IS NOT NULL
                        AND EXTRACT(YEAR FROM btt.server_stare_time) = %s
                        AND bm.spare_parts_category IN ('DDR4内存', 'DDR5内存')
                        AND bm.spare_parts_category = %s
                    GROUP BY 1, 2
                ),
                repair_data AS (
                    SELECT
                        CASE WHEN cpr.gzjwlh ~ '^[^-]{2,3}-00[^-]{4}$'
                             THEN OVERLAY(cpr.gzjwlh PLACING '10' FROM POSITION('-' IN cpr.gzjwlh) + 1 FOR 2)
                             ELSE cpr.gzjwlh END AS category,
                        CASE
                            WHEN cpr.create_time <= cpr.field_131ea__c THEN TO_CHAR(cpr.create_time, 'YYYY-MM')
                            ELSE TO_CHAR(cpr.field_131ea__c, 'YYYY-MM')
                        END AS sales_month,
                        COUNT(*) AS repair_num,
                        ''' + actual_fault_expr + ''' AS actual_fault_num
                    FROM compute_product_report cpr
                    LEFT JOIN base_material bm ON bm.material_code = cpr.gzjwlh
                    WHERE cpr.gzjwlh IS NOT NULL
                        AND EXTRACT(YEAR FROM cpr.field_131ea__c) = %s
                        AND bm.spare_parts_category IN ('DDR4内存', 'DDR5内存')
                    GROUP BY 1, 2
                )
                SELECT
                    b.category,
                    b.sales_month,
                    b.sales_num,
                    COALESCE(r.repair_num, 0) AS repair_num,
                    COALESCE(r.actual_fault_num, 0) AS actual_fault_num,
                    CASE
                        WHEN b.sales_num = 0 THEN '0.00%%'
                        ELSE ROUND(COALESCE(r.repair_num, 0) * 100.0 / b.sales_num, 2) || '%%'
                    END AS defect_rate,
                    CASE
                        WHEN b.sales_num = 0 THEN '0.00%%'
                        ELSE ROUND(COALESCE(r.actual_fault_num, 0) * 100.0 / b.sales_num, 2) || '%%'
                    END AS actual_fault_rate
                FROM bom_data b
                LEFT JOIN repair_data r
                    ON b.category = r.category AND b.sales_month = r.sales_month
                ORDER BY b.category, b.sales_month
            '''

        return '''
            SELECT
                {cf} AS category,
                sales_month,
                SUM(sales_num) AS sales_num,
                SUM(repair_num) AS repair_num,
                SUM(actual_fault_num) AS actual_fault_num,
                CASE
                    WHEN SUM(sales_num) = 0 THEN '0.00%%'
                    ELSE ROUND(SUM(repair_num) * 100.0 / SUM(sales_num), 2) || '%%'
                END AS defect_rate,
                CASE
                    WHEN SUM(sales_num) = 0 THEN '0.00%%'
                    ELSE ROUND(SUM(actual_fault_num) * 100.0 / SUM(sales_num), 2) || '%%'
                END AS actual_fault_rate
            FROM memory_defect_rate_data
            WHERE big_category = %s AND {cf} IS NOT NULL AND LEFT(sales_month, 4) = %s
            GROUP BY {cf}, sales_month
            ORDER BY {cf}, sales_month
        '''.format(cf=category_field)

    @api.model
    def excel_export(self, domain, memory_type, category_mode, memory_year=None):
        """导出Excel"""
        try:
            memory_type = memory_type or 'DDR4内存'
            category_mode = category_mode or 'material'
            memory_year = memory_year or str(datetime.datetime.now().year)

            # 维度模式对应的列头
            category_labels = {
                'material': '物料号',
                'bundling': '捆绑料号',
                'sales_month': '销售月份',
            }

            # 销售月份维度下列表隐藏维度列，导出保持同口径去掉维度列
            if category_mode == 'sales_month':
                headers = ['销售月份', '销量', '报修数量', '实际故障数量', '月报修率', '月实际故障率']
                field_keys = ['sales_month', 'sales_num', 'repair_num', 'actual_fault_num',
                              'defect_rate', 'actual_fault_rate']
            else:
                headers = [category_labels.get(category_mode, '维度'), '销售月份',
                           '销量', '报修数量', '实际故障数量', '月报修率', '月实际故障率']
                field_keys = ['category', 'sales_month',
                              'sales_num', 'repair_num', 'actual_fault_num',
                              'defect_rate', 'actual_fault_rate']

            # 获取数据（年份经context过滤）
            records = self.with_context(memory_type=memory_type, category_mode=category_mode,
                                        memory_year=memory_year).search_read(domain)

            workbook = Workbook()
            sheet = workbook.active
            sheet.title = '今年内存不良率'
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
                ('Content-Disposition', content_disposition(u'今年内存不良率.xlsx'))
            ])
        except Exception as e:
            logging.error('导出失败：原因：%s' % str(e))
            self.env.cr.rollback()
            return AjaxResult.error(msg='导出失败').str()
        return response


class MemoryDefectRateData(models.Model):
    _name = 'memory.defect.rate.data'
    _description = '今年内存不良率中间表'

    material_mode = fields.Char('物料号', index=True)
    bundling_number = fields.Char('捆绑料号', index=True)
    big_category = fields.Char('内存类型')
    sales_month = fields.Char('销售月份')
    sales_num = fields.Integer('销量')
    repair_num = fields.Integer('报修数量')
    actual_fault_num = fields.Integer('实际故障数量')
