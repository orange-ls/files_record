# -*- coding: utf-8 -*-
import io
import json

import xlrd
from openpyxl.cell import WriteOnlyCell
from openpyxl.utils import get_column_letter

from odoo import http
from odoo.http import request
import datetime
import logging
import re
from io import BytesIO

import psycopg2
from openpyxl import load_workbook, Workbook
from openpyxl.styles import Alignment, Side, Border, PatternFill, Font, NamedStyle, numbers
from psycopg2._psycopg import AsIs
from odoo.osv.expression import AND

from odoo.http import content_disposition
from odoo.tools.ajax_result import AjaxResult

_logger = logging.getLogger(__name__)


class ExcelHandleControllerV2(http.Controller):

    # 网络产品不良率, 导出Excel
    @http.route('/spare_parts/network_bad_report/export', type='http', auth='user')
    def network_bad_report_export(self, domain, context):
        try:
            response = request.env['network.bad.report'].with_context(json.loads(context)).excel_export(
                json.loads(domain))
            return response
        except Exception as e:
            return AjaxResult.error(code='500', msg=str(e), data=[])

    # PC,服务器,笔记本产品报修明细, 导入Excel
    @http.route('/base_repair_details/import', type='http', auth='user')
    def base_repair_details_import(self, file, flag):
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
            create_data = list()
            placeholder = ','.join(['%s'] * len(excel_data))
            sql = f'''INSERT INTO base_repair_details (
                        customer_name,
                        city,
                        mode,
                        sn,
                        kt_ship_date,
                        sla,
                        material_name,
                        material_code,
                        repair_num,
                        bad_sn,
                        repair_desc,
                        hand_method,
                        guaranteed,
                        repair_date,
                        work_day,
                        rma,
                        repair_status,
                        factory,
                        remark,
                        type,
                        create_uid,
                        create_date 
                    )VALUES ({','.join(['%s'] * 22)}) RETURNING id'''
            for index, data in enumerate(excel_data, start=2):  # start from the second row
                try:
                    if data[8] == 0:
                        request.env.cr.rollback()
                        return AjaxResult.error(
                            msg=f'导入失败：第 {index} 行，原因：报修数量为0').str()
                    repair_date = data[13]
                    kt_ship_date = data[4]
                    if not repair_date or not kt_ship_date:
                        work_day = 0
                    else:
                        if isinstance(repair_date, str):
                            repair_date = datetime.datetime.strptime(repair_date, '%Y-%m-%d')
                        if isinstance(kt_ship_date, str):
                            kt_ship_date = datetime.datetime.strptime(kt_ship_date, '%Y-%m-%d')
                        work_day = (repair_date - kt_ship_date).days
                    request.env.cr.execute(sql, tuple([
                        data[0] if data[0] else None,
                        data[1] if data[1] else None,
                        data[2] if data[2] else None,
                        data[3] if data[3] else None,
                        kt_ship_date,
                        data[5] if data[5] else None,
                        data[6] if data[6] else None,
                        data[7] if data[7] else None,
                        data[8] if data[8] else None,
                        data[9] if data[9] else None,
                        data[10] if data[10] else None,
                        data[11] if data[11] else None,
                        data[12] if data[12] else None,
                        repair_date,
                        work_day,
                        data[14],
                        data[15] if data[15] else None,
                        data[16] if data[16] else None,
                        data[17] if data[17] else None,
                        int(flag),
                        request.env.uid,
                        AsIs("(now() at time zone 'UTC')")
                    ]))
                except psycopg2.errors.NotNullViolation as e:
                    request.env.cr.rollback()
                    return AjaxResult.error(
                        msg=f'导入失败：第 {index} 行，原因：{request.env["base.repair.details"]._fields[e.diag.column_name].string}为必填字段').str()
                except psycopg2.errors.InvalidTextRepresentation as e:
                    request.env.cr.rollback()
                    return AjaxResult.error(
                        msg=f'导入失败：第 {index} 行，原因：{e.diag.message_primary}，文字格式转换失败').str()
                except psycopg2.errors.InvalidDatetimeFormat as e:
                    request.env.cr.rollback()
                    return AjaxResult.error(
                        msg=f'导入失败：第 {index} 行，原因：{e.diag.message_primary}，日期格式错误').str()
                except psycopg2.errors.DatetimeFieldOverflow as e:
                    request.env.cr.rollback()
                    return AjaxResult.error(
                        msg=f'导入失败：第 {index} 行，原因：{e.diag.message_primary}，日期超出限制').str()
                except Exception as e:
                    request.env.cr.rollback()
                    msg = str(e.diag.message_primary)
                    if msg == 'tuple index out of range':
                        msg = '文件模板不正确'
                    if 'is of type date but expression is of type integer' in msg:
                        return AjaxResult.error(msg=f'导入失败：第 {index} 行，原因：{msg}，日期格式不正确').str()
                    return AjaxResult.error(msg=f'导入失败：第 {index} 行，原因：{msg}，请检查导入文件').str()
            request.env.cr.commit()
        except Exception as e:
            logging.error('导入失败：原因：%s' % (str(e),))
            request.env.cr.rollback()
            return AjaxResult.error(msg='导入失败').str()
        return AjaxResult.success(msg='导入成功').str()

    # PC,服务器,笔记本产品报修明细, 导出Excel
    @http.route('/base_repair_details/export', type='http', auth='user')
    def base_repair_details_export(self, domain, flag, ids):
        try:
            if ids:
                ids = [int(item) for item in ids.split(',')]
                domain = AND([json.loads(domain), [('id', 'in', ids)]])
            else:
                domain = json.loads(domain)
            headers = ['客户名称', '设备交付城市', '整机型号', '报修服务器SN', '鲲泰出货时间', 'SLA时效', '物料名称',
                       '物料号', '报修数量', '坏件SN',
                       '故障现象',
                       '处理方式', '保内/外', '报修时间', '设备工作天数', 'RMA单号', '状态', '原厂', '备注']
            records = request.env['base.repair.details'].search_read(domain)
            keys_to_remove = ['id', 'type', 'display_name', 'create_uid', 'create_date', 'write_uid', 'write_date',
                              '__last_update']
            workbook = Workbook()
            sheet = workbook.active
            sheet.title = request.env['base.repair.details'].get_sheet_title(flag)
            sheet.column_dimensions['A'].width = 20
            sheet.column_dimensions['B'].width = 15
            sheet.column_dimensions['C'].width = 15
            sheet.column_dimensions['D'].width = 15
            sheet.column_dimensions['E'].width = 25
            sheet.column_dimensions['F'].width = 20
            sheet.column_dimensions['G'].width = 15
            sheet.column_dimensions['H'].width = 15
            sheet.column_dimensions['I'].width = 15
            sheet.column_dimensions['K'].width = 15
            sheet.column_dimensions['L'].width = 30
            sheet.column_dimensions['o'].width = 15
            sheet.column_dimensions['P'].width = 15
            sheet.column_dimensions['R'].width = 15
            sheet.column_dimensions['S'].width = 15
            sheet.column_dimensions['T'].width = 15
            sheet.column_dimensions['V'].width = 30
            sheet.column_dimensions['W'].width = 70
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
                                                          content_disposition(sheet.title + u'.xlsx'))])
        except Exception as e:
            logging.error('导出失败：原因：%s' % (str(e),))
            request.env.cr.rollback()
            return AjaxResult.error(msg='导出失败').str()
        return response

    # 供应商平均不良率, 导入Excel
    @http.route('/supplier_defect_rate/import', type='http', auth='user')
    def supplier_defect_rate_import(self, file, flag):
        try:
            # 解析excel
            if file.filename.split(".")[-1] not in ['xlsx']:
                return AjaxResult.error(msg=f'导入失败：文件格式错误').str()
            work_book = load_workbook(file, data_only=True)
            sheet = work_book.active
            excel_data = list(sheet.values)[1:]
            if not excel_data:
                return AjaxResult.error(msg=f'导入失败：文件内容为空，请检查导入文件').str()
            if len(excel_data[0]) != 4:
                return AjaxResult.error(msg=f'导入失败：文件模板不正确，请检查导入文件').str()
            create_data = list()
            placeholder = ','.join(['%s'] * 7)
            uid = request.env.uid
            sql = f'''INSERT INTO supplier_defect_rate (
                           material_code,
                           material_name,
                           material_desc,
                           supplier_defect_rate,
                           type,
                           create_uid,
                           create_date 
                       ) VALUES ({','.join(['%s'] * 7)}) 
                       ON CONFLICT (type, material_code) DO UPDATE
                       SET material_name = EXCLUDED.material_name,
                           material_desc = EXCLUDED.material_desc,
                           supplier_defect_rate = EXCLUDED.supplier_defect_rate,
                           write_uid = {uid},
                           write_date = (now() AT TIME ZONE 'UTC')
                       RETURNING id'''
            for index, data in enumerate(excel_data, start=2):
                try:
                    request.env.cr.execute(sql, tuple([
                        data[0] if data[0] else None,
                        data[1] if data[1] else None,
                        data[2] if data[2] else None,
                        data[3],
                        int(flag),
                        request.env.uid,
                        AsIs("(now() at time zone 'UTC')")
                    ]))
                except psycopg2.errors.NotNullViolation as e:
                    request.env.cr.rollback()
                    return AjaxResult.error(
                        msg=f'导入失败：第 {index} 行，原因：{request.env["supplier.defect.rate"]._fields[e.diag.column_name].string}为必填字段').str()
                except psycopg2.errors.InvalidTextRepresentation as e:
                    request.env.cr.rollback()
                    return AjaxResult.error(
                        msg=f'导入失败：第 {index} 行，原因：{e.diag.message_primary}，文字格式转换失败').str()
                except psycopg2.errors.InvalidDatetimeFormat as e:
                    request.env.cr.rollback()
                    return AjaxResult.error(
                        msg=f'导入失败：第 {index} 行，原因：{e.diag.message_primary}，日期格式错误').str()
                except psycopg2.errors.DatetimeFieldOverflow as e:
                    request.env.cr.rollback()
                    return AjaxResult.error(
                        msg=f'导入失败：第 {index} 行，原因：{e.diag.message_primary}，日期超出限制').str()
                except psycopg2.errors.UniqueViolation as e:
                    request.env.cr.rollback()
                    return AjaxResult.error(
                        msg=f'导入失败：第 {index} 行，原因：{e.diag.message_primary}，物料代码重复').str()
                except Exception as e:
                    request.env.cr.rollback()
                    msg = str(e)
                    if str(e) == 'tuple index out of range':
                        msg = '文件模板不正确'
                    return AjaxResult.error(msg=f'导入失败：第 {index} 行，原因：{msg}，请检查导入文件').str()
            request.env.cr.commit()
        except Exception as e:
            logging.error('导入失败：原因：%s' % (str(e),))
            request.env.cr.rollback()
            return AjaxResult.error(msg='导入失败').str()
        return AjaxResult.success(msg='导入成功').str()

    # 供应商平均不良率, 导出Excel
    @http.route('/supplier_defect_rate/export', type='http', auth='user')
    def supplier_defect_rate_export(self, domain, flag, ids):
        try:
            if ids:
                ids = [int(item) for item in ids.split(',')]
                domain = AND([json.loads(domain), [('id', 'in', ids)]])
            else:
                domain = json.loads(domain)
            headers = ['物料代码', '名称', '描述', '供应商平均不良率']
            records = request.env['supplier.defect.rate'].search_read(domain)
            keys_to_remove = ['id', 'type', 'display_name', 'create_uid', 'create_date', 'write_uid', 'write_date',
                              '__last_update']
            workbook = Workbook()
            sheet = workbook.active
            sheet.title = '供应商平均不良率'
            sheet.column_dimensions['A'].width = 15
            sheet.column_dimensions['B'].width = 15
            sheet.column_dimensions['C'].width = 40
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
            percentage_style = NamedStyle(name="PercentageStyle", font=font1, border=border, alignment=alignment,
                                          fill=fill1)
            percentage_style.number_format = '0.00%'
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
                        sheet.cell(start_row, start_cell, value=value if value else 0.00).style = percentage_style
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
                                                          content_disposition(sheet.title + u'.xlsx'))])
        except Exception as e:
            logging.error('导出失败：原因：%s' % (str(e),))
            request.env.cr.rollback()
            return AjaxResult.error(msg='导出失败').str()
        return response

    def find_records_by_ids(self ,records, ids):
        """
        根据 ids 列表在 records 列表中查找对应的 records。

        :param records: List of records, each record is a dictionary containing an 'id' key.
        :param ids: List of ids to find in records.
        :return: List of records that match the ids.
        """
        # 使用列表推导式
        return [record for record in records if record['id'] in ids]


    # 不良率, 导出Excel
    @http.route('/base_defect_rate/export', type='http', auth='user')
    def base_defect_rate_export(self, domain, context, ids):
        try:
            domain = json.loads(domain)
            workbook = Workbook(write_only=True)
            context = json.loads(context)
            flag = context.get('flag')
            title = request.env['base.defect.rate'].get_sheet_title(str(context.get('type')))
            sheet = workbook.create_sheet(index=0, title=title)
            # now_year = int(datetime.datetime.now().year)
            if flag == '2':
                headers = ['产品类别', '供应商理论不良率', '不良对比', '总销量',
                           '1年内派工单计数','1年期内派件未更换计数','一年内返修量','一年内故障件返回未复现故障计数', '一年不良',
                           '两年内派工单计数', '两年期内派件未更换计数', '两年内返修量', '两年内故障件返回未复现故障计数', '两年不良',
                           '三年内派工单计数', '三年期内派件未更换计数', '三年内返修量', '三年内故障件返回未复现故障计数', '三年不良',
                           '四年内派工单计数', '四年期内派件未更换计数', '四年内返修量', '四年内故障件返回未复现故障计数', '四年不良',
                           '五年内派工单计数', '五年期内派件未更换计数', '五年内返修量', '五年内故障件返回未复现故障计数', '五年不良', '销量开始日期', '销量截止日期']
            else:
                headers = ['产品类别', '物料号', '供应商信息', '供应商理论不良率', '不良对比', '总销量', '一年内返修量',
                       '一年不良', '两年内返修量', '两年不良',
                       '三年内返修量', '三年不良', '四年内返修量', '四年不良',
                       '五年内返修量', '五年不良', '销量开始日期', '销量截止日期']
            thin = Side(border_style="thin")
            font = Font(name=u"微软雅黑", size=11)
            fill = PatternFill(fill_type='solid', fgColor="C0C0C0")
            border = Border(top=thin, left=thin, right=thin, bottom=thin)
            alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
            head_style = NamedStyle(name="head_style", font=font, border=border, alignment=alignment, fill=fill)
            headers_data = []
            for i, header in enumerate(headers):
                headers_data.append(WriteOnlyCell(sheet, value=header))
                sheet.column_dimensions[get_column_letter(i + 1)].width = 20
            for cell in headers_data:
                cell.style = head_style
            sheet.append(headers_data)

            # merge_cells = ['A1:A2', 'B1:B2', 'C1:C2', 'D1:D2', 'E1:E2', 'F1:F2', 'G1:G2', 'H1:H2', 'I1:I2', 'J1:J2',
            #                'K1:N1', 'O1:R1', 'S1:S2']
            # for merge_cell in merge_cells:
            #     sheet.merged_cells.add(merge_cell)

            export_data = request.env['base.defect.rate'].with_context(context).web_search_read(domain, limit=1000)
            if ids:
                ids = [int(item) for item in ids.split(',')]
                records = self.find_records_by_ids(export_data.get('records',[]), ids)
            else:
                records = export_data.get('records',[])
            if flag == '2':
                for vo in records:
                    cell_data = [vo.get('prod_type') or None,
                                 vo.get('supplier_theory_rate') or None,
                                 vo.get('bad_rate_compared') or None,
                                 vo.get('sale_amount') or 0.00,
                                 vo.get('one_year_pjgd') or 0.00,
                                 vo.get('one_year_pjwghjs') or 0.00,
                                 vo.get('one_year_repair_num') or 0.00,
                                 vo.get('gzjwfxjs') or 0.00,
                                 vo.get('one_year_repair_rate') or None,
                                 vo.get('two_year_pjgd') or 0.00,
                                 vo.get('two_year_pjwghjs') or 0.00,
                                 vo.get('two_year_repair_num') or 0.00,
                                 vo.get('two_gzjwfxjs') or 0.00,
                                 vo.get('two_year_repair_rate') or None,
                                 vo.get('three_year_pjgd') or 0.00,
                                 vo.get('three_year_pjwghjs') or 0.00,
                                 vo.get('three_year_repair_num') or 0.00,
                                 vo.get('three_gzjwfxjs') or 0.00,
                                 vo.get('three_year_repair_rate') or None,
                                 vo.get('four_year_pjgd') or 0.00,
                                 vo.get('four_year_pjwghjs') or 0.00,
                                 vo.get('four_year_repair_num') or 0.00,
                                 vo.get('four_gzjwfxjs') or 0.00,
                                 vo.get('four_year_repair_rate') or None,
                                 vo.get('five_year_pjgd') or 0.00,
                                 vo.get('five_year_pjwghjs') or 0.00,
                                 vo.get('five_year_repair_num') or 0.00,
                                 vo.get('five_gzjwfxjs') or 0.00,
                                 vo.get('five_year_repair_rate') or None,
                                 context.get('searchParams').get('start_time'),
                                 context.get('searchParams').get('end_time'),

                                 ]
                    sheet.append(cell_data)
            else:
                for vo in records:
                    cell_data = [vo.get('prod_type') or None,
                                 vo.get('material_code') or None,
                                 vo.get('original_factory') or None,
                                 vo.get('supplier_theory_rate') or None,
                                 vo.get('bad_rate_compared') or None,
                                 vo.get('sale_amount') or 0.00,
                                 vo.get('one_year_repair_num') or 0.00,
                                 vo.get('one_year_repair_rate') or None,
                                 vo.get('two_year_repair_num') or 0.00,
                                 vo.get('two_year_repair_rate') or None,
                                 vo.get('three_year_repair_num') or 0.00,
                                 vo.get('three_year_repair_rate') or None,
                                 vo.get('four_year_repair_num') or 0.00,
                                 vo.get('four_year_repair_rate') or None,
                                 vo.get('five_year_repair_num') or 0.00,
                                 vo.get('five_year_repair_rate') or None,
                                 context.get('searchParams').get('start_time'),
                                 context.get('searchParams').get('end_time'),

                                 ]
                    sheet.append(cell_data)
            with io.BytesIO() as fp:
                workbook.save(fp)
                fp.seek(0)
                response = fp.read()

            return http.request.make_response(response,
                                              headers=[('Content-Disposition', content_disposition(title + '.xlsx')),
                                                       ('Content-Type', 'application/vnd.ms-excel')])
        except Exception as e:
            return AjaxResult.error().str()

    # 网络产品保修明细
    @http.route('/network_product_repair_details/edit_auth', type='json', auth='user')
    def summary_edit_auth(self):
        return request.env.user.has_group('xc_defect_rate.network_product_repair_details_edit_group')

    @http.route('/get_button_auth', type='json', auth='user')
    def get_button_auth(self, **kwargs):
        flag = kwargs.get('flag')
        user = request.env.user
        supplier_defect_rate = f'xc_defect_rate.supplier_defect_rate_group_{flag}'
        repair_details = f'xc_defect_rate.base_repair_details_group_{flag}'
        supplier_defect_rate_auth = user.has_group(supplier_defect_rate)
        repair_details_auth = user.has_group(repair_details)
        return {'supplier_defect_rate': supplier_defect_rate_auth, 'base_repair_details': repair_details_auth}

    @http.route('/base_defect_rate/material_sales_volume/import', type='http', auth='user')
    def material_sales_volume_import(self, file, flag):
        return request.env['material.sales.volume'].sales_volume_import(file, flag).str()

    @http.route('/base_defect_rate/material_sales_volume/export', type='http', auth='user')
    def material_sales_volume_export(self, domain, flag):
        if flag == '1':
            try:
                workbook = Workbook(write_only=True)
                domain = json.loads(domain)
                title = '计算产品存量'
                sheet = workbook.create_sheet(index=0, title=title)
                headers = ['项目名称', '物料号', '物料描述', '销售数量', '鲲泰出货时间', '产品类型']
                thin = Side(border_style="thin")
                font = Font(name=u"微软雅黑", size=11)
                fill = PatternFill(fill_type='solid', fgColor="C0C0C0")
                border = Border(top=thin, left=thin, right=thin, bottom=thin)
                alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
                head_style = NamedStyle(name="head_style", font=font, border=border, alignment=alignment, fill=fill)
                headers_data = []
                for i, header in enumerate(headers):
                    headers_data.append(WriteOnlyCell(sheet, value=header))
                    sheet.column_dimensions[get_column_letter(i + 1)].width = 20
                for cell in headers_data:
                    cell.style = head_style
                sheet.append(headers_data)

                export_data = request.env['material.sales.volume'].search_read(domain)

                for vo in export_data:
                    cell_data = [vo.get('proj_name') or None,
                                 vo.get('material_code') or None,
                                 vo.get('material_desc') or None,
                                 vo.get('sales_num') or 0,
                                 vo.get('kt_ship_date') or None,
                                 vo.get('product_type') or None,
                                 ]
                    sheet.append(cell_data)
                with io.BytesIO() as fp:
                    workbook.save(fp)
                    fp.seek(0)
                    response = fp.read()

                return http.request.make_response(response,
                                                  headers=[
                                                      ('Content-Disposition', content_disposition(title + '.xlsx')),
                                                      ('Content-Type', 'application/vnd.ms-excel')])
            except Exception as e:
                logging.error('导出失败：原因：%s' % (str(e),))
                return AjaxResult.error(msg='导出失败').str()
        elif flag == '2':
            try:
                workbook = Workbook(write_only=True)
                domain = json.loads(domain)
                title = '计算产品存量'
                sheet = workbook.create_sheet(index=0, title=title)
                headers = ['物料号', '物料描述', '销售数量', '鲲泰出货时间', '机型', '部件名称']
                thin = Side(border_style="thin")
                font = Font(name=u"微软雅黑", size=11)
                fill = PatternFill(fill_type='solid', fgColor="C0C0C0")
                border = Border(top=thin, left=thin, right=thin, bottom=thin)
                alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
                head_style = NamedStyle(name="head_style", font=font, border=border, alignment=alignment, fill=fill)
                headers_data = []
                for i, header in enumerate(headers):
                    headers_data.append(WriteOnlyCell(sheet, value=header))
                    sheet.column_dimensions[get_column_letter(i + 1)].width = 20
                for cell in headers_data:
                    cell.style = head_style
                sheet.append(headers_data)
                export_data = request.env['material.sales.volume'].web_search_read(domain)

                for vo in export_data.get('records', []):
                    cell_data = [
                                 vo.get('material_code') or None,
                                 vo.get('material_desc') or None,
                                 vo.get('sales_num') or 0,
                                 vo.get('kt_ship_date') or None,
                                 vo.get('type') or None,
                                 vo.get('material_name') or None,
                                 ]
                    sheet.append(cell_data)
                with io.BytesIO() as fp:
                    workbook.save(fp)
                    fp.seek(0)
                    response = fp.read()

                return http.request.make_response(response,
                                                  headers=[
                                                      ('Content-Disposition', content_disposition(title + '.xlsx')),
                                                      ('Content-Type', 'application/vnd.ms-excel')])
            except Exception as e:
                logging.error('导出失败：原因：%s' % (str(e),))
                return AjaxResult.error(msg='导出失败').str()

    # 维修品质不良率, 导出Excel
    @http.route('/spare_parts/supply_defect_rate_export', type='http', auth='user')
    def supply_defect_rate_export(self, domain, context, flag, ids, offset):
        try:
            if ids:
                ids = [int(item) for item in ids.split(',')]
            domain = json.loads(domain)
            odoo_context = json.loads(context)
            odoo_context.update({'flag': int(flag)})
            response = request.env['supply.defect.rate'].with_context(odoo_context).excel_export(
                domain, ids)
            return response
        except Exception as e:
            return AjaxResult.error(code='500', msg=str(e), data=[])

    @http.route('/spare_parts/supply_defect_rate_export_report', type='http', auth='user')
    def supply_defect_rate_export_report(self, domain, context, ids, offset):
        try:
            if ids:
                ids = [int(item) for item in ids.split(',')]
                domain = json.loads(domain)
                odoo_context = json.loads(context)
                domain_report = request.env['supply.defect.rate'].with_context(odoo_context).excel_export_report_data(domain, ids)

                workbook = Workbook(write_only=True)
                title = '维修品质不良率报表_报修详情'
                sheet = workbook.create_sheet(index=0, title=title)
                headers = [
                    'CRM工单号', '报修时间', '换件单号', '工单状态', '报修物料号', '备件名称', '备件物料号', '备件SN',
                    '备件派件时间', '备件签收时间', '派件方式', '是否超时', '派件费用', '备件出库地', '例外服务', '故障现象（客户报）', '返回件类型', '返回件物料号',
                    '返回件SN', '旧件返回快递', '旧件收件时间', '故障件交接测试时间', '故障现象（实测）', '测试结论',
                    '复测处理完成时间', '供应商', '返厂快递', '返厂时间', 'TAT', '修复件返回快递', '修复件收件时间',
                    '修复件物料号', '修复件SN', '修复件入库时间', '类别', '机型', 'SLA', '服务开始时间', '产品交付时间', '整机SN',
                    '项目名称', 'CRM立项编号', '客户信息', '负责人', '旧件返回对接人', '备注', '维修单号', '测试单号', '返厂单号', '特殊状态',
                    '处理方式', '产品使用天数', '库存地是否符合', '捆绑料号'
                ]

                thin = Side(border_style="thin")
                font = Font(name="微软雅黑", size=11)
                fill = PatternFill(fill_type='solid', fgColor="C0C0C0")
                border = Border(top=thin, left=thin, right=thin, bottom=thin)
                alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
                head_style = NamedStyle(name="head_style", font=font, border=border, alignment=alignment, fill=fill)

                headers_data = []
                column_widths = {}

                for i, header in enumerate(headers):
                    cell = WriteOnlyCell(sheet, value=header)
                    cell.style = head_style
                    headers_data.append(cell)
                    column_widths[i] = max(len(header), 20)

                sheet.append(headers_data)

                export_data = request.env['compute.product.report'].search_read(domain_report)
                map = {
                    'fqR7y7774': '交换产品',
                    '2nqbGT8wc': '无线产品',
                    'g0vu14dyO': '增值产品',
                    '1F7fCjy4W': '实验室产品',
                    '9j7W7ewao': '云产品',
                    '5rguxPdg3': '服务器',
                    'nbsAYOeuT': 'PC',
                    'GUf1QEdn1': '鲲泰存储产品'
                }
                exceptional_services_map = {'0': '否', '1': '是'}
                for vo in export_data:
                    cell_data = [
                        vo.get('name') or None,
                        vo.get('create_time') or None,
                        vo.get('hjdh') or None,
                        vo.get('gdzt') or None,
                        vo.get('gzjwlh') or None,
                        vo.get('bjmc') or None,
                        vo.get('bjwlh') or None,
                        vo.get('bjsn') or None,
                        vo.get('bjpjsj') or None,
                        vo.get('bjqssj') or None,
                        vo.get('pjfs') or None,
                        vo.get('sfcs') or None,
                        vo.get('pjfy') or None,
                        vo.get('bjckd') or None,
                        exceptional_services_map.get(vo.get('exceptional_services'), None),
                        vo.get('description') or None,
                        vo.get('fhjlx') or None,
                        vo.get('fhjwlh') or None,
                        vo.get('gzjsn') or None,
                        vo.get('jjfhkd') or None,
                        vo.get('jjsjsj') or None,
                        vo.get('gzjjjcssj') or None,
                        vo.get('gzxxsc') or None,
                        vo.get('csjl') or None,
                        vo.get('fcclwcsj') or None,
                        vo.get('gys') or None,
                        vo.get('fckd') or None,
                        vo.get('fcsj') or None,
                        vo.get('tat') or 0,
                        vo.get('xfjfhkd') or None,
                        vo.get('xfjsjsj') or None,
                        vo.get('xfjwlh') or None,
                        vo.get('xfjsn') or None,
                        vo.get('xfjrksj') or None,
                        map.get(vo.get('field_7v131__c'), None),
                        vo.get('field_Ak0t8__c') or None,
                        vo.get('field_rV3o1__c') or None,
                        vo.get('field_131ea__c') or None,
                        vo.get('deliver_time') or None,
                        vo.get('field_G59Xd__c') or None,
                        vo.get('field_ga1xx__c') or None,
                        vo.get('field_wWIl1__c') or None,
                        vo.get('field_7gu26__c') or None,
                        vo.get('fzr') or None,
                        vo.get('jjfhdjr') or None,
                        vo.get('bz') or None,
                        vo.get('wxdh') or None,
                        vo.get('csdh') or None,
                        vo.get('fcdh') or None,
                        vo.get('tszt') or None,
                        vo.get('hand_method') or None,
                        vo.get('work_days') or 0,
                        vo.get('stock_location') or None,
                        vo.get('bundling_number') or None
                    ]
                    for i, cell in enumerate(cell_data):
                        if cell:
                            column_widths[i] = max(column_widths[i], len(str(cell)))
                    sheet.append(cell_data)

                # 调整列宽, 设置特定列的宽度更大
                for i, width in column_widths.items():
                    col_letter = get_column_letter(i + 1)
                    if headers[i] in ['报修时间', '备件派件时间', '备件签收时间', '旧件收件时间', '故障件交接测试时间',
                                      '复测处理完成时间', '返厂时间', '修复件收件时间', '修复件入库时间', '服务开始时间']:
                        sheet.column_dimensions[col_letter].width = 30  # 设置与时间相关的列宽度为30
                    else:
                        sheet.column_dimensions[col_letter].width = width

                with io.BytesIO() as fp:
                    workbook.save(fp)
                    fp.seek(0)
                    response = fp.read()
                return http.request.make_response(response, headers=[('Content-Disposition', content_disposition(title + '.xlsx')), ('Content-Type', 'application/vnd.ms-excel')])
            else:
                return AjaxResult.error(code='500', msg='请勾选要导出的记录', data=[])
        except Exception as e:
            return AjaxResult.error(code='500', msg=str(e), data=[])

    @http.route('/default_data/import', type='http', auth='user')
    def default_data_import(self, file):
        try:
            # 解析excel
            if file.filename.split(".")[-1] not in ['xlsx']:
                return AjaxResult.error(msg=f'导入失败：文件格式错误').str()
            work_book = load_workbook(file, data_only=True)
            sheet = work_book.active
            excel_data = list(sheet.values)[1:]
            if not excel_data:
                return AjaxResult.error(msg=f'导入失败：文件内容为空，请检查导入文件').str()
            if len(excel_data[0]) != 4:
                return AjaxResult.error(msg=f'导入失败：文件模板不正确，请检查导入文件').str()
            sql = f'''INSERT INTO default_data (
                            sap_no,
                            material_code,
                            material_desc,
                            number,
                            create_uid,
                            create_date
                        )VALUES ({','.join(['%s'] * 6)}) RETURNING id'''
            for index, data in enumerate(excel_data, start=2):  # start from the second row
                try:
                    if not data[0]:
                        request.env.cr.rollback()
                        return AjaxResult.error(
                            msg=f'导入失败：第 {index} 行，原因：原料号为空').str()
                    request.env.cr.execute(sql, tuple([
                        data[0] if data[0] else None,
                        data[1] if data[1] else None,
                        data[2] if data[2] else None,
                        data[3] if data[3] else None,
                        request.env.uid,
                        AsIs("(now() at time zone 'UTC')")
                    ]))
                except Exception as e:
                    request.env.cr.rollback()
                    return AjaxResult.error(msg=f'导入失败：第 {index} 行,请检查导入文件').str()
            request.env.cr.commit()
        except Exception as e:
            logging.error('导入失败：原因：%s' % (str(e),))
            request.env.cr.rollback()
            return AjaxResult.error(msg='导入失败').str()
        return AjaxResult.success(msg='导入成功').str()

    # BOM组件部件名称与供应商名录导入
    @http.route('/default_type_data/import', type='http', auth='user')
    def default_type_data_import(self, file):
        try:
            # 解析excel
            if file.filename.split(".")[-1] not in ['xlsx']:
                return AjaxResult.error(msg=f'导入失败：文件格式错误').str()
            work_book = load_workbook(file, data_only=True)
            sheet = work_book.active
            excel_data = list(sheet.values)[1:]
            if not excel_data:
                return AjaxResult.error(msg=f'导入失败：文件内容为空，请检查导入文件').str()
            if len(excel_data[0]) != 4:
                return AjaxResult.error(msg=f'导入失败：文件模板不正确，请检查导入文件').str()
            sql = f'''INSERT INTO default_type_data (
                            sap_no,
                            material_desc,
                            material_name,
                            supplier,
                            create_uid,
                            create_date
                        )VALUES ({','.join(['%s'] * 6)}) RETURNING id'''
            for index, data in enumerate(excel_data, start=2):  # start from the second row
                try:
                    if not data[0]:
                        request.env.cr.rollback()
                        return AjaxResult.error(
                            msg=f'导入失败：第 {index} 行，原因：原料号为空').str()
                    request.env.cr.execute(sql, tuple([
                        data[0] if data[0] else None,
                        data[1] if data[1] else None,
                        data[2] if data[2] else None,
                        data[3] if data[3] else None,
                        request.env.uid,
                        AsIs("(now() at time zone 'UTC')")
                    ]))
                except Exception as e:
                    request.env.cr.rollback()
                    return AjaxResult.error(msg=f'导入失败：第 {index} 行,请检查导入文件').str()
            request.env.cr.commit()
        except Exception as e:
            logging.error('导入失败：原因：%s' % (str(e),))
            request.env.cr.rollback()
            return AjaxResult.error(msg='导入失败').str()
        return AjaxResult.success(msg='导入成功').str()


    @http.route('/default_rate_data/import', type='http', auth='user')
    def default_rate_data_import(self, file):
        try:
            # 解析excel
            if file.filename.split(".")[-1] not in ['xlsx']:
                return AjaxResult.error(msg=f'导入失败：文件格式错误').str()
            work_book = load_workbook(file, data_only=True)
            sheet = work_book.active
            excel_data = list(sheet.values)[1:]
            if not excel_data:
                return AjaxResult.error(msg=f'导入失败：文件内容为空，请检查导入文件').str()
            if len(excel_data[0]) != 2:
                return AjaxResult.error(msg=f'导入失败：文件模板不正确，请检查导入文件').str()
            sql = f'''INSERT INTO default_rate_data (
                            material_name,
                            rate,
                            create_uid,
                            create_date
                        )VALUES ({','.join(['%s'] * 4)}) RETURNING id'''
            for index, data in enumerate(excel_data, start=2):  # start from the second row
                try:
                    if not data[0]:
                        request.env.cr.rollback()
                        return AjaxResult.error(
                            msg=f'导入失败：第 {index} 行，原因：原料号为空').str()
                    request.env.cr.execute(sql, tuple([
                        data[0] if data[0] else None,
                        "{:.2f}%".format(data[1] * 100) if data[1] is not None else None,
                        request.env.uid,
                        AsIs("(now() at time zone 'UTC')")
                    ]))
                except Exception as e:
                    request.env.cr.rollback()
                    return AjaxResult.error(msg=f'导入失败：第 {index} 行,请检查导入文件').str()
            request.env.cr.commit()
        except Exception as e:
            logging.error('导入失败：原因：%s' % (str(e),))
            request.env.cr.rollback()
            return AjaxResult.error(msg='导入失败').str()
        return AjaxResult.success(msg='导入成功').str()

    @http.route('/material_sales_volume/get_sum_count', type='json', auth='user')
    def get_count(self, domain, flag):
        return request.env['material.sales.volume'].get_sum_count(domain, flag)



    @http.route('/average_transfer_price/import', type='http', auth='user')
    def average_transfer_price_import(self, file):
        try:
            # 解析excel
            if file.filename.split(".")[-1] not in ['xlsx']:
                return AjaxResult.error(msg=f'导入失败：文件格式错误').str()
            work_book = load_workbook(file, data_only=True)
            sheet = work_book.active
            excel_data = list(sheet.values)[1:]
            if not excel_data:
                return AjaxResult.error(msg=f'导入失败：文件内容为空，请检查导入文件').str()
            if len(excel_data[0]) != 3:
                return AjaxResult.error(msg=f'导入失败：文件模板不正确，请检查导入文件').str()
            sql = f'''INSERT INTO average_transfer_price (
                            material_code,
                            material_desc,
                            price,
                            create_uid,
                            create_date
                        )VALUES ({','.join(['%s'] * 5)}) RETURNING id'''
            for index, data in enumerate(excel_data, start=2):  # start from the second row
                try:
                    if not data[0]:
                        request.env.cr.rollback()
                        return AjaxResult.error(
                            msg=f'导入失败：第 {index} 行，原因：原料号为空').str()
                    request.env.cr.execute(sql, tuple([
                        data[0] if data[0] else None,
                        data[1] if data[1] else None,
                        data[2] if data[2] else None,
                        request.env.uid,
                        AsIs("(now() at time zone 'UTC')")
                    ]))
                except Exception as e:
                    request.env.cr.rollback()
                    return AjaxResult.error(msg=f'导入失败：第 {index} 行,请检查导入文件').str()
            request.env.cr.commit()
        except Exception as e:
            logging.error('导入失败：原因：%s' % (str(e),))
            request.env.cr.rollback()
            return AjaxResult.error(msg='导入失败').str()
        return AjaxResult.success(msg='导入成功').str()


    @http.route('/material_manage/import', type='http', auth='user')
    def material_manage_import(self, file):
        try:
            # 解析excel
            if file.filename.split(".")[-1] not in ['xlsx']:
                return AjaxResult.error(msg=f'导入失败：文件格式错误').str()
            work_book = load_workbook(file, data_only=True)
            sheet = work_book.active
            excel_data = list(sheet.values)[1:]
            if not excel_data:
                return AjaxResult.error(msg=f'导入失败：文件内容为空，请检查导入文件').str()
            if len(excel_data[0]) != 3:
                return AjaxResult.error(msg=f'导入失败：文件模板不正确，请检查导入文件').str()
            sql = f'''INSERT INTO material_manage (
                            material_code_69,
                            material_code_302,
                            material_desc,
                            create_uid,
                            create_date
                        )VALUES ({','.join(['%s'] * 5)}) RETURNING id'''
            for index, data in enumerate(excel_data, start=2):  # start from the second row
                try:
                    data = list(data)
                    if not data[0] or data[0] == '#N/A':
                        data[0] = '-'
                    excel_data[index - 2] = tuple(data)
                    request.env.cr.execute(sql, tuple([
                        data[0] if data[0] else None,
                        data[1] if data[1] else None,
                        data[2] if data[2] else None,
                        request.env.uid,
                        AsIs("(now() at time zone 'UTC')")
                    ]))
                except Exception as e:
                    request.env.cr.rollback()
                    return AjaxResult.error(msg=f'导入失败：第 {index} 行,请检查导入文件').str()
            request.env.cr.commit()
        except Exception as e:
            logging.error('导入失败：原因：%s' % (str(e),))
            request.env.cr.rollback()
            return AjaxResult.error(msg='导入失败').str()
        return AjaxResult.success(msg='导入成功').str()


    @http.route('/service_cost/export', type='http', auth='public')
    def service_cost_export(self, domain):
        try:
            workbook = Workbook(write_only=True)
            domain = json.loads(domain)
            title = '服务器备件服务成本基础数据'
            sheet = workbook.create_sheet(index=0, title=title)
            headers = ['机型', '部件名称', '部件占每台整机数', '69料号', '96料号', '物料号', '中文描述', '用量', '占比/台', '部件成本价(未税)', '备件加权价(未税价)', '加权后价格(未税)']
            thin = Side(border_style="thin")
            font = Font(name=u"微软雅黑", size=11)
            fill = PatternFill(fill_type='solid', fgColor="C0C0C0")
            border = Border(top=thin, left=thin, right=thin, bottom=thin)
            alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
            head_style = NamedStyle(name="head_style", font=font, border=border, alignment=alignment, fill=fill)
            headers_data = []
            for i, header in enumerate(headers):
                headers_data.append(WriteOnlyCell(sheet, value=header))
                sheet.column_dimensions[get_column_letter(i + 1)].width = 20
            for cell in headers_data:
                cell.style = head_style
            sheet.append(headers_data)
            export_data = request.env['service.cost'].search_read(domain)
            for vo in export_data:
                cell_data = [
                    vo.get('type') or None,
                    vo.get('material_name') or None,
                    vo.get('avg_num') or 0,
                    vo.get('material_code_69') or None,
                    vo.get('material_code_96') or None,
                    vo.get('material_code') or None,
                    vo.get('material_desc') or None,
                    vo.get('use_num') or 0,
                    vo.get('proportion') or None,
                    vo.get('price') or 0,
                    vo.get('material_price') or 0,
                    vo.get('sum_price') or 0,
                ]
                sheet.append(cell_data)
            with io.BytesIO() as fp:
                workbook.save(fp)
                fp.seek(0)
                response = fp.read()

            return http.request.make_response(response,
                                              headers=[
                                                  ('Content-Disposition', content_disposition(title + '.xlsx')),
                                                  ('Content-Type', 'application/vnd.ms-excel')])
        except Exception as e:
            logging.error('导出失败：原因：%s' % (str(e),))
            return AjaxResult.error(msg='导出失败').str()

    @http.route('/service_cost/refresh_data', type='json', auth='user')
    def service_cost_refresh_data(self, searchParams):
        try:
            request.env['service.cost'].get_data(searchParams)
            return {"code": 200, "message": "查询成功", "data": []}
        except Exception as e:
            logging.error('刷新失败：原因：%s' % (str(e),))
            return {"code": 500, "message": f'查询失败： {str(e)}', "data": []}

    @http.route('/supply_defect_rate/refresh_data', type='json', auth='user')
    def supply_defect_rate_refresh_data(self, flag):
        try:
            request.env['supply.defect.rate'].refresh_data()
            return {"code": 200, "msg": "刷新成功", "data": []}
        except Exception as e:
            logging.error('刷新失败：原因：%s' % (str(e),))
            return {"code": 500, "msg": '刷新失败：%s' % str(e), "data": []}

    # 逐年在保不良率 - 刷新中间表数据（预计算全部12种组合）
    @http.route('/warranty_defect_rate/refresh_data', type='json', auth='user')
    def warranty_defect_rate_refresh_data(self, **kwargs):
        try:
            request.env['warranty.defect.rate'].refresh_data()
            return {"code": 200, "msg": "刷新成功", "data": []}
        except Exception as e:
            logging.error('刷新失败：原因：%s' % (str(e),))
            return {"code": 500, "msg": '刷新失败：%s' % str(e), "data": []}

    # 逐年在保不良率 - 导出Excel
    @http.route('/warranty_defect_rate/export', type='http', auth='user')
    def warranty_defect_rate_export(self, domain, year_mode, category_mode, ids=None):
        try:
            if ids:
                ids = [int(item) for item in ids.split(',')]
                domain = AND([json.loads(domain), [('id', 'in', ids)]])
            else:
                domain = json.loads(domain)
            response = request.env['warranty.defect.rate'].excel_export(domain, year_mode, category_mode)
            return response
        except Exception as e:
            logging.error('导出失败：原因：%s' % (str(e),))
            return AjaxResult.error(code='500', msg=str(e), data=[]).str()

    # 今年内存不良率 - 刷新中间表数据（预计算全部4种组合）
    @http.route('/memory_defect_rate/refresh_data', type='json', auth='user')
    def memory_defect_rate_refresh_data(self, **kwargs):
        try:
            request.env['memory.defect.rate'].refresh_data()
            return {"code": 200, "msg": "刷新成功", "data": []}
        except Exception as e:
            logging.error('刷新失败：原因：%s' % (str(e),))
            return {"code": 500, "msg": '刷新失败：%s' % str(e), "data": []}

    # 今年内存不良率 - 导出Excel
    @http.route('/memory_defect_rate/export', type='http', auth='user')
    def memory_defect_rate_export(self, domain, memory_type, category_mode, memory_year=None, ids=None):
        try:
            if ids:
                ids = [int(item) for item in ids.split(',')]
                domain = AND([json.loads(domain), [('id', 'in', ids)]])
            else:
                domain = json.loads(domain)
            response = request.env['memory.defect.rate'].excel_export(domain, memory_type, category_mode, memory_year)
            return response
        except Exception as e:
            logging.error('导出失败：原因：%s' % (str(e),))
            return AjaxResult.error(code='500', msg=str(e), data=[]).str()

    # 滚动12月不良率 - 刷新中间表数据（预计算全部12种组合）
    @http.route('/rolling_defect_rate/refresh_data', type='json', auth='user')
    def rolling_defect_rate_refresh_data(self, **kwargs):
        try:
            request.env['rolling.defect.rate'].refresh_data()
            return {"code": 200, "msg": "刷新成功", "data": []}
        except Exception as e:
            logging.error('刷新失败：原因：%s' % (str(e),))
            return {"code": 500, "msg": '刷新失败：%s' % str(e), "data": []}

    # 滚动12月不良率 - 导出Excel
    @http.route('/rolling_defect_rate/export', type='http', auth='user')
    def rolling_defect_rate_export(self, domain, year_range, category_mode, ids=None):
        try:
            if ids:
                ids = [int(item) for item in ids.split(',')]
                domain = AND([json.loads(domain), [('id', 'in', ids)]])
            else:
                domain = json.loads(domain)
            response = request.env['rolling.defect.rate'].excel_export(domain, year_range, category_mode)
            return response
        except Exception as e:
            logging.error('导出失败：原因：%s' % (str(e),))
            return AjaxResult.error(code='500', msg=str(e), data=[]).str()



    @http.route('/hw_defect_rate/export', type='http', auth='user')
    def hw_defect_rate_export(self, domain, context, ids):
        try:
            domain = json.loads(domain)
            workbook = Workbook(write_only=True)
            context = json.loads(context)
            title = '华为故障返还率'
            sheet = workbook.create_sheet(index=0, title=title)
            # now_year = int(datetime.datetime.now().year)
            headers = ['产品类别', '1-6个月返修量', '1-6个月不良', '7-18个月返修量', '7-18个月不良', '19个月以上返修量', '19个月以上不良',
                       '1年返修量', '1年不良', '2年返修量', '2年不良', '3年返修量', '3年不良', '销量开始日期', '销量截止日期']
            thin = Side(border_style="thin")
            font = Font(name=u"微软雅黑", size=11)
            fill = PatternFill(fill_type='solid', fgColor="C0C0C0")
            border = Border(top=thin, left=thin, right=thin, bottom=thin)
            alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
            head_style = NamedStyle(name="head_style", font=font, border=border, alignment=alignment, fill=fill)
            headers_data = []
            for i, header in enumerate(headers):
                headers_data.append(WriteOnlyCell(sheet, value=header))
                sheet.column_dimensions[get_column_letter(i + 1)].width = 20
            for cell in headers_data:
                cell.style = head_style
            sheet.append(headers_data)
            export_data = request.env['base.defect.rate'].with_context(context).web_search_read(domain, limit=1000)
            if ids:
                ids = [int(item) for item in ids.split(',')]
                records = self.find_records_by_ids(export_data.get('records', []), ids)
            else:
                records = export_data.get('records', [])
            for vo in records:
                cell_data = [vo.get('prod_type') or None,
                             vo.get('one_six_month_repair_num') or 0.00,
                             vo.get('one_six_month_repair_rate') or None,
                             vo.get('seven_eighteen_month_repair_num') or 0.00,
                             vo.get('seven_eighteen_month_repair_rate') or None,
                             vo.get('nineteen_more_month_repair_num') or 0.00,
                             vo.get('nineteen_more_month_repair_rate') or None,
                             vo.get('one_year_repair_num_new') or 0.00,
                             vo.get('one_year_repair_rate_new') or None,
                             vo.get('two_year_repair_num_new') or 0.00,
                             vo.get('two_year_repair_rate_new') or None,
                             vo.get('three_year_repair_num_new') or 0.00,
                             vo.get('three_year_repair_rate_new') or None,
                             context.get('searchParams').get('start_time'),
                             context.get('searchParams').get('end_time'),
                             ]
                sheet.append(cell_data)
            with io.BytesIO() as fp:
                workbook.save(fp)
                fp.seek(0)
                response = fp.read()

            return http.request.make_response(response,
                                              headers=[('Content-Disposition', content_disposition(title + '.xlsx')),
                                                       ('Content-Type', 'application/vnd.ms-excel')])
        except Exception as e:
            return AjaxResult.error().str()

    @http.route('/hw_defect_rate/select_export', type='http', auth='user')
    def hw_defect_select_export(self, domain, context, ids, select_flag):
        """
            prod_type: 需要导出的产品类别
            select_flag: 导出什么时间段的标识
        """
        try:
            ids = json.loads(ids)
            domain = json.loads(domain)
            context = json.loads(context)

            workbook = Workbook(write_only=True)
            title = '部件故障返还率_导出明细'
            sheet = workbook.create_sheet(index=0, title=title)
            headers = [
                'CRM工单号', '报修时间', '换件单号', '工单状态', '报修物料号', '备件名称', '备件物料号', '返回件类型', '返回件物料号', '备件SN',
                '备件派件时间', '备件签收时间', '派件方式', '是否超时', '派件费用', '备件出库地', '故障现象（客户报）',
                '返回件SN', '旧件返回快递', '旧件收件时间', '故障件交接测试时间', '故障现象（实测）', '测试结论',
                '复测处理完成时间', '供应商', '返厂快递', '返厂时间', 'TAT', '修复件返回快递', '修复件收件时间',
                '修复件物料号', '修复件SN', '修复件入库时间', '类别', '机型', 'SLA', '服务开始时间', '产品交付时间',
                '整机SN', '项目名称', 'CRM立项编号', '客户信息', '负责人', '旧件返回对接人', '备注', '维修单号',
                '特殊状态', '处理方式', '产品使用天数', '服务器类型'
            ]
            thin = Side(border_style="thin")
            font = Font(name=u"微软雅黑", size=11)
            fill = PatternFill(fill_type='solid', fgColor="C0C0C0")
            border = Border(top=thin, left=thin, right=thin, bottom=thin)
            alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
            head_style = NamedStyle(name="head_style", font=font, border=border, alignment=alignment, fill=fill)
            headers_data = []
            column_widths = {}

            for i, header in enumerate(headers):
                cell = WriteOnlyCell(sheet, value=header)
                cell.style = head_style
                headers_data.append(cell)
                # 初始宽度为header的长度和20的较大值
                column_widths[i] = max(len(header), 20)
            sheet.append(headers_data)

            export_data = request.env['base.defect.rate'].with_context(context).web_search_read(domain, limit=1000)
            prod_type = tuple()
            if ids:
                records = self.find_records_by_ids(export_data.get('records', []), ids)
                prod_type = tuple(rec.get('prod_type') for rec in records)

            record_data = request.env['hw.defect.repair.rate'].with_context(context).export_detail_data(prod_type, select_flag)
            map = {
                'fqR7y7774': '交换产品',
                '2nqbGT8wc': '无线产品',
                'g0vu14dyO': '增值产品',
                '1F7fCjy4W': '实验室产品',
                '9j7W7ewao': '云产品',
                '5rguxPdg3': '服务器',
                'nbsAYOeuT': 'PC',
                'GUf1QEdn1': '鲲泰存储产品'
            }

            for vo in record_data:
                cell_data = [
                    vo.get('name') or None,
                    vo.get('create_time') or None,
                    vo.get('hjdh') or None,
                    vo.get('gdzt') or None,
                    vo.get('gzjwlh') or None,
                    vo.get('bjmc') or None,
                    vo.get('bjwlh') or None,
                    vo.get('fhjlx') or None,
                    vo.get('fhjwlh') or None,
                    vo.get('bjsn') or None,
                    vo.get('bjpjsj') or None,
                    vo.get('bjqssj') or None,
                    vo.get('pjfs') or None,
                    vo.get('sfcs') or None,
                    vo.get('pjfy') or None,
                    vo.get('bjckd') or None,
                    vo.get('description') or None,
                    vo.get('gzjsn') or None,
                    vo.get('jjfhkd') or None,
                    vo.get('jjsjsj') or None,
                    vo.get('gzjjjcssj') or None,
                    vo.get('gzxxsc') or None,
                    vo.get('csjl') or None,
                    vo.get('fcclwcsj') or None,
                    vo.get('gys') or None,
                    vo.get('fckd') or None,
                    vo.get('fcsj') or None,
                    vo.get('tat') or 0,
                    vo.get('xfjfhkd') or None,
                    vo.get('xfjsjsj') or None,
                    vo.get('xfjwlh') or None,
                    vo.get('xfjsn') or None,
                    vo.get('xfjrksj') or None,
                    map.get(vo.get('field_7v131__c'), None),
                    vo.get('field_Ak0t8__c') or None,
                    vo.get('field_rV3o1__c') or None,
                    vo.get('field_131ea__c') or None,
                    vo.get('deliver_time') or None,
                    vo.get('field_G59Xd__c') or None,
                    vo.get('field_ga1xx__c') or None,
                    vo.get('field_wWIl1__c') or None,
                    vo.get('field_7gu26__c') or None,
                    vo.get('fzr') or None,
                    vo.get('jjfhdjr') or None,
                    vo.get('bz') or None,
                    vo.get('wxdh') or None,
                    vo.get('tszt') or None,
                    vo.get('hand_method') or None,
                    vo.get('work_days') or 0,
                    vo.get('model_type') or None
                ]
                for i, cell in enumerate(cell_data):
                    if cell:
                        column_widths[i] = max(column_widths[i], len(str(cell)))
                sheet.append(cell_data)

            # 调整列宽, 设置特定列的宽度更大
            for i, width in column_widths.items():
                col_letter = get_column_letter(i + 1)
                if headers[i] in ['报修时间', '备件派件时间', '备件签收时间', '旧件收件时间', '故障件交接测试时间',
                                  '复测处理完成时间', '返厂时间', '修复件收件时间', '修复件入库时间', '服务开始时间']:
                    sheet.column_dimensions[col_letter].width = 30  # 设置与时间相关的列宽度为30
                else:
                    sheet.column_dimensions[col_letter].width = width

            with io.BytesIO() as fp:
                workbook.save(fp)
                fp.seek(0)
                response = fp.read()

            return http.request.make_response(response, headers=[
                ('Content-Disposition', content_disposition(title + '.xlsx')),
                ('Content-Type', 'application/vnd.ms-excel')])
        except Exception as e:
            logging.error('导出失败：原因：%s' % (str(e),))
            return AjaxResult.error(msg='导出失败').str()


    # BOM组件部件名称与供应商名录导出
    @http.route('/default_type_data/export', type='http', auth='user')
    def default_type_data_export(self, domain, ids):
        try:
            if ids:
                ids = [int(item) for item in ids.split(',')]
                domain = AND([json.loads(domain), [('id', 'in', ids)]])
            else:
                domain = json.loads(domain)
            workbook = Workbook(write_only=True)
            title = 'BOM组件部件名称与供应商名录'
            sheet = workbook.create_sheet(index=0, title=title)
            # now_year = int(datetime.datetime.now().year)
            headers = ['物料号', '物料描述', '部件名称', '供应商']
            thin = Side(border_style="thin")
            font = Font(name=u"微软雅黑", size=11)
            fill = PatternFill(fill_type='solid', fgColor="C0C0C0")
            border = Border(top=thin, left=thin, right=thin, bottom=thin)
            alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
            head_style = NamedStyle(name="head_style", font=font, border=border, alignment=alignment, fill=fill)
            headers_data = []
            for i, header in enumerate(headers):
                headers_data.append(WriteOnlyCell(sheet, value=header))
                sheet.column_dimensions[get_column_letter(i + 1)].width = 20
            for cell in headers_data:
                cell.style = head_style
            sheet.append(headers_data)
            export_data = request.env['default.type.data'].search_read(domain)
            records = export_data
            for vo in records:
                cell_data = [vo.get('sap_no') or None,
                             vo.get('material_desc') or None,
                             vo.get('material_name') or None,
                             vo.get('supplier') or None,
                             ]
                sheet.append(cell_data)
            with io.BytesIO() as fp:
                workbook.save(fp)
                fp.seek(0)
                response = fp.read()

            return http.request.make_response(response,
                                              headers=[('Content-Disposition', content_disposition(title + '.xlsx')),
                                                       ('Content-Type', 'application/vnd.ms-excel')])
        except Exception as e:
            return AjaxResult.error().str()

    @http.route('/default_data/export', type='http', auth='user')
    def default_data_export(self, domain, ids):
        try:
            if ids:
                ids = [int(item) for item in ids.split(',')]
                domain = AND([json.loads(domain), [('id', 'in', ids)]])
            else:
                domain = json.loads(domain)
            workbook = Workbook(write_only=True)
            title = '304-306-309拆解'
            sheet = workbook.create_sheet(index=0, title=title)
            # now_year = int(datetime.datetime.now().year)
            headers = ['原料号', '物料号', '物料描述', '数量']
            thin = Side(border_style="thin")
            font = Font(name=u"微软雅黑", size=11)
            fill = PatternFill(fill_type='solid', fgColor="C0C0C0")
            border = Border(top=thin, left=thin, right=thin, bottom=thin)
            alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
            head_style = NamedStyle(name="head_style", font=font, border=border, alignment=alignment, fill=fill)
            headers_data = []
            for i, header in enumerate(headers):
                headers_data.append(WriteOnlyCell(sheet, value=header))
                sheet.column_dimensions[get_column_letter(i + 1)].width = 20
            for cell in headers_data:
                cell.style = head_style
            sheet.append(headers_data)
            export_data = request.env['default.data'].search_read(domain)
            records = export_data
            for vo in records:
                cell_data = [vo.get('sap_no') or None,
                             vo.get('material_code') or None,
                             vo.get('material_desc') or None,
                             vo.get('number') or None,
                             ]
                sheet.append(cell_data)
            with io.BytesIO() as fp:
                workbook.save(fp)
                fp.seek(0)
                response = fp.read()

            return http.request.make_response(response,
                                              headers=[('Content-Disposition', content_disposition(title + '.xlsx')),
                                                       ('Content-Type', 'application/vnd.ms-excel')])
        except Exception as e:
            return AjaxResult.error().str()

    @http.route('/complete_defect_rate/export', type='http', auth='user')
    def complete_defect_rate_export(self, model, start_time):
        try:
            # 从上下文获取导出标志
            flag = json.loads(model)
            if not flag:
                flag = ['鲲鹏服务器', '昇腾服务器']
            if "鲲鹏/昇腾服务器" in flag:
                flag = ['鲲鹏服务器', '昇腾服务器']
            flag_str = ', '.join(f"{x}" for x in flag)

            workbook = Workbook(write_only=True)
            title = f'整机故障返还率-{flag_str}'
            sheet = workbook.create_sheet(index=0, title=title)
            headers = [
                'CRM工单号', '报修时间', '换件单号', '工单状态', '报修物料号', '备件名称', '备件物料号', '备件SN',
                '备件派件时间', '备件签收时间', '派件方式', '是否超时', '派件费用', '备件出库地', '故障现象（客户报）',
                '返回件类型', '返回件物料号',
                '返回件SN', '旧件返回快递', '旧件收件时间', '故障件交接测试时间', '故障现象（实测）', '测试结论',
                '复测处理完成时间', '供应商', '返厂快递', '返厂时间', 'TAT', '修复件返回快递', '修复件收件时间',
                '修复件物料号', '修复件SN', '修复件入库时间', '类别', '机型', 'SLA', '服务开始时间', '产品交付时间',
                '整机SN', '项目名称', 'CRM立项编号', '客户信息', '负责人', '旧件返回对接人', '备注', '维修单号', '特殊状态',
                '处理方式', '产品使用天数', '服务器类型'
            ]
            thin = Side(border_style="thin")
            font = Font(name=u"微软雅黑", size=11)
            fill = PatternFill(fill_type='solid', fgColor="C0C0C0")
            border = Border(top=thin, left=thin, right=thin, bottom=thin)
            alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
            head_style = NamedStyle(name="head_style", font=font, border=border, alignment=alignment, fill=fill)
            headers_data = []
            column_widths = {}

            for i, header in enumerate(headers):
                cell = WriteOnlyCell(sheet, value=header)
                cell.style = head_style
                headers_data.append(cell)
                # 初始宽度为header的长度和20的较大值
                column_widths[i] = max(len(header), 20)

            sheet.append(headers_data)

            record_data = request.env['complete.defect.rate'].export_server_data(flag, start_time)
            map = {
                'fqR7y7774': '交换产品',
                '2nqbGT8wc': '无线产品',
                'g0vu14dyO': '增值产品',
                '1F7fCjy4W': '实验室产品',
                '9j7W7ewao': '云产品',
                '5rguxPdg3': '服务器',
                'nbsAYOeuT': 'PC',
                'GUf1QEdn1': '鲲泰存储产品'
            }

            for vo in record_data:
                cell_data = [
                    vo.get('name') or None,
                    vo.get('create_time') or None,
                    vo.get('hjdh') or None,
                    vo.get('gdzt') or None,
                    vo.get('gzjwlh') or None,
                    vo.get('bjmc') or None,
                    vo.get('bjwlh') or None,
                    vo.get('bjsn') or None,
                    vo.get('bjpjsj') or None,
                    vo.get('bjqssj') or None,
                    vo.get('pjfs') or None,
                    vo.get('sfcs') or None,
                    vo.get('pjfy') or None,
                    vo.get('bjckd') or None,
                    vo.get('description') or None,
                    vo.get('fhjlx') or None,
                    vo.get('fhjwlh') or None,
                    vo.get('gzjsn') or None,
                    vo.get('jjfhkd') or None,
                    vo.get('jjsjsj') or None,
                    vo.get('gzjjjcssj') or None,
                    vo.get('gzxxsc') or None,
                    vo.get('csjl') or None,
                    vo.get('fcclwcsj') or None,
                    vo.get('gys') or None,
                    vo.get('fckd') or None,
                    vo.get('fcsj') or None,
                    vo.get('tat') or 0,
                    vo.get('xfjfhkd') or None,
                    vo.get('xfjsjsj') or None,
                    vo.get('xfjwlh') or None,
                    vo.get('xfjsn') or None,
                    vo.get('xfjrksj') or None,
                    map.get(vo.get('field_7v131__c'), None),
                    vo.get('field_Ak0t8__c') or None,
                    vo.get('field_rV3o1__c') or None,
                    vo.get('field_131ea__c') or None,
                    vo.get('deliver_time') or None,
                    vo.get('field_G59Xd__c') or None,
                    vo.get('field_ga1xx__c') or None,
                    vo.get('field_wWIl1__c') or None,
                    vo.get('field_7gu26__c') or None,
                    vo.get('fzr') or None,
                    vo.get('jjfhdjr') or None,
                    vo.get('bz') or None,
                    vo.get('wxdh') or None,
                    vo.get('tszt') or None,
                    vo.get('hand_method') or None,
                    vo.get('work_days') or 0,
                    vo.get('model_type') or None
                ]
                for i, cell in enumerate(cell_data):
                    if cell:
                        column_widths[i] = max(column_widths[i], len(str(cell)))
                sheet.append(cell_data)

            # 调整列宽, 设置特定列的宽度更大
            for i, width in column_widths.items():
                col_letter = get_column_letter(i + 1)
                if headers[i] in ['报修时间', '备件派件时间', '备件签收时间', '旧件收件时间', '故障件交接测试时间',
                                  '复测处理完成时间', '返厂时间', '修复件收件时间', '修复件入库时间', '服务开始时间']:
                    sheet.column_dimensions[col_letter].width = 30  # 设置与时间相关的列宽度为30
                else:
                    sheet.column_dimensions[col_letter].width = width

            with io.BytesIO() as fp:
                workbook.save(fp)
                fp.seek(0)
                response = fp.read()

            return http.request.make_response(response,
                                              headers=[
                                                  ('Content-Disposition', content_disposition(title + '.xlsx')),
                                                  ('Content-Type', 'application/vnd.ms-excel')])
        except Exception as e:
            logging.error('导出失败：原因：%s' % (str(e),))
            return AjaxResult.error(msg='导出失败').str()