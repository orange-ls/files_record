# -*- coding: utf-8 -*-
# @Time: 2024-02-06
# @Author: hcq
# @File: supply_defect_rate.py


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
from odoo.tools import config
from xc_addons.xc_common.xc_utils import XcMessage

_logger = logging.getLogger(__name__)


class SupplyDefectRate(models.Model):
    _name = 'supply.defect.rate'
    _description = '维修品质不良率报表'

    xmmc = fields.Char('项目名称')
    wldm = fields.Char('故障件物料号')
    wlms = fields.Char('物料描述')
    wlmc = fields.Char('故障件名称')
    xsnf = fields.Char('销售年份')
    xl = fields.Integer('销量')
    bxsl = fields.Integer('报修数量')
    sjgh = fields.Integer('实际更换')
    sjfc = fields.Integer('实际返厂')
    jzbl = fields.Integer('介质保留')
    wfxgz = fields.Integer('未复现故障')
    sjgz = fields.Integer('实际故障')
    sjbll = fields.Char('实际不良率')
    hardware_rate = fields.Char('硬件更换不良率')
    gysllbll = fields.Char('供应商理论不良率')
    blbd = fields.Char('不良比对')
    flag = fields.Selection([('0', '物料维度'), ('1', '项目维度')], string='维度', default='1')
    proj_name_sn = fields.Char('项目名称_溯源')
    crm_no_sn = fields.Char('CRM立项编号')
    is_na_customer = fields.Char('是否NA客户')


    @api.model
    def fields_get(self, allfields=None, attributes=None):
        remove_fields = ['create_uid', 'create_date', 'write_uid', 'write_date', 'xmmc', 'is_na_customer']
        res = super(SupplyDefectRate, self).fields_get(allfields, attributes)
        for field in res.keys():
            res[field]['sortable'] = False
            if field in remove_fields:
                res[field]['searchable'] = False
        return res

    @api.model
    def search_read(self, domain=None, fields=None, offset=0, limit=None, order=None):
        flag = str(self._context.get('flag', '1'))
        if domain is None:
            domain = []
        domain = list(domain)
        domain.append(('flag', '=', flag))
        return super(SupplyDefectRate, self).search_read(domain, fields, offset, limit, order)

    @api.model
    def search_count(self, args):
        flag = str(self._context.get('flag', '1'))
        domain = list(args) if args else []
        domain.append(('flag', '=', flag))
        return super(SupplyDefectRate, self).search_count(domain)

    @api.model
    def change_domain_to_sql(self, domain):
        query = self._where_calc(domain)
        from_clause, where_clause, where_clause_params = query.get_sql()
        where_str = where_clause and (" AND %s" % where_clause) or ''
        where_clause_params = map(lambda x: "'" + str(x) + "'", where_clause_params)
        sst_params = where_str % tuple(where_clause_params)
        return sst_params

    @api.model
    def get_sql(self):
        flag = str(self._context.get('flag'))
        sql_material = '''
            --物料维度
            WITH
            sn_bom_data AS(
                SELECT
                    material_code,
                    max(material_desc) wlms,
                    '汇总' y,
                    to_char(service_start_time, 'YYYY' ) xsnf,
                    sum(material_num) xl
                FROM
                    sn_service_bom_info
                GROUP BY
                    material_code,
                    to_char(service_start_time, 'YYYY' )
            ),
                
            sn_complete_data AS(
                SELECT
                    complete_sn,max(service_start_time) service_start_time
                FROM
                    sn_service_complete_info
                GROUP BY
                    complete_sn),
                
            compute_data AS(
                SELECT 
                    MAX(cpr.bjmc) AS wlmc,
                    cpr.gzjwlh,
                    '汇总' y,
                    to_char(scd.service_start_time, 'YYYY' ) xsnf,
                    COUNT(1) bxsl,
                    SUM ( CASE WHEN cpr.fhjlx = '故障件' OR cpr.fhjlx = '工厂补发新件' OR cpr.fhjlx = '介质保留' THEN 1 ELSE 0 END ) sjgh,
                    SUM ( CASE WHEN cpr.fcsj IS NOT NULL THEN 1 ELSE 0 END ) sjfc,
                    SUM ( CASE WHEN cpr.csjl = '介质保留' THEN 1 ELSE 0 END ) jzbl,
                    SUM ( CASE WHEN cpr.csjl = '故障件未复现故障' THEN 1 ELSE 0 END ) wfxgz,
                    SUM ( CASE WHEN cpr.csjl in ('故障件确认故障','介质保留','新件测试正常','新件测试故障','新件存在故障') THEN 1 ELSE 0 END ) sjgz 
                FROM
                    compute_product_report cpr
                    LEFT JOIN sn_complete_data scd ON cpr."field_G59Xd__c" = scd.complete_sn
                WHERE
                    cpr.gzjwlh IS NOT NULL
                GROUP BY
                    cpr.gzjwlh,
                    to_char(scd.service_start_time, 'YYYY' )
                ORDER BY gzjwlh, xsnf
            )
            '''
        sql_material_sel = '''
            SELECT
                null as xmmc, wldm, wlms, wlmc, xsnf, xl, bxsl, sjgh, sjfc, jzbl, wfxgz, sjgz,
                ROUND(sjgz * 100 :: NUMERIC / xl, 2 ) || '%' sjbll,
                ROUND(sjgh * 100 :: NUMERIC / xl, 2 ) || '%' hardware_rate,
                ROUND(supplier_defect_rate * 100 :: NUMERIC, 2 ) || '%' gysllbll,
                CASE
                    WHEN sjgz / xl IS NULL THEN '/' 
                    WHEN (sjgz :: NUMERIC / xl ) <= supplier_defect_rate THEN '低' 
                    ELSE'高' 
                END blbd 
            FROM(
                SELECT
                    cd.gzjwlh wldm,
                    sbd.wlms wlms,
                    cd.wlmc wlmc,
                    cd.xsnf xsnf,
                    sbd.xl xl,
                    cd.bxsl,
                    cd.sjgh,
                    cd.sjfc,
                    cd.jzbl,
                    cd.wfxgz,
                    cd.sjgz
                FROM
                    compute_data cd
                    LEFT JOIN sn_bom_data sbd ON sbd.material_code=cd.gzjwlh AND sbd.xsnf=cd.xsnf
                UNION
                -- 汇总部分
                SELECT 
                    cd.gzjwlh wldm,
                    max(sbd.wlms) wlms,
                    max(cd.wlmc) wlmc,
                    cd.y xsnf,
                    sum(sbd.xl) xl,
                    sum(cd.bxsl) bxsl,
                    sum(cd.sjgh) sjgh,
                    sum(cd.sjfc) sjfc,
                    sum(cd.jzbl) jzbl,
                    sum(cd.wfxgz) wfxgz,
                    sum(cd.sjgz) sjgz
                FROM
                    compute_data cd
                    LEFT JOIN sn_bom_data sbd ON cd.gzjwlh = sbd.material_code AND cd.xsnf = sbd.xsnf
                GROUP BY
                    cd.gzjwlh, cd.y 
            )d
            LEFT JOIN supplier_defect_rate s ON d.wldm = s.material_code
            ORDER BY
                wldm,
                CASE 
                    WHEN xsnf = '汇总' THEN 3
                    WHEN xsnf IS NULL THEN 2
                    ELSE 1
                  END,
                CASE 
                    WHEN xsnf = '汇总' OR xsnf IS NULL THEN ''
                    ELSE xsnf
                END
        '''

        sql_project = '''
            --项目维度
            WITH
            sn_bom_data AS(
                SELECT
                    proj_name xmmc,
                    material_code,
                    max(material_desc) wlms,
                    '汇总' y,
                    to_char(service_start_time, 'YYYY' ) xsnf,
                    sum(material_num) xl
                FROM
                    sn_service_bom_info
                WHERE
                    (is_add IN('', '否') or is_add is null)
                GROUP BY
                    proj_name,
                    material_code,
                    to_char(service_start_time, 'YYYY' )
                
                UNION ALL
                SELECT
                    add_proj_name xmmc,
                    material_code,
                    max(material_desc) wlms,
                    '汇总' y,
                    to_char(service_start_time, 'YYYY' ) xsnf,
                    sum(material_num) xl
                FROM
                    sn_service_bom_info
                WHERE
                    is_add = '是'
                GROUP BY
                    add_proj_name,
                    material_code,
                    to_char(service_start_time, 'YYYY' )
            ),

            sn_complete_data AS(
                SELECT
                    complete_sn,max(service_start_time) service_start_time,max(proj_name) proj_name, max(crm_no) crm_no
                FROM
                    sn_service_complete_info
                GROUP BY
                    complete_sn),
  
            compute_data AS(
                SELECT 
                    field_ga1xx__c xmmc,
                    max(scd.proj_name) proj_name_sn,
                    max(scd.crm_no) crm_no_sn,
                    MAX(cpr.bjmc) AS wlmc,
                    cpr.gzjwlh,
                    '汇总' y,
                    to_char(scd.service_start_time, 'YYYY' ) xsnf,
                    COUNT(1) bxsl,
                    SUM ( CASE WHEN cpr.fhjlx = '故障件' OR cpr.fhjlx = '工厂补发新件' OR cpr.fhjlx = '介质保留' THEN 1 ELSE 0 END ) sjgh,
                    SUM ( CASE WHEN cpr.fcsj IS NOT NULL THEN 1 ELSE 0 END ) sjfc,
                    SUM ( CASE WHEN cpr.csjl = '介质保留' THEN 1 ELSE 0 END ) jzbl,
                    SUM ( CASE WHEN cpr.csjl = '故障件未复现故障' THEN 1 ELSE 0 END ) wfxgz,
                    SUM ( CASE WHEN cpr.csjl in ('故障件确认故障','介质保留','新件测试正常','新件测试故障','新件存在故障') THEN 1 ELSE 0 END ) sjgz
                FROM
                    compute_product_report cpr
                    LEFT JOIN sn_complete_data scd ON cpr."field_G59Xd__c" = scd.complete_sn
                WHERE
                    cpr.gzjwlh IS NOT NULL
                GROUP BY
                    cpr.field_ga1xx__c,
                    cpr.gzjwlh,
                    to_char(scd.service_start_time, 'YYYY' )
                ORDER BY field_ga1xx__c, gzjwlh, xsnf
            ),

            na_customer_list AS(
                SELECT DISTINCT crm_no FROM key_project_monitoring_na_customer_list
            )
            '''
        sql_project_sel = '''
            SELECT
                xmmc, proj_name_sn, crm_no_sn, wldm, wlms, wlmc, xsnf, xl, bxsl, sjgh, sjfc, jzbl, wfxgz, sjgz,
                ROUND(sjgz * 100 :: NUMERIC / xl, 2 ) || '%' sjbll,
                ROUND(sjgh * 100 :: NUMERIC / xl, 2 ) || '%' hardware_rate,
                ROUND(supplier_defect_rate * 100 :: NUMERIC, 2 ) || '%' gysllbll,
                CASE
                    WHEN sjgz / xl IS NULL THEN '/'
                    WHEN (sjgz :: NUMERIC / xl ) <= supplier_defect_rate THEN '低'
                    ELSE'高'
                END blbd,
                CASE WHEN na.crm_no IS NOT NULL THEN '是' ELSE '否' END as is_na_customer
            FROM(
                SELECT
                    cd.xmmc, cd.proj_name_sn, cd.crm_no_sn, cd.gzjwlh wldm, sbd.wlms wlms, cd.wlmc wlmc, cd.xsnf xsnf,
                    sbd.xl xl, cd.bxsl, cd.sjgh, cd.sjfc, cd.jzbl, cd.wfxgz, cd.sjgz
                FROM
                    compute_data cd
                    LEFT JOIN sn_bom_data sbd ON sbd.material_code=cd.gzjwlh AND sbd.xsnf=cd.xsnf AND cd.xmmc=sbd.xmmc
                UNION
                -- 汇总部分
                SELECT 
                    cd.xmmc,max(cd.proj_name_sn) proj_name_sn, max(cd.crm_no_sn) crm_no_sn, 
                    cd.gzjwlh wldm,
                    max(sbd.wlms) wlms,
                    max(cd.wlmc) wlmc,
                    cd.y xsnf,
                    sum(sbd.xl) xl,
                    sum(cd.bxsl) bxsl,
                    sum(cd.sjgh) sjgh,
                    sum(cd.sjfc) sjfc,
                    sum(cd.jzbl) jzbl,
                    sum(cd.wfxgz) wfxgz,
                    sum(cd.sjgz) sjgz
                FROM
                    compute_data cd
                    LEFT JOIN sn_bom_data sbd ON cd.gzjwlh = sbd.material_code AND cd.xsnf = sbd.xsnf AND cd.xmmc=sbd.xmmc
                GROUP BY
                    cd.xmmc, cd.gzjwlh, cd.y 
            )d
            LEFT JOIN supplier_defect_rate s ON d.wldm = s.material_code
            LEFT JOIN na_customer_list na ON d.crm_no_sn = na.crm_no
            ORDER BY
                xmmc, wldm, 
                CASE 
                    WHEN xsnf = '汇总' THEN 3
                    WHEN xsnf IS NULL THEN 2
                    ELSE 1
                END,
                CASE 
                    WHEN xsnf = '汇总' OR xsnf IS NULL THEN ''
                    ELSE xsnf
                END
        '''

        return (sql_material, sql_material_sel) if flag == '0' else (sql_project, sql_project_sel)

    @api.model
    def refresh_data(self):
        """刷新维修品质不良率报表数据"""
        # 删除该维度的旧数据
        self._cr.execute('DELETE FROM supply_defect_rate')
        self._cr.commit()
        for fv in ['0', '1']:
            self._refresh_data_by_flag(fv)
        return True

    @api.model
    def _refresh_data_by_flag(self, flag_value):
        """按维度刷新数据并入库"""
        # 执行SQL查询
        get_sql, get_sql_sel = self.with_context(flag=flag_value).get_sql()
        sql = '''%s SELECT * FROM (%s) sdr WHERE 1=1''' % (get_sql, get_sql_sel)
        self._cr.execute(sql)
        records = self._cr.dictfetchall()
        if flag_value == '0':
            records = self._process_material_records(records)
        if not records:
            self.env.cr.commit()
            return
        # 数据入库：使用execute_values批量插入
        field_keys = ['xmmc', 'wldm', 'wlms', 'wlmc', 'xsnf', 'xl', 'bxsl',
                      'sjgh', 'sjfc', 'jzbl', 'wfxgz', 'sjgz', 'sjbll',
                      'hardware_rate', 'gysllbll', 'blbd', 'proj_name_sn', 'crm_no_sn',
                      'is_na_customer']
        # table = self._table
        now = datetime.datetime.now()
        columns = ['flag', 'create_date'] + field_keys
        col_str = ','.join(columns)
        # template = '(' + '%s,' * len(columns)
        # template = template.rstrip(',') + ')'
        values_list = []
        for record in records:
            row = [flag_value, now]
            for key in field_keys:
                value = record.get(key)
                row.append(value if value is not None else None)
            values_list.append(tuple(row))
        insert_sql = "INSERT INTO supply_defect_rate (%s) VALUES %%s" % (col_str)
        execute_values(self._cr, insert_sql, values_list)
        self.env.cr.commit()

    def _process_material_records(self, records):
        """处理物料维度数据：过滤和汇总"""
        # 以物料号为键，存储每个物料号对应的记录列表
        records_by_material = defaultdict(list)
        for record in records:
            material = record['wldm']
            records_by_material[material].append(record)

        result = []
        for material, material_records in records_by_material.items():
            year_counts = defaultdict(int)
            for record in material_records:
                year = record['xsnf']
                if year:
                    if len(year) == 4 and year.isdigit():
                        year_counts[year] += 1

            # 过滤出'bxsl'和'sjgz'字段不为0，并且对于YYYY格式的年份重复的记录进行移除
            filtered_records = []
            xl = 0
            for record in material_records:
                year = record['xsnf']
                if record['bxsl'] != 0 or year_counts[year] == 1:
                    filtered_records.append(record)

            # 对于每组物料号的记录执行相同的逻辑
            for filtered_record in filtered_records:
                if filtered_record['xsnf'] != '汇总':
                    xl += filtered_record['xl'] if filtered_record['xl'] else 0
                    result.append(filtered_record)
                if filtered_record['xsnf'] == '汇总':
                    filtered_record['xl'] = xl
                    result.append(filtered_record)
        return result

    def find_records_by_ids(self, records, ids):
        """
        根据 ids 列表在 records 列表中查找对应的 records。

        :param records: List of records, each record is a dictionary containing an 'id' key.
        :param ids: List of ids to find in records.
        :return: List of records that match the ids.
        """
        # 使用列表推导式
        return [record for record in records if record['id'] in ids]

    @api.model
    def excel_export(self, domain, ids):
        try:
            flag = str(self._context.get('flag', '1'))
            if flag == '0':
                headers = ['故障件物料号', '物料描述', '故障件名称', '销售年份', '销量', '报修数量', '实际更换', '实际返厂', '介质保留',
                           '未复现故障', '实际故障', '实际不良率', '硬件更换不良率', '供应商理论不良率', '不良比对']
                field_keys = ['wldm', 'wlms', 'wlmc', 'xsnf', 'xl', 'bxsl', 'sjgh', 'sjfc', 'jzbl',
                              'wfxgz', 'sjgz', 'sjbll', 'hardware_rate', 'gysllbll', 'blbd']
            else:
                headers = ['项目名称_溯源', 'CRM立项编号', '故障件物料号', '物料描述', '故障件名称', '销售年份', '销量', '报修数量', '实际更换', '实际返厂', '介质保留',
                           '未复现故障', '实际故障', '实际不良率', '硬件更换不良率', '供应商理论不良率', '不良比对']
                field_keys = ['proj_name_sn', 'crm_no_sn', 'wldm', 'wlms', 'wlmc', 'xsnf', 'xl', 'bxsl', 'sjgh', 'sjfc', 'jzbl',
                              'wfxgz', 'sjgz', 'sjbll', 'hardware_rate', 'gysllbll', 'blbd']
            records = self.search_read(domain)
            workbook = Workbook()
            sheet = workbook.active
            sheet.title = '维修品质不良率报表'
            col_widths = [20 if h in ('项目名称_溯源', 'CRM立项编号', '故障件物料号') else 15 for h in headers]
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
                    elif type(value) == int:
                        sheet.cell(start_row, start_cell, value=value if value else 0).style = data_style
                    elif isinstance(value, float):
                        sheet.cell(start_row, start_cell, value=value if value else 0.00).style = data_style
                    elif isinstance(value, datetime.date):
                        sheet.cell(start_row, start_cell, value=value.strftime('%Y-%m-%d')).style = data_style
                    else:
                        sheet.cell(start_row, start_cell, value=value if value else '').style = data_style
                    start_cell += 1
                start_row += 1
            fp = BytesIO()
            workbook.save(fp)
            fp.seek(0)
            data = fp.read()
            fp.close()
            response = http.request.make_response(data, [('Content-Type', 'application/vnd.ms-excel'),
                                                         ('Content-Disposition',
                                                          content_disposition(u'维修品质不良率报表.xlsx'))])
        except Exception as e:
            logging.error('导出失败：原因：%s' % (str(e),))
            self.env.cr.rollback()
            return AjaxResult.error(msg='导出失败').str()
        return response

    @api.model
    def excel_export_report_data(self, domain, ids):
        # 将勾选的数据转换成domain
        try:
            flag = str(self._context.get('flag'))   # 0: 物料维度 1: 项目维度
            field = 'wldm' if flag == '0' else 'xmmc'
            field_dm = 'gzjwlh' if flag == '0' else 'field_ga1xx__c'
            records = self.search_read(domain)
            records = self.find_records_by_ids(records, ids)
            unique_values = {rec.get(field) for rec in records}
            li = list(unique_values)
            domain_report = [(field_dm, 'in', li)] if li else []
            return domain_report
        except Exception as e:
            logging.error('导出失败：原因：%s' % (str(e),))
            self.env.cr.rollback()
            return AjaxResult.error(msg='导出失败').str()




    @staticmethod
    def _parse_rate(rate_str):
        # Parse percentage string to float, e.g. '12.34%' -> 12.34
        if not rate_str or rate_str == '/':
            return 0.0
        try:
            return float(rate_str.replace('%', '').strip())
        except (ValueError, TypeError):
            return 0.0

    @api.model
    def action_send_defect_rate_email(self):
        """检查并发送项目维度不良率邮件（NA客户，硬件不良率/供应商理论不良率 ≥ 80%）"""
        _logger.info('[badrate] 开始检查并发送项目维度不良率邮件')
        try:
            # 1. 查询符合条件的NA客户数据
            self._cr.execute("SELECT * FROM supply_defect_rate WHERE flag = '1' AND is_na_customer = '是' AND xsnf != '汇总'")
            all_records = self._cr.dictfetchall()
            if not all_records:
                _logger.info('[badrate] 没有符合条件的NA客户数据')
                return False

            # 2. 按不良率对比条件过滤（硬件更换不良率 / 供应商理论不良率 ≥ 80%）
            matched = []
            for rec in all_records:
                hw = self._parse_rate(rec.get('hardware_rate'))
                gys = self._parse_rate(rec.get('gysllbll'))
                if gys > 0 and hw / gys >= 0.8:
                    rec['_rate_ratio'] = hw / gys
                    matched.append(rec)
            if not matched:
                _logger.info('[badrate] 没有满足不良率对比条件的数据')
                return False

            # 3. 指纹去重，判断是否首次发送
            send_log_model = self.env['supply.defect.rate.send.log'].sudo()
            existing_fps = send_log_model.find_existing_fingerprints(matched)
            for rec in matched:
                rec['_is_first_send'] = '是' if send_log_model.get_fingerprint(rec) not in existing_fps else '否'
            first_send = [r for r in matched if r['_is_first_send'] == '是']
            if not first_send:
                _logger.info('[badrate] 所有匹配数据已经发送过')
                return False

            # 4. 批量查询一线项目负责人、全国汇总数据
            crm_nos = list({r.get('crm_no_sn') for r in matched if r.get('crm_no_sn')})
            fl_map = self._query_front_line_leaders(crm_nos)
            national_map = self._compute_national_aggregation()
            self._enrich_records(matched, fl_map, national_map)

            # 5. 生成Excel附件并发送
            excel_data = self._generate_email_excel(matched)
            # receivers_str = config.get('defect_rate_email_receiver', '')
            receivers_str = self.env['ir.config_parameter'].sudo().get_param('defect_rate_email_receiver')
            if not receivers_str:
                _logger.warning('[badrate] 未配置收件人邮箱（defect_rate_email_receiver）')
                return False
            receivers = [r.strip() for r in receivers_str.split(',') if r.strip()]

            subject = '项目维度不良率监控告警（NA客户）'
            # 服务器时间为UTC，加8小时转为北京时间
            now_str = (datetime.datetime.now() + datetime.timedelta(hours=8)).strftime('%Y-%m-%d %H:%M:%S')
            body_html = (
                '<html><body>'
                '<p>以下项目维度的不良率数据满足监控条件，请查收附件。</p>'
                '<p>条件说明：NA客户且硬件更换不良率/供应商理论不良率 ≥ 80%</p>'
                f'<p>本次新增发送记录数：{len(first_send)} 条</p>'
                f'<p>发送时间：{now_str}</p>'
                '</body></html>'
            )
            for receiver in receivers:
                XcMessage.send_mail_file(
                    subject=subject, mail_msg=body_html, receiver=receiver,
                    attachment_data=excel_data,
                    attachment_filename='项目维度不良率监控告警.xlsx'
                )

            # 6. 记录发送日志
            batch_id = 'DR_' + (datetime.datetime.now() + datetime.timedelta(hours=8)).strftime('%Y-%m-%d %H:%M:%S')
            send_log_model.bulk_log_send(first_send, batch_id)
            _logger.info('[badrate] 邮件发送成功，批次号: %s', batch_id)
            return True
        except Exception as e:
            _logger.error('[badrate] 发送失败: %s', str(e), exc_info=True)
            return False

    def _query_front_line_leaders(self, crm_nos):
        """批量查询一线项目负责人，返回 {crm_no: sales} 映射"""
        if not crm_nos:
            return {}
        self._cr.execute("""
            SELECT crm_no, MAX(sales) AS sales
            FROM sn_service_complete_info
            WHERE crm_no IN %s AND sales IS NOT NULL
            GROUP BY crm_no
        """, [tuple(crm_nos)])
        return {row['crm_no']: row['sales'] for row in self._cr.dictfetchall()}

    def _compute_national_aggregation(self):
        """
        按物料号(wldm)汇总全国销量和实际更换，返回 {wldm: {'xl_sum', 'sjgh_sum', 'national_rate'}}
        汇总范围：supply_defect_rate 中 flag='1' 且 xsnf != '汇总' 的所有记录
        """
        self._cr.execute("""
            SELECT wldm, SUM(xl) AS xl_sum, SUM(sjgh) AS sjgh_sum
            FROM supply_defect_rate
            WHERE flag = '1' AND xsnf != '汇总' AND wldm IS NOT NULL
            GROUP BY wldm
        """)
        result = {}
        for row in self._cr.dictfetchall():
            xl_sum = row['xl_sum'] or 0
            sjgh_sum = row['sjgh_sum'] or 0
            rate = sjgh_sum * 100.0 / xl_sum if xl_sum else 0.0
            result[row['wldm']] = {
                'xl_sum': xl_sum,
                'sjgh_sum': sjgh_sum,
                'national_rate': '{:.2f}%'.format(rate)
            }
        return result

    def _enrich_records(self, records, fl_map, national_map):
        """为记录批量填充一线项目负责人和全国汇总字段"""
        for rec in records:
            rec['front_line_leader'] = fl_map.get(rec.get('crm_no_sn'), '')
            agg = national_map.get(rec.get('wldm'), {})
            rec['national_xl_sum'] = agg.get('xl_sum', 0)
            rec['national_sjgh_sum'] = agg.get('sjgh_sum', 0)
            rec['national_hardware_rate'] = agg.get('national_rate', '0.00%')

    def _generate_email_excel(self, records):
        """生成邮件附件Excel（项目维度不良率监控）"""
        wb = Workbook()
        ws = wb.active
        ws.title = '不良率监控'
        headers = [
            '项目名称_溯源', 'CRM立项编号', '故障件物料号', '物料描述',
            '故障件名称', '销售年份', '销量', '实际更换', '一线项目负责人',
            '硬件更换不良率', '供应商理论不良率', '不良率对比', '是否第一次发送',
            '全国物料销量总和', '全国实际更换总和', '全国硬件更换不良率'
        ]
        field_keys = [
            'proj_name_sn', 'crm_no_sn', 'wldm', 'wlms', 'wlmc',
            'xsnf', 'xl', 'sjgh', 'front_line_leader',
            'hardware_rate', 'gysllbll', '_rate_ratio', '_is_first_send',
            'national_xl_sum', 'national_sjgh_sum', 'national_hardware_rate'
        ]
        # 列宽设置
        cw = [20, 18, 16, 30, 16, 12, 10, 10, 16, 14, 14, 10, 14, 16, 16, 16]
        for i, w in enumerate(cw):
            ws.column_dimensions[chr(65 + i)].width = w

        # 样式定义
        head_font = Font(name='Microsoft YaHei Light', bold=True, color='FFFFFF', size=12)
        data_font = Font(name='SimSun', size=11, color='000000')
        center_align = Alignment(horizontal='center', vertical='center', wrap_text=True)
        thin_side = Side(border_style='thin')
        thin_border = Border(top=thin_side, left=thin_side, right=thin_side, bottom=thin_side)
        head_style = NamedStyle(name='ehs', font=head_font, border=thin_border,
                                alignment=center_align, fill=PatternFill(fill_type='solid', fgColor='808080'))
        data_style = NamedStyle(name='eds', font=data_font, border=thin_border,
                                alignment=center_align, fill=PatternFill(fill_type='solid', fgColor='FFFFFF'))

        # 写入表头
        for i, h in enumerate(headers):
            ws.cell(1, i + 1, value=h).style = head_style

        # 写入数据
        for ri, rec in enumerate(records, start=2):
            for ci, key in enumerate(field_keys, start=1):
                v = rec.get(key, '') or ''
                # 不良率对比：原始比值为小数，转为百分比显示
                if key == '_rate_ratio' and isinstance(v, (int, float)):
                    v = '{:.2%}'.format(v)
                elif isinstance(v, str):
                    v = re.sub('^=', ' =', v) if v else ''
                ws.cell(ri, ci, value=v).style = data_style

        fp = BytesIO()
        wb.save(fp)
        fp.seek(0)
        data = fp.read()
        fp.close()
        return data


class KeyProjectMonitoringNaCustomerList(models.Model):
    _name = 'key.project.monitoring.na.customer.list'
    _description = '重点项目监控NA客户清单'

    crm_no = fields.Char('CRM立项编号')
    proj_name = fields.Char('商机名称')
    end_customer = fields.Char('最终用户名称')
