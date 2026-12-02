
from odoo import models, fields, api, http
from xc_addons.xc_common.xc_utils import sap_conn
from odoo.tools.ajax_result import AjaxResult

class ServiceCost(models.Model):
    _name = 'service.cost'
    _description = '服务器备件服务成本基础数据'

    type = fields.Char(string='机型')
    material_name = fields.Char(string='部件名称')
    avg_num = fields.Float(string='部件占每台整机数')
    material_code_69 = fields.Char(string='69料号')
    material_code_96 = fields.Char(string='96料号')
    material_code = fields.Char(string='物料号')
    material_desc = fields.Char(string='中文描述')
    use_num = fields.Float(string='用量')
    proportion = fields.Char(string='占比/台')
    price = fields.Float(string='部件成本价(未税)')
    material_price = fields.Float(string='备件加权价(未税价)')
    sum_price = fields.Float(string='加权后价格(未税)')

    def get_data(self, searchParams):
        try:
            start_time = searchParams.get('kuntai_start_time')
            end_time = searchParams.get('kuntai_end_time')
            if start_time and end_time:
                sql_use_num = f"sum(CASE WHEN msv.kt_ship_date BETWEEN '{start_time}' AND '{end_time}' THEN sales_num ELSE 0 END) use_num,"
                sql_name_num = f"AND msv.kt_ship_date BETWEEN '{start_time}' AND '{end_time}'"
            else:
                sql_use_num = "sum(sales_num) use_num,"
                sql_name_num = ""

            # 获取 机型、部件名称、69料号、96料号、物料号、中文描述、用量
            sql = f'''
                SELECT
                    msv.type,
                    dtd.material_name,
                    NULL avg_num,
                    mm.material_code_69,
                    bpn.bundling_number material_code_96,
                    msv.material_code,
                    msv.material_desc,
                    {sql_use_num}
                    NULL proportion,
                    NULL price,
                    NULL material_price,
                    NULL sum_price
                FROM
                    material_sales_volume msv
                    LEFT JOIN default_type_data dtd ON msv.material_code = dtd.sap_no
                    LEFT JOIN bundling_part_number bpn ON msv.material_code = bpn.material_mode
                    LEFT JOIN material_manage mm ON msv.material_code = mm.material_code_302
                WHERE
                    dtd.material_name in (SELECT material_name FROM default_rate_data)
                    AND type != '/'
                GROUP BY
                    msv.type, dtd.material_name, mm.material_code_69,	bpn.bundling_number, msv.material_code, msv.material_desc
                ORDER BY
                    dtd.material_name
            '''
            self._cr.execute(sql)
            records = self._cr.dictfetchall()

            # 将每个96料号对应的多个物料号做成字典
            material_code_96_dict = {}
            for r in records:
                if r['material_code_96'] in material_code_96_dict:
                    material_code_96_dict[r['material_code_96']].append(r['material_code'])
                else:
                    material_code_96_dict[r['material_code_96']] = [r['material_code']]

            # 从sap获取部件成本价
            material_numbers = []
            for record in records:
                material_numbers.append(record['material_code'])
            sap_data = self.get_price_from_sap(list(material_numbers))
            # 遍历返回的SAP数据，生成物料号到价格的映射
            material_price_map = {}
            if len(sap_data) > 0 and sap_data.get('LIST'):
                for sap in sap_data['LIST']:
                    material_code = self.sap_no_2material_code(sap['MATNR'])
                    material_price_map[material_code] = float(sap['VERPR'])

            # 获取 各部件名称的用量
            sql_material_name_num = f'''
                SELECT 
                    msv.type,
                    dtd.material_name,
                    SUM(sales_num)
                FROM material_sales_volume msv
                LEFT JOIN default_type_data dtd ON msv.material_code = dtd.sap_no
                WHERE
                    dtd.material_name in (SELECT material_name FROM default_rate_data)
                    AND msv.type != '/'
                    {sql_name_num}
                GROUP BY
                    msv.type,dtd.material_name
                ORDER BY
                    msv.type
            '''
            self._cr.execute(sql_material_name_num)
            num_records = self._cr.dictfetchall()
            # 按类型、部件名称分组，计算每个部件的占比
            material_name_num_dict = {(num_rec['type'], num_rec['material_name']): num_rec['sum'] for num_rec in num_records}

            # 处理计算类字段
            for r in records:
                # 1,平均每台数量：主板与机箱(硬盘背板)默认为1
                if r['material_name'] in ['主板', '机箱(硬盘背板)']:
                    r['avg_num'] = 1
                else:
                    main_board_num = material_name_num_dict.get((r['type'], '主板'))
                    avg_num_molecular = material_name_num_dict.get((r['type'], r['material_name']))
                    if main_board_num and avg_num_molecular:
                        r['avg_num'] = round(avg_num_molecular/main_board_num, 2)
                    else:
                        r['avg_num'] = 0

                # 2,占比/台
                sum_num = material_name_num_dict.get((r['type'], r['material_name']))
                if sum_num and r['use_num']:
                    r['proportion'] = '{:.2f}%'.format(r['use_num'] / sum_num * 100)
                else:
                    r['proportion'] = '0'

                # 3,部件成本价(未税)
                sap_material_code = self.sap_no_2material_code(r['material_code'])
                r['price'] = material_price_map.get(sap_material_code)
                if not r['price']:
                    for m_code_96 in material_code_96_dict.get(r['material_code_96']):
                        m_code_96 = self.sap_no_2material_code(m_code_96)
                        r['price'] = material_price_map.get(m_code_96)
                        if r['price']:
                            break

                # 4,备件加权价(未税价)
                if r['price'] and r['proportion']:
                    r['material_price'] = round(float(r['proportion'].replace('%', '')) / 100 * r['price'], 2)
                else:
                    r['price'] = 0
                    r['material_price'] = 0

            # 5,加权后价格(未税)
            name_material_price = {}
            for re in records:
                # 按类型和部件名称分组，计算每个部件的加权价格
                if (re['type'], re['material_name']) in name_material_price:
                    name_material_price[(re['type'], re['material_name'])] += re['material_price']
                else:
                    name_material_price[(re['type'], re['material_name'])] = re['material_price']
            for rec in records:
                # 按类型和部件名称分组，计算每个部件的加权价格
                rec['sum_price'] = name_material_price.get((rec['type'], rec['material_name']))

            # 在插入数据前，先清空原数据
            self.search([]).unlink()

            # 数据入库
            self.create(records)
            self.env.cr.commit()
            return AjaxResult.success(data=records)
        except Exception as e:
            return AjaxResult.error(message=str(e))

    # 在sap中查询部件成本价
    def get_price_from_sap(self, saps):
        app_list = []
        if len(saps) > 0:
            conn = sap_conn()
            for sap in saps:
                app_list.append(dict(MATNR=self.sap_no_2material_code(sap),
                                     WERKS='MH48'))
            records = conn.call('Z_MATERIAL_PRICE_TAX', LIST=app_list)
            conn.close()
            return records
        else:
            return []

    def sap_no_2material_code(self, sap_no):
        """
            将本系统中sap_no转换为18位物料代码
        """
        size = 18
        sap_no = str(sap_no)
        return sap_no.replace('-', '').zfill(size)

    @api.model
    def search_read(self, domain=None, fields=None, offset=0, limit=None, order=None):
        type_flag = self.env.context.get('type_flag')
        if type_flag:
            domain.append(('type', '=', type_flag))
        return super(ServiceCost, self).search_read(domain, fields, offset, limit, order)

