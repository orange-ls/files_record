import datetime
import logging
import re
from io import BytesIO
from lxml import etree

import psycopg2
from openpyxl import load_workbook, Workbook
from openpyxl.styles import Alignment, Side, Border, PatternFill, Font, NamedStyle
from psycopg2._psycopg import AsIs

from odoo import models, fields, api, http
from odoo.http import content_disposition
from odoo.tools.ajax_result import AjaxResult

_logger = logging.getLogger(__name__)


class NetworkProductRepairDetails(models.Model):
    _name = 'network.product.repair.details'
    _description = '网络产品报修明细'

    work_order_code = fields.Char(string='工单编码')
    office = fields.Char(string='办事处')
    customer_name = fields.Char(string='客户名称')
    material_code = fields.Char(string='物料号', required=True)
    product_line = fields.Char(string='产品线')
    product_type = fields.Char(string='产品类别')
    equipment_mode = fields.Char(string='设备型号')
    equipment_serial_number = fields.Char(string='设备序列号', required=True)
    get_date = fields.Date(string='收到坏件时间', required=True)
    send_date = fields.Date(string='给用户返件时间')
    factory = fields.Char(string='原厂')
    version = fields.Char(string='版本号', required=True)
    hand_method = fields.Char(string='处理方式', required=True)
    guaranteed = fields.Char(string='保内外')
    repair_status = fields.Char(string='维修状态')
    repair_date = fields.Date(string='报修时间', required=True)
    dcn_ship_date = fields.Date(string='DCN出货日期', required=True)
    work_day = fields.Integer(string='设备工作天数', compute='_compute_work_days', store=True)
    remark = fields.Text(string='备注')

    # _sql_constraints = [('equipment_serial_number_key', 'UNIQUE (equipment_serial_number)', '设备序列号不允许重复')]

    @api.depends('dcn_ship_date', 'repair_date')
    def _compute_work_days(self):
        for cls in self:
            if not isinstance(cls.repair_date, datetime.date) or not isinstance(cls.dcn_ship_date,
                                                                                datetime.date):
                cls.work_day = 0
                continue
            cls.work_day = (cls.repair_date - cls.dcn_ship_date).days

    @api.model
    def excel_import(self, file):
        try:
            # 解析excel
            if file.filename.split(".")[-1] not in ['xlsx']:
                return AjaxResult.error(msg=f'导入失败：文件格式错误').str()
            work_book = load_workbook(file, data_only=True)
            sheet = work_book.active
            excel_data = list(sheet.values)[1:]
            if not excel_data:
                return AjaxResult.error(msg=f'导入失败：文件内容为空，请检查导入文件').str()
            if len(excel_data[0]) != 18:
                return AjaxResult.error(msg=f'导入失败：文件模板不正确，请检查导入文件').str()
            sql = '''INSERT INTO network_product_repair_details (
                        work_order_code,
                        office,
                        customer_name,
                        material_code,
                        product_line,
                        product_type,
                        equipment_mode,
                        equipment_serial_number,
                        get_date,
                        send_date,
                        factory,
                        VERSION,
                        hand_method,
                        guaranteed,
                        repair_status,
                        repair_date,
                        dcn_ship_date,
                        work_day,
                        remark,
                        create_uid,
                        create_date 
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)'''
            for index, data in enumerate(excel_data, start=2):  # start from the second row
                try:
                    repair_date = data[15]
                    dcn_ship_date = data[16]
                    if not repair_date or not dcn_ship_date:
                        work_day = 0
                    else:
                        if isinstance(repair_date, str):
                            repair_date = datetime.datetime.strptime(repair_date, '%Y-%m-%d')
                        if isinstance(dcn_ship_date, str):
                            dcn_ship_date = datetime.datetime.strptime(dcn_ship_date, '%Y-%m-%d')
                        work_day = (repair_date - dcn_ship_date).days
                    self.env.cr.execute(sql, tuple([
                        data[0] if data[0] else None,
                        data[1] if data[1] else None,
                        data[2] if data[2] else None,
                        data[3],
                        data[4] if data[4] else None,
                        data[5] if data[5] else None,
                        data[6] if data[6] else None,
                        data[7],
                        data[8],
                        data[9] if data[9] else None,
                        data[10] if data[10] else None,
                        data[11],
                        data[12],
                        data[13] if data[13] else None,
                        data[14] if data[14] else None,
                        repair_date,
                        dcn_ship_date,
                        work_day,
                        data[17] if data[17] else None,
                        self.env.uid,
                        AsIs("(now() at time zone 'UTC')")
                    ]))
                except psycopg2.errors.NotNullViolation as e:
                    self.env.cr.rollback()
                    field_name = self._fields[e.diag.column_name].string
                    return AjaxResult.error(msg=f'导入失败：第 {index} 行，{field_name} 为必填字段').str()
                except psycopg2.errors.InvalidTextRepresentation as e:
                    self.env.cr.rollback()
                    return AjaxResult.error(msg=f'导入失败：第 {index} 行，原因：{e.diag.message_primary}，文字格式转换失败').str()
                except psycopg2.errors.InvalidDatetimeFormat as e:
                    self.env.cr.rollback()
                    return AjaxResult.error(msg=f'导入失败：第 {index} 行，原因：{e.diag.message_primary}，日期格式错误').str()
                except Exception as e:
                    self.env.cr.rollback()
                    msg = str(e.diag.message_primary)
                    if msg == 'tuple index out of range':
                        msg = '文件模板不正确'
                    if 'is of type date but expression is of type integer' in msg:
                        return AjaxResult.error(msg=f'导入失败：第 {index} 行，原因：{msg}，日期格式不正确').str()
                    return AjaxResult.error(msg=f'导入失败：第 {index} 行，原因：{msg}，请检查导入文件').str()
            self.env.cr.commit()
        except Exception as e:
            logging.error('导入失败：原因：%s' % (str(e),))
            self.env.cr.rollback()
            return AjaxResult.error(msg='导入失败').str()
        return AjaxResult.success(msg='导入成功').str()

    @api.model
    def excel_export(self, domain):
        try:
            headers = ['工单编码', '办事处', '客户名称', '物料号', '产品线', '产品类别', '设备型号', '设备序列号', '收到坏件时间', '给用户返件时间', '原厂', '版本号', '处理方式',
                       '保内外', '维修状态', '报修时间', 'DCN出货日期', '设备工作天数', '备注']
            records = self.search_read(domain)
            keys_to_remove = ['id', 'display_name', 'create_uid', 'create_date', 'write_uid', 'write_date',
                              '__last_update']
            workbook = Workbook()
            sheet = workbook.active
            sheet.title = '网络产品报修明细'
            sheet.column_dimensions['A'].width = 15
            sheet.column_dimensions['B'].width = 70
            sheet.column_dimensions['C'].width = 50
            sheet.column_dimensions['D'].width = 15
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
                for key, value in record.items():
                    if key in keys_to_remove:
                        continue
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
                                                          content_disposition(u'网络产品报修明细.xlsx'))])
        except Exception as e:
            logging.error('导出失败：原因：%s' % (str(e),))
            self.env.cr.rollback()
            return AjaxResult.error(msg='导出失败').str()
        return response

    @api.model
    def fields_view_get(self, view_id=None, view_type='tree', toolbar=False,
                        submenu=False):
        res = super(NetworkProductRepairDetails, self).fields_view_get(view_id, view_type, toolbar, submenu)

        doc = etree.XML(res['arch'])
        if res['model'] == "network.product.repair.details" and view_type == 'tree':
            all_fields = doc.xpath("//field")
            # 没有编辑权限
            if not self.env.user.has_group("xc_defect_rate.network_product_repair_details_edit_group"):
                for field in all_fields:
                    field.set('modifiers', '{"readonly":true}')
                doc.set('edit', 'false')
                doc.set('create', 'false')
        res['arch'] = etree.tostring(doc)
        return res

    @api.model
    def fields_get(self, allfields=None, attributes=None):
        res = super(NetworkProductRepairDetails, self).fields_get(allfields, attributes)
        fields_filter = ['create_date', 'create_uid', 'write_date', 'write_uid']
        for field in res:
            if field in fields_filter:
                res[field]['searchable'] = False  # 筛选
                res[field]['sortable'] = False  # 分组（有排序功能）
        return res
