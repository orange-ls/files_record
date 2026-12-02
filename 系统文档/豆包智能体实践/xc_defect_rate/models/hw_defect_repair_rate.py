from collections import defaultdict

from odoo import models, fields, api
from datetime import datetime

class HwDefectRepairRate(models.Model):
    _name = 'hw.defect.repair.rate'
    _description = '部件故障返还率'

    prod_type = fields.Char(string='产品类别')
    sale_amount = fields.Integer(string='销量')
    one_six_month_repair_num = fields.Integer(string='1-6个月返修量')
    one_six_month_repair_rate = fields.Char(string='1-6个月不良')
    seven_eighteen_month_repair_num = fields.Integer(string='7-18个月返修量')
    seven_eighteen_month_repair_rate = fields.Char(string='7-18个月不良')
    nineteen_more_month_repair_num = fields.Integer(string='19个月以上返修量')
    nineteen_more_month_repair_rate = fields.Char(string='19个月以上不良')
    one_year_repair_num_new = fields.Integer(string='1年返修量')
    one_year_repair_rate_new = fields.Char(string='1年不良')
    two_year_repair_num_new = fields.Integer(string='2年返修量')
    two_year_repair_rate_new = fields.Char(string='2年不良')
    three_year_repair_num_new = fields.Integer(string='3年返修量')
    three_year_repair_rate_new = fields.Char(string='3年不良')

    @api.model
    def search_read(self, domain=None, fields=None, offset=0, limit=None, order=None):
        # domain = [('prod_type', '=', self.prod_type)]
        res = self.env['base.defect.rate'].web_search_read(domain, fields, offset, limit, order)
        records = res.get('records', [])
        sql = f'''
        select distinct material_name from default_rate_data
        '''
        self._cr.execute(sql)
        material_names = self._cr.dictfetchall()
        list = [r['material_name'] for r in material_names]
        new_records = []
        for re in records:
            if re.get('prod_type') in list:
                new_records.append(re)
        return new_records


    @api.model
    def fields_get(self, allfields=None, attributes=None):
        remove_fields = ['create_uid', 'create_date', 'write_uid', 'write_date','ID']
        res = super(HwDefectRepairRate, self).fields_get(allfields, attributes)
        for field in res.keys():
            res[field]['sortable'] = False
            if field in remove_fields:
                res[field]['searchable'] = False
        return res

    def export_detail_data(self, prod_type_tuple, select_export):
        # 导出明细数据
        if not prod_type_tuple:
            return []
        searchParams = self.env.context.get('searchParams')
        start_time = searchParams.get('start_time')
        end_time = searchParams.get('end_time')
        # 选择导出对应的使用天数字典
        day_sql_dict = {'1': 'AND COALESCE(EXTRACT(DAY FROM (create_time - deliver_time)), work_days) <= 180',
                        '2': 'AND COALESCE(EXTRACT(DAY FROM (create_time - deliver_time)), work_days) BETWEEN 181 AND 540',
                        '3': 'AND COALESCE(EXTRACT(DAY FROM (create_time - deliver_time)), work_days) > 540',
                        '4': 'AND work_days BETWEEN 0 AND 365',
                        '5': 'AND work_days BETWEEN 0 AND 730',
                        '6': 'AND work_days BETWEEN 0 AND 1095'}
        sql = f'''
            SELECT
                *
            FROM
                compute_product_report
            WHERE
                bjmc in %s AND
                field_131ea__c BETWEEN '{start_time}' AND '{end_time}'
	            AND csjl IN ( '故障件确认故障', '介质保留' )
	            {day_sql_dict.get(select_export, '')}
        '''
        self.env.cr.execute(sql, (prod_type_tuple,))
        data = self.env.cr.dictfetchall()
        return data
