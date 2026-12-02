# -*- coding: utf-8 -*-

from odoo import models, api, fields
from datetime import datetime, timedelta
import logging
import cx_Oracle
from openpyxl import Workbook
from openpyxl.styles import Alignment, Side, Border, PatternFill, Font, NamedStyle
from openpyxl.utils import get_column_letter
from openpyxl.cell import WriteOnlyCell
from odoo.http import content_disposition, request
import io
from odoo import http
import json

_logger = logging.getLogger(__name__)


class NetWorkBadReport(models.Model):
    _name = 'network.bad.report'
    _description = '网络产品不良率报表'

    product_type = fields.Char(string='产品线')
    detail_product_type = fields.Char(string='产品类别')
    detail_equipment_mode = fields.Char(string='设备型号')
    material_code = fields.Char(string='物料号')
    version = fields.Char(string='版本号')
    supplier_info = fields.Char(string='供应商信息')
    supplier_theory_rate = fields.Char(string='供应商理论不良率')
    bad_rate_compared = fields.Char(string='不良对比')
    total_sale_amount = fields.Float(string='总销量')
    return_repair_count_in_one_year = fields.Integer(string='一年内返修量')
    bad_product_in_one_year = fields.Char(string='一年不良')
    return_repair_count_in_two_year = fields.Integer(string='两年内返修量')
    bad_product_in_two_year = fields.Char(string='两年不良')
    return_repair_count_in_three_year = fields.Integer(string='三年内返修量')
    bad_product_in_three_year = fields.Char(string='三年不良')
    return_repair_count_in_four_year = fields.Integer(string='四年内返修量')
    bad_product_in_four_year = fields.Char(string='四年不良')
    return_repair_count_in_five_year = fields.Integer(string='五年内返修量')
    bad_product_in_five_year = fields.Char(string='五年不良')

    @api.model
    def fields_get(self, allfields=None, attributes=None):
        res = super(NetWorkBadReport, self).fields_get(allfields, attributes)
        filter_fields = ['product_type', 'detail_product_type', 'detail_equipment_mode', 'material_code', 'version', 'supplier_info',
                         'supplier_theory_rate', 'bad_rate_compared', 'total_sale_amount',
                         'return_repair_count_in_one_year', 'bad_product_in_one_year',
                         'return_repair_count_in_two_year', 'bad_product_in_two_year',
                         'return_repair_count_in_three_year', 'bad_product_in_three_year',
                         'return_repair_count_in_four_year', 'bad_product_in_four_year',
                         'return_repair_count_in_five_year', 'bad_product_in_five_year']
        for field in res.keys():
            res[field]['sortable'] = False
            res[field]['searchable'] = False
            if field in filter_fields:
                res[field]['searchable'] = True
        return res

    @api.model
    def web_search_read(self, domain=None, fields=None, offset=0, limit=None, order=None):
        res = super(NetWorkBadReport, self).web_search_read(domain, fields, offset, limit, order)
        bad_report_data = self.generate_show_records(domain)
        show_data = []
        if bad_report_data:
            for vo in bad_report_data:
                show_data.append(vars(vo))
        res['length'] = len(show_data)
        res['records'] = show_data[offset: offset + limit]
        return res

    def generate_show_records(self, domain):
        """
        构造不良率报表展示数据
        """
        repair_details = self.env['network.product.report'].sudo().search_read([])
        bad_report_data = self.merge_repair_detail(repair_details)
        bad_report_data = self.bad_report_data_domain(bad_report_data, domain)
        return bad_report_data

    def merge_repair_detail(self, repair_details):
        """
        合并报修明细
        """
        try:
            search_params = self.env.context.get('searchParams')
            start_time_str = search_params.get('start_time')
            end_time_str = search_params.get('end_time')
            format_start_time = int(start_time_str.replace('-', ''))
            bad_report_data = []
            merge_repair_details = {}
            return_repair_count = {'in_one_year': {}, 'in_two_year': {}, 'in_three_year': {}, 'in_four_year': {}, 'in_five_year': {}}
            for repair_detail in repair_details:
                if repair_detail['field_b0fgr__c']:
                    dcn_ship_date = int(datetime.strftime(repair_detail['field_b0fgr__c'], '%Y%m%d'))
                else:
                    continue
                # work_days = (repair_detail.get('get_date') - repair_detail.get('dcn_ship_date')).days
                if repair_detail['hand_method'] != '5':
                    if format_start_time <= dcn_ship_date <= format_start_time + 10000:
                        if return_repair_count.get('in_one_year').get(repair_detail.get('field_Ab5C6__c')) is None:
                            return_repair_count['in_one_year'][repair_detail.get('field_Ab5C6__c')] = 1
                        else:
                            return_repair_count['in_one_year'][repair_detail.get('field_Ab5C6__c')] += 1
                    if format_start_time <= dcn_ship_date <= format_start_time + 10000*2:
                        if return_repair_count.get('in_two_year').get(repair_detail.get('field_Ab5C6__c')) is None:
                            return_repair_count['in_two_year'][repair_detail.get('field_Ab5C6__c')] = 1
                        else:
                            return_repair_count['in_two_year'][repair_detail.get('field_Ab5C6__c')] += 1
                    if format_start_time <= dcn_ship_date <= format_start_time + 10000*3:
                        if return_repair_count.get('in_three_year').get(repair_detail.get('field_Ab5C6__c')) is None:
                            return_repair_count['in_three_year'][repair_detail.get('field_Ab5C6__c')] = 1
                        else:
                            return_repair_count['in_three_year'][repair_detail.get('field_Ab5C6__c')] += 1
                    if format_start_time <= dcn_ship_date <= format_start_time + 10000*4:
                        if return_repair_count.get('in_four_year').get(repair_detail.get('field_Ab5C6__c')) is None:
                            return_repair_count['in_four_year'][repair_detail.get('field_Ab5C6__c')] = 1
                        else:
                            return_repair_count['in_four_year'][repair_detail.get('field_Ab5C6__c')] += 1
                    if format_start_time <= dcn_ship_date <= format_start_time + 10000*5:
                        if return_repair_count.get('in_five_year').get(repair_detail.get('field_Ab5C6__c')) is None:
                            return_repair_count['in_five_year'][repair_detail.get('field_Ab5C6__c')] = 1
                        else:
                            return_repair_count['in_five_year'][repair_detail.get('field_Ab5C6__c')] += 1
                key = '{0}-{1}'.format(repair_detail.get('field_Ab5C6__c').strip(), str(repair_detail.get('version')))
                if not merge_repair_details.get(key):
                    merge_repair_details[key] = {
                        'material_code': repair_detail.get('field_Ab5C6__c').strip().zfill(18),
                        'origin_material_code': repair_detail.get('field_Ab5C6__c'),
                        'version': str(repair_detail.get('version')),
                        'total_sale_amount': 0,
                        'repair_amount': {},
                        'return_repair_count_in_one_year': 0,
                        'bad_product_in_one_year': '0.00%',
                        'return_repair_count_in_two_year': 0,
                        'bad_product_in_two_year': '0.00%',
                        'return_repair_count_in_three_year': 0,
                        'bad_product_in_three_year': '0.00%',
                        'return_repair_count_in_four_year': 0,
                        'bad_product_in_four_year': '0.00%',
                        'return_repair_count_in_five_year': 0,
                        'bad_product_in_five_year': '0.00%',
                        'start_time': start_time_str if start_time_str else '-',
                        'end_time': end_time_str if end_time_str else '-'
                    }
                merge_repair_details[key].update({
                    'supplier_info': repair_detail.get('field_a3Fon__c'),
                    'product_type': repair_detail.get('field_7v131__c'),
                    'detail_product_type': repair_detail.get('prod_type'),
                    'detail_equipment_mode': repair_detail.get('field_Ak0t8__c')
                })
                get_date = str(repair_detail.get('field_bTYH6__c'))
                if not merge_repair_details.get(key).get('repair_amount').get(get_date):
                    merge_repair_details[key]['repair_amount'][get_date] = 0
                merge_repair_details[key]['repair_amount'][get_date] += 1

            # 计算总销量
            # sql = f'''select material_code, sum(sales_num) as sales_nums from material_sales_volume
            #           where kt_ship_date between '{start_time_str}' and '{end_time_str}' and product_type = '网络产品'
            #           group by material_code'''
            sql = f"""
                SELECT
                    config_no as material_code,
                    COUNT(1) AS sales_nums 
                FROM
                    sn_network_pro_info
                WHERE
                    service_start_time BETWEEN '{start_time_str}' and '{end_time_str}'
                GROUP BY
                    config_no
            """
            self.env.cr.execute(sql)
            result = self.env.cr.dictfetchall()
            sales_data = {}
            for r in result:
                sales_data[r['material_code']] = r['sales_nums']
            for key in merge_repair_details.keys():
                filter_key = key.replace('-' + merge_repair_details.get(key).get('version'), '')
                # sql = f"SELECT count(1) AS count FROM sn_network_pro_info WHERE config_no = '{filter_key}' AND purchase_time BETWEEN '{start_time_str}' AND '{end_time_str}' AND del_flag = '0'"
                # self.env.cr.execute(sql)
                # result = self.env.cr.dictfetchall()
                # merge_repair_details[key]['total_sale_amount'] = result[0]['count'] if result[0] else 0
                merge_repair_details[key]['total_sale_amount'] = sales_data.get(filter_key) or 0

                merge_repair_details[key]['return_repair_count_in_one_year'] = return_repair_count['in_one_year'].get(filter_key) or 0
                merge_repair_details[key]['return_repair_count_in_two_year'] = return_repair_count['in_two_year'].get(filter_key) or 0
                merge_repair_details[key]['return_repair_count_in_three_year'] = return_repair_count['in_three_year'].get(filter_key) or 0
                merge_repair_details[key]['return_repair_count_in_four_year'] = return_repair_count['in_four_year'].get(filter_key) or 0
                merge_repair_details[key]['return_repair_count_in_five_year'] = return_repair_count['in_five_year'].get(filter_key) or 0

                merge_repair_details[key]['bad_product_in_one_year'] = '{:.2f}'.format(
                    (merge_repair_details[key]['return_repair_count_in_one_year'] / merge_repair_details[key][
                        'total_sale_amount']) * 100) if merge_repair_details[key]['total_sale_amount'] != 0 else '-'
                merge_repair_details[key]['bad_product_in_two_year'] = '{:.2f}%'.format(
                    (merge_repair_details[key]['return_repair_count_in_two_year'] / merge_repair_details[key][
                        'total_sale_amount']) * 100) if merge_repair_details[key]['total_sale_amount'] != 0 else '-'
                merge_repair_details[key]['bad_product_in_three_year'] = '{:.2f}%'.format(
                    (merge_repair_details[key]['return_repair_count_in_three_year'] / merge_repair_details[key][
                        'total_sale_amount']) * 100) if merge_repair_details[key]['total_sale_amount'] != 0 else '-'
                merge_repair_details[key]['bad_product_in_four_year'] = '{:.2f}%'.format(
                    (merge_repair_details[key]['return_repair_count_in_four_year'] / merge_repair_details[key][
                        'total_sale_amount']) * 100) if merge_repair_details[key]['total_sale_amount'] != 0 else '-'
                merge_repair_details[key]['bad_product_in_five_year'] = '{:.2f}%'.format(
                    (merge_repair_details[key]['return_repair_count_in_five_year'] / merge_repair_details[key][
                        'total_sale_amount']) * 100) if merge_repair_details[key]['total_sale_amount'] != 0 else '-'

                bad_report_data.append(NetWorkBadReportVO(merge_repair_details[key]))

            return bad_report_data
        except Exception as e:
            _logger.error('合并网络产品报修明细出错，原因：{}'.format(str(e)))

    def bad_report_data_domain(self, bad_report_data, domain):
        """
        不良率数据筛选
        """
        filtered_bad_report_data = []
        domain = domain[int((len(domain) - 1) / 2):] if len(domain) > 1 else domain
        if bad_report_data:
            for obj in bad_report_data:
                all_conditions_met = True
                for field, operator, value in domain:
                    if operator == 'ilike':
                        condition_met = value.lower() in str(getattr(obj, field)).lower()
                    elif operator == 'not ilike':
                        condition_met = value.lower() not in str(getattr(obj, field)).lower()
                    elif operator == '=':
                        if value is False:  # 如果值是 False，则表示检查字段未设置
                            condition_met = getattr(obj, field) is None
                        else:
                            condition_met = getattr(obj, field) == value
                    elif operator == '!=':
                        if value is False:  # 如果值是 False，则表示检查字段已设置
                            condition_met = getattr(obj, field) is not None
                        else:
                            condition_met = getattr(obj, field) != value
                    else:
                        raise ValueError("Invalid operator")

                    all_conditions_met = all_conditions_met and condition_met

                if all_conditions_met:
                    filtered_bad_report_data.append(obj)

        # number_fields = ['product_type', 'detail_product_type', 'detail_equipment_mode', 'material_code', 'version', 'supplier_info', 'bad_rate_compared']
        # _, where_clause, where_clause_args = self._where_calc(domain).get_sql()
        # where_str = where_clause % tuple(
        #     map(lambda o: f'{o.strip("%")}' if isinstance(o, str) else o, where_clause_args))
        # where_str = where_str.lower().replace('::text', '').replace('''"network_bad_report".''', '')
        # replaced_fields = set()
        # for dm in domain:
        #     if isinstance(dm, (list, tuple)):
        #         if dm[1] == 'ilike':
        #             where_str = where_str.replace(f' ilike {dm[2].lower()}', f'''.find("{dm[2]}") >= 0''', 1)
        #         elif dm[1] == 'not ilike':
        #             where_str = where_str.replace(f' not ilike {dm[2].lower()}', f'''.find("{dm[2]}") < 0''', 1)
        #         elif dm[1] == '=':
        #             if dm[0] not in number_fields:
        #                 origin_str = f' = {str(dm[2]).lower()}'
        #                 replace_str = f''' == "{dm[2]}"'''
        #             else:
        #                 origin_str = f' = {dm[2]}'
        #                 replace_str = f''' == {dm[2]}'''
        #             where_str = where_str.replace(origin_str, replace_str, 1)
        #         elif dm[1] == '!=':
        #             if dm[0] not in number_fields:
        #                 origin_str = f' != {str(dm[2]).lower()}'
        #                 replace_str = f''' != "{dm[2]}"'''
        #             else:
        #                 origin_str = f' != {dm[2]}'
        #                 replace_str = f''' != {dm[2]}'''
        #             where_str = where_str.replace(origin_str, replace_str, 1)
        #         if dm[0] not in replaced_fields:
        #             where_str = where_str.replace(f'''"{dm[0]}"''',
        #                                           f'''(getattr(o, "{dm[0]}") or ("" if isinstance(getattr(o, "{dm[0]}"), (str,type(None))) else 0))''')
        #             replaced_fields.add(dm[0])
        # if "is not null" in where_str:
        #     where_str = where_str.replace("is not null", '''!= ""''')
        # else:
        #     where_str = where_str.replace("is null", '''== ""''')
        #
        # if domain:
        #     # lambda 参数名称必须为 o
        #     bad_report_data = list(filter(lambda o: eval(where_str), bad_report_data))
        return filtered_bad_report_data

    @api.model
    def excel_export(self, domain):
        """
        导出
        """
        try:
            workbook = Workbook(write_only=True)
            sheet = workbook.create_sheet(index=0, title='网络产品不良率')

            headers = ['产品线', '产品类别', '设备型号', '物料号', '版本号', '供应商信息', '供应商理论不良率', '不良对比', '总销量',
                       '一年内返修量', '一年不良', '两年内返修量', '两年不良', '三年内返修量', '三年不良',
                       '四年内返修量', '四年不良', '五年内返修量', '五年不良', '销量开始日期', '销量截至日期']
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
            export_data = self.generate_show_records(domain)

            for vo in export_data:
                cell_data = [vo.product_type or None, vo.detail_product_type or None, vo.detail_equipment_mode or None, vo.material_code, vo.version, vo.supplier_info or None,
                             vo.supplier_theory_rate, vo.bad_rate_compared, vo.total_sale_amount,
                             vo.return_repair_count_in_one_year, vo.bad_product_in_one_year,
                             vo.return_repair_count_in_two_year, vo.bad_product_in_two_year,
                             vo.return_repair_count_in_three_year, vo.bad_product_in_three_year,
                             vo.return_repair_count_in_four_year, vo.bad_product_in_four_year,
                             vo.return_repair_count_in_five_year, vo.bad_product_in_five_year,
                             vo.start_time, vo.end_time
                             ]
                sheet.append(cell_data)

            with io.BytesIO() as fp:
                workbook.save(fp)
                fp.seek(0)
                response = fp.read()

            return http.request.make_response(response, headers=[
                ('Content-Disposition', content_disposition('网络产品不良率.xlsx')),
                ('Content-Type', 'application/vnd.ms-excel')])
        except Exception as e:
            return json.dumps({"code": "500", "msg": f"导出错误：{str(e)}", "data": []})

    # def get_total_sale_amount_from_sn(self):
    #     # 销量计算逻辑和溯源系统的网络产品存量信息表保持一致
    #     sn_networks = self.env['sn.network.pro.info'].sudo().search(args=[('config_no', '!=', ''), ('del_flag', '=', '0')]).read(['config_no', 'purchase_time'])
    #     material_count = {}
    #     for sn_network in sn_networks:
    #         sn_network['config_no'] = sn_network['config_no'].strip().zfill(18)
    #         day = sn_network['purchase_time'].strftime("%Y-%m-%d").replace('-', '')
    #         if material_count.get(day) is None:
    #             material_count[day] = {}
    #         if material_count.get(day).get(sn_network['config_no']) is None:
    #             material_count[day][sn_network['config_no']] = 0
    #         material_count[day][sn_network['config_no']] += 1
    #     return material_count

class NetWorkBadReportVO:
    """
    用于页面数据展示
    """

    def __init__(self, params):
        self.id = 'beb510be-00c7-4d23-9bd2-45e09ac7a8fc'
        self.product_type = params.get('product_type') or None
        self.detail_product_type = params.get('detail_product_type') or None
        self.detail_equipment_mode = params.get('detail_equipment_mode') or None
        self.material_code = params.get('origin_material_code')
        self.version = params.get('version')
        self.supplier_info = params.get('supplier_info') or None
        self.supplier_theory_rate = '1.00%'
        self.repair_amount = params.get('repair_amount') or 0
        self.total_sale_amount = params.get('total_sale_amount') or 0
        self.return_repair_count_in_one_year = params.get('return_repair_count_in_one_year') or 0
        self.bad_product_in_one_year = params.get('bad_product_in_one_year') or '0.00%'
        self.return_repair_count_in_two_year = params.get('return_repair_count_in_two_year') or 0
        self.bad_product_in_two_year = params.get('bad_product_in_two_year') or '0.00%'
        self.return_repair_count_in_three_year = params.get('return_repair_count_in_three_year') or 0
        self.bad_product_in_three_year = params.get('bad_product_in_three_year') or '0.00%'
        self.return_repair_count_in_four_year = params.get('return_repair_count_in_four_year') or 0
        self.bad_product_in_four_year = params.get('bad_product_in_four_year') or '0.00%'
        self.return_repair_count_in_five_year = params.get('return_repair_count_in_five_year') or 0
        self.bad_product_in_five_year = params.get('bad_product_in_five_year') or '0.00%'
        self.bad_rate_compared = self._compute_bad_rate_compared()
        self.start_time = params.get('start_time') or None
        self.end_time = params.get('end_time') or None
        self.bad_time = params.get('bad_time') or None

    def _compute_bad_rate_compared(self):
        """
        计算不良对比
        """
        if self.bad_product_in_one_year == '-' or self.bad_product_in_one_year == '0.00%':
            return '低'
        else:
            if float(self.bad_product_in_one_year) > 1:
                self.bad_product_in_one_year += '%'
                return '高'
            else:
                self.bad_product_in_one_year += '%'
                return '低'
