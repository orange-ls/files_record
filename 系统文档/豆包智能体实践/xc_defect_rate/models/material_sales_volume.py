# -*- coding: utf-8 -*-
import io
import json
import logging
import os
import uuid

from openpyxl.cell import WriteOnlyCell
from openpyxl.reader.excel import load_workbook
from openpyxl.utils import get_column_letter
from openpyxl.workbook import Workbook

from odoo import models, fields, api
from psycopg2._psycopg import AsIs
# import datetime
from datetime import datetime, date
import openpyxl
from odoo.tools.ajax_result import AjaxResult
from odoo.addons.xc_dos.models.common.network_dos_service import NetworkDosService
from openpyxl.styles import Alignment, Side, Border, PatternFill, Font, NamedStyle, numbers

PRODUCT_TYPE_MAP = {
    '1': '网络产品',
    '2': 'PC',
    '3': '服务器',
    '4': "笔记本产品"
}


class MaterialSalesVolume(models.Model):
    _name = 'material.sales.volume'
    _description = '物料销量表'

    proj_name = fields.Char('项目名称')
    material_code = fields.Char(string='物料号')
    material_desc = fields.Char(string='物料描述')
    sales_num = fields.Integer(string='销售数量')
    kt_ship_date = fields.Date(string='鲲泰出货时间')
    product_type = fields.Char(string='产品类型')
    service_start_time = fields.Date(string='服务开始时间')
    service_end_time = fields.Date(string='服务结束时间')
    type = fields.Char(string='机型')
    material_name = fields.Char(string='部件名称')

    _sql_constraints = [('unique_material_code_kt_ship_date_product_type',
                         'UNIQUE(proj_name, material_code, sales_num, material_desc, kt_ship_date, product_type,type, service_start_time, service_end_time, material_name)', '物料在此出货时间已有销量存在')]



    # @api.model
    # def fields_view_get(self, view_id=None, view_type='tree', toolbar=False, submenu=False):
    #     result = super(MaterialSalesVolume, self).fields_view_get(view_id=view_id, view_type=view_type, toolbar=toolbar,
    #                                                     submenu=submenu)
    #     if view_type == 'tree':
    #         # 根据上下文或其他条件来决定显示的字段
    #         if self._context.get('flag') == 1:
    #             basic_fields = ['proj_name', 'material_code', 'material_desc', 'sales_num', 'kt_ship_date', 'product_type']
    #             result['fields'] = {k: v for k, v in result['fields'].items() if k in basic_fields}
    #         elif self._context.get('flag') == 2:
    #             # 仅显示基本字段
    #             basic_fields = ['material_code', 'material_desc', 'sales_num', 'kt_ship_date', 'type', 'material_name']
    #             result['fields'] = {k: v for k, v in result['fields'].items() if k in basic_fields}
    #     return result

    def sales_volume_import(self, file, type):
        """
        物料销量导入
        """
        if not (file.filename.endswith('.xlsx') or file.filename.endswith('.xls')):
            return AjaxResult.error(msg="解析失败，请检查导入的模板")
        try:
            work_book = openpyxl.load_workbook(file, data_only=True)
            sheet = work_book.worksheets[0]

            # 列判断
            if sheet.max_column != 7:
                return AjaxResult.error(msg="导入失败，请检查模板")

            # 行判断
            if sheet.max_row <= 1:
                return AjaxResult.error(msg="导入失败，无数据")
            # 更新存量309，304数据
            domain1 = ["|", ("material_code", 'ilike', '309-'), ("material_code", "ilike", "304-")]
            history_data = self.env['material.sales.volume'].search(domain1)
            if history_data:
                for his in history_data:
                    sql = f'''
                            select sap_no,material_code,material_desc,number from default_data where sap_no = '{his['material_code']}'
                            '''
                    self.env.cr.execute(sql)
                    records = self.env.cr.fetchall()
                    if not records:
                        continue
                    else:
                        for record in records:
                            history_update = []
                            processed_re = (
                                his.proj_name,
                                record[1],
                                record[2],
                                record[3] * his.sales_num,
                                his.kt_ship_date,
                                his.type if his.type else None,
                                his.product_type,
                                his.create_uid.id,
                                his.create_date,
                                self.env.uid,
                                AsIs("(now() at time zone 'UTC')")
                            )
                            history_update.append(processed_re)
                            format_data = ['%s'] * len(history_update)
                            self.env.cr.execute("DELETE FROM material_sales_volume WHERE material_code = %s", (his['material_code'],))
                            insert_sql = f'''insert into material_sales_volume 
                                        (proj_name, material_code, material_desc, sales_num, kt_ship_date, type ,product_type, create_uid, create_date, write_uid, write_date)
                                        values {', '.join(format_data)}
                                        ON CONFLICT (proj_name, material_code, material_desc, kt_ship_date, product_type,type) DO UPDATE 
                                        SET (sales_num, write_uid, write_date) = (EXCLUDED.sales_num + material_sales_volume.sales_num, EXCLUDED.write_uid, EXCLUDED.write_date)'''
                            self._cr.execute(insert_sql, tuple(history_update))
            # 单元格值校验
            proj_name_null_row = []
            material_code_null_rows = []
            material_desc_null_rows = []
            sales_num_null_rows = []
            kt_ship_date_null_rows = []
            type_null_rows = []
            insert_data = []
            unique_list = set()  # 唯一键列表
            # duplicate_record = []
            # product_type
            product_type = PRODUCT_TYPE_MAP.get(type)
            for row in range(2, sheet.max_row + 1):
                if not str(sheet.cell(row, 1).value).strip() or not sheet.cell(row, 1).value:
                    proj_name_null_row.append(str(row))
                proj_name_value = NetworkDosService.get_cell_value(sheet.cell(row, 1).value)
                # 物料号
                if not str(sheet.cell(row, 2).value).strip() or not sheet.cell(row, 2).value:
                    material_code_null_rows.append(str(row))
                material_code_value = NetworkDosService.get_cell_value(sheet.cell(row, 2).value)
                # 物料描述
                if not str(sheet.cell(row, 3).value).strip() or not sheet.cell(row, 3).value:
                    material_desc_null_rows.append(str(row))
                material_desc_value = NetworkDosService.get_cell_value(sheet.cell(row, 3).value)
                # 销售数量
                sales_num_value = NetworkDosService.transform_float_to_int(sheet.cell(row, 4).value)
                if not sales_num_value:
                    sales_num_null_rows.append(str(row))
                # 鲲泰出货时间
                kt_ship_date_value = sheet.cell(row, 5).value
                if not kt_ship_date_value or not isinstance(kt_ship_date_value, (datetime.datetime, datetime.date)):
                    kt_ship_date_null_rows.append(str(row))
                # 型号
                if not str(sheet.cell(row, 7).value).strip() or not sheet.cell(row, 7).value:
                    type_null_rows.append(str(row))
                type = NetworkDosService.get_cell_value(sheet.cell(row, 7).value)

                insert_data.append((proj_name_value, material_code_value, material_desc_value, sales_num_value, kt_ship_date_value, type,))

                # unique_key = f'{material_code_value}/{material_desc_value}/{kt_ship_date_value}/{product_type}'
                # if unique_key in unique_list:
                #     duplicate_record.append(material_code_value)
                # else:
                #     unique_list.add(unique_key)

            if proj_name_null_row:
                return AjaxResult.error(msg="第 {} 行项目名称为空, 请检查导入数据".format(', '.join(proj_name_null_row)))
            if material_code_null_rows:
                return AjaxResult.error(msg="第 {} 行物料号为空, 请检查导入数据".format(', '.join(material_code_null_rows)))
            if material_desc_null_rows:
                return AjaxResult.error(msg="第 {} 行物料描述为空, 请检查导入数据".format(', '.join(material_desc_null_rows)))
            if sales_num_null_rows:
                return AjaxResult.error(msg="第 {} 行销量为空, 请检查导入数据".format(', '.join(sales_num_null_rows)))
            if kt_ship_date_null_rows:
                return AjaxResult.error(msg="第 {} 行鲲泰出货时间有误, 请检查导入数据".format(', '.join(kt_ship_date_null_rows)))
            if type_null_rows:
                return AjaxResult.error(msg="第 {} 行型号为空, 请检查导入数据".format(', '.join(type_null_rows)))
            # if duplicate_record:
            #     return AjaxResult.error(msg="以下料号：{} 存在重复销量导入".format(', '.join(duplicate_record)))

            su = (product_type, self.env.uid, AsIs("(now() at time zone 'UTC')"),
                  self.env.uid, AsIs("(now() at time zone 'UTC')"))
            insert_data_v2 = []
            for data in insert_data:
                if data[1].startswith('309-') or data[1].startswith('304-'):
                    sql = f'''
                            select sap_no,material_code,material_desc,number from default_data where sap_no = '{data[1]}'
                                    '''
                    self.env.cr.execute(sql)
                    records = self.env.cr.fetchall()
                    if not records:
                        # 如果 records 为空，则将当前 re 加入到新列表中
                        insert_data_v2.append(data)
                    else:
                        for record in records:
                            processed_re = (data[0], record[1], record[2], record[3]*data[3], data[4], data[5])
                            insert_data_v2.append(processed_re)
                else:
                    insert_data_v2.append(data)
            self.env.cr.commit()
            insert_data = self.accumulate_sales_num(insert_data_v2, su)
            format_data = ['%s'] * len(insert_data)
            insert_sql = f'''insert into material_sales_volume 
            (proj_name, material_code, material_desc, sales_num, kt_ship_date, type ,product_type, create_uid, create_date, write_uid, write_date)
            values {', '.join(format_data)}
            ON CONFLICT (proj_name, material_code, material_desc, kt_ship_date, product_type,type) DO UPDATE 
            SET (sales_num, write_uid, write_date) = (EXCLUDED.sales_num + material_sales_volume.sales_num, EXCLUDED.write_uid, EXCLUDED.write_date)'''
            self._cr.execute(insert_sql, tuple(insert_data))
            self.add_file(file)
            return AjaxResult.success(msg="导入成功")
        except Exception as e:
            self.env.cr.rollback()
            return AjaxResult.error(msg="导入失败！{0}".format(e))


    def add_file(self, file):
        sn_import_file = self.env['ir.config_parameter'].sudo().get_param('sn_import_file')

        workbook = load_workbook(file, data_only=True)

        # 检查目录是否存在，如果不存在则创建它
        if not os.path.exists(sn_import_file):
            os.makedirs(sn_import_file)

        # 获取文件名
        filename, ext = os.path.splitext(file.filename)

        # 生成随机字符串或时间戳
        operator_time = datetime.datetime.now()
        random_string = uuid.uuid4().hex
        timestamp = operator_time.strftime('%Y%m%d%H%M%S%f')

        # 拼接文件保存的完整路径
        save_path = os.path.join(sn_import_file, f'{filename}_{timestamp}{ext}')
        workbook.save(save_path)


    def accumulate_sales_num(self, data, su):
        result = []
        temp_dict = {}

        for item in data:
            key = (str(item[0]), str(item[1]), str(item[2]), item[4].strftime('%Y-%m-%d'), str(item[5]))
            if key in temp_dict:
                temp_dict[key] += item[3]
            else:
                temp_dict[key] = item[3]

        for key, value in temp_dict.items():
            result.append((key[0], key[1], key[2], value, key[3], key[4], *su))

        return result

    @api.model
    def fields_get(self, allfields=None, attributes=None):
        remove_fields = ['create_uid', 'create_date', 'write_uid',
                         'write_date']
        res = super(MaterialSalesVolume, self).fields_get(allfields, attributes)
        for field in res.keys():
            if field in remove_fields:
                res[field]['sortable'] = False
                res[field]['searchable'] = False
        return res

    @api.model
    def web_search_read(self, domain=None, fields=None, offset=0, limit=None, order=None):
        flag = self._context.get('flag')
        if flag == '1':
            # where_sql = self.change_domain_to_sql(domain, flag)
            # records = self.search_read(domain=domain, fields=fields, offset=offset, limit=limit, order=order)
            # sql = f'''
            # SELECT count(1) FROM material_sales_volume where 1=1 {where_sql}'''
            # self.env.cr.execute(sql)
            # count = self.env.cr.fetchone()[0]
            # return {'length': count, 'records': records}
            result = super(MaterialSalesVolume, self).web_search_read(domain=domain, fields=fields, offset=offset, limit=limit, order=order)
            return result
        else:
            where_sql = self.change_domain_to_sql(domain, flag)
            page_sql = f'LIMIT {limit} OFFSET {offset}' if limit else ''
            order_sql = f'ORDER BY {order}' if order else ''
            get_sql = self.get_sql(where_sql)
            sql = f'''SELECT * FROM {get_sql} WHERE 1=1 {order_sql} {page_sql}'''
            self._cr.execute(sql)
            records = self._cr.dictfetchall()
            count_sql = f'''SELECT count(1) FROM {get_sql}'''
            self.env.cr.execute(count_sql)
            count = self.env.cr.fetchone()[0]
            return {'length': count, 'records': records}


    def get_sum_count(self, domain, flag):
        try:
            total_sales_num = 0
            if flag == '1':
                # records = self.search_read(domain=domain)
                # total_sales_num = sum(record.get('sales_num') for record in records)
                sql = f'''SELECT sum(sales_num) FROM material_sales_volume'''
                self.env.cr.execute(sql)
                records = self.env.cr.dictfetchall()[0]
                total_sales_num = int(records['sum'])
            elif flag == '2':
                where_sql = self.change_domain_to_sql(domain, flag)
                get_sql = self.get_sql(where_sql)
                sql = f'''SELECT sum(sales_num) FROM {get_sql}'''
                self._cr.execute(sql)
                records = self._cr.dictfetchall()[0]
                total_sales_num = int(records['sum'])
            return total_sales_num
        except Exception as e:
            logging.error(str(e))


    @api.model
    def change_domain_to_sql(self, domain, flag):
        query = self._where_calc(domain)
        from_clause, where_clause, where_clause_params = query.get_sql()
        where_str = where_clause and (" AND %s" % where_clause) or ''
        where_clause_params = map(lambda x: "'" + str(x) + "'", where_clause_params)
        sst_params = where_str % tuple(where_clause_params)
        if '"material_sales_volume"."material_name"' in sst_params and flag == '2':
            sst_params = sst_params.replace('"material_sales_volume"."material_name"', '"default_type_data"."material_name"')
        return sst_params


    @api.model
    def get_sql(self, where_sql):
        sql = f'''
            (SELECT
                material_code,
                MAX ( material_sales_volume.material_desc ) AS material_desc,
                SUM ( sales_num ) AS sales_num,
                kt_ship_date,
                max(product_type) AS product_type,
                TYPE,
                max(service_start_time) AS service_start_time,
                MAX(service_end_time) as service_end_time,
                material_name AS material_name 
            FROM
                material_sales_volume
                
            WHERE
                1 = 1
            GROUP BY
                material_code,
                kt_ship_date,
                TYPE,
                material_name) material
            '''
        return sql


    @api.model
    def get_data_by_sn(self):
        # 定时任务 从溯源系统获取数据
        # 删除存量表里的旧数据
        self.env['material.sales.volume'].search([]).unlink()
        get_data_sql = '''
            WITH sd AS(
                SELECT
                    CASE 
                        WHEN ssbi.add_proj_name IS NOT NULL AND ssbi.add_proj_name <> '' THEN ssbi.add_proj_name
                        ELSE ssbi.proj_name 
                    END AS proj_name,
                    ssbi.material_code AS material_code,
                    ssbi.material_desc AS material_desc,
                    ssbi.material_num sales_num,
                    ssbi.deliver_time,
                    ssbi.service_start_time,
                    ssbi.service_end_time,
                    ssbi.model
                FROM 
                    sn_service_bom_info ssbi 
                    WHERE  
                    material_code NOT LIKE '309-%'
                UNION ALL
                SELECT
                    CASE 
                        WHEN ssbi.add_proj_name IS NOT NULL AND ssbi.add_proj_name <> '' THEN ssbi.add_proj_name
                        ELSE ssbi.proj_name 
                    END AS proj_name,
                    CASE
                        WHEN LENGTH(rpm.mtrl_prod_id_fk) = 18 
                        THEN SUBSTRING(rpm.mtrl_prod_id_fk FROM 10 FOR 3) || '-' || SUBSTRING(rpm.mtrl_prod_id_fk FROM 13)
                        ELSE rpm.mtrl_prod_id_fk 
                    END AS material_code,
                    rpm.mtrl_prod_dsc AS material_desc,
                    rpm.mtrl_qty AS sales_num,
                    ssbi.deliver_time,
                    ssbi.service_start_time,
                    ssbi.service_end_time,
                    ssbi.model
                FROM 
                    sn_service_bom_info ssbi
                    LEFT JOIN ret_prd_mtdt rpm ON ssbi.bom_sn = rpm.prd_seq_id_fk
                WHERE  
                    material_code LIKE '309-%'
            )
            SELECT 
                sd.proj_name,
                sd.material_code,
                MAX(sd.material_desc) material_desc,
                SUM(sd.sales_num) AS sales_num,
                MAX(sd.deliver_time) AS kt_ship_date,
                '服务器' AS product_type,
                MAX(sd.service_start_time) service_start_time,
                MAX(sd.service_end_time) service_end_time,
                MAX(sd.model) AS type,
                MAX(dtd.material_name) material_name
            FROM
                sd
                LEFT JOIN default_type_data dtd ON sd.material_code = dtd.sap_no
            GROUP BY
                sd.proj_name,
                sd.material_code
            
            UNION ALL
            
            SELECT
                spc.project_name AS proj_name,
                spc.material_code,
                MAX(spc.material_desc) material_desc,
                sum(spc.material_num) AS sales_num,
                MAX(spc.deliver_time) AS kt_ship_date,
                'PC' AS product_type,
                MAX(spc.service_start_time) service_start_time,
                MAX(spc.service_end_time) service_end_time,
                NULL AS type,
                MAX(dtd.material_name) material_name
            FROM
                sn_pc_bom_component_information spc
                LEFT JOIN default_type_data dtd ON spc.material_code = dtd.sap_no
            GROUP BY
                spc.project_name,
                spc.material_code
            ORDER BY
                product_type DESC,proj_name
        '''
        self.env.cr.execute(get_data_sql)
        # 将查询出的数据直接入库
        records = self.env.cr.dictfetchall()
        # 304/306/309拆解数据
        default_data_sql = f'''
            select dd.sap_no,dd.material_code,dd.material_desc,dd.number,dtd.material_name
            from default_data dd LEFT JOIN default_type_data dtd ON dd.material_code = dtd.sap_no
        '''
        self.env.cr.execute(default_data_sql)
        default_data = self.env.cr.dictfetchall()
        create_data = []
        try:
            for record in records:
                material_code = record.get('material_code')
                sales_num = record.get('sales_num')
                if material_code and len(material_code) == 18:
                    record['material_code'] = material_code[9:12] + '-' + material_code[12:]

                create_data.append(record)  # 将拆分前的数据加入入库的列表中

                # 如果物料号以309-或306-或304-开头，则需要拆解数据
                if material_code and (material_code.startswith('309-') or material_code.startswith('306-') or material_code.startswith('304-')):
                    for default_item in default_data:
                        if default_item.get('sap_no') == material_code:
                            new_record = record.copy()
                            new_record['material_code'] = default_item.get('material_code')
                            new_record['material_desc'] = default_item.get('material_desc')
                            new_record['sales_num'] = default_item.get('number') * sales_num
                            new_record['material_name'] = default_item.get('material_name')
                            create_data.append(new_record)   # 将拆解数据加入入库的列表中

            # 循环结果数据，把所有字段都相同的数据合并到一起
            create_result = []
            temp_dict = {}
            for item in create_data:
                kt_ship_date = self.get_time_data(item.get('kt_ship_date'))
                service_start_time = self.get_time_data(item.get('service_start_time'))
                service_end_time = self.get_time_data(item.get('service_end_time'))
                key = (str(item.get('proj_name')), str(item.get('material_code')), str(item.get('material_desc')), kt_ship_date,
                       str(item.get('product_type')), str(item.get('type')), str(item.get('material_name')), service_start_time,
                       service_end_time)
                if key in temp_dict:
                    if item.get('sales_num') is not None:
                        temp_dict[key] += item.get('sales_num')
                else:
                    if item.get('sales_num') is not None:
                        temp_dict[key] = item.get('sales_num')
                    else:
                        temp_dict[key] = 0
            for key, value in temp_dict.items():
                # 将元组解包成单独的变量
                proj_name, material_code, material_desc, kt_ship_date, product_type, type, material_name, service_start_time, service_end_time = key
                # 将时间字符串转换为date格式
                kt_ship_date = datetime.strptime(kt_ship_date, '%Y-%m-%d').date() if kt_ship_date != 'None' else None
                service_start_time = datetime.strptime(service_start_time, '%Y-%m-%d').date() if service_start_time != 'None' else None
                service_end_time = datetime.strptime(service_end_time, '%Y-%m-%d').date() if service_end_time != 'None' else None
                # 创建一个新的字典记录
                new_record = {
                    'proj_name': proj_name if proj_name != 'None' else '',
                    'material_code': material_code if material_code != 'None' else '',
                    'material_desc': material_desc if material_desc != 'None' else '',
                    'kt_ship_date': kt_ship_date,
                    'product_type': product_type if product_type != 'None' else '',
                    'type': type if type != 'None' else '/',
                    'material_name': material_name if material_name != 'None' else '',
                    'service_start_time': service_start_time,
                    'service_end_time': service_end_time,
                    'sales_num': value
                }
                # 将这个字典添加到结果列表
                create_result.append(new_record)

            self.env['material.sales.volume'].create(create_result)
            self.env.cr.commit()
        except Exception as e:
            self.env.cr.rollback()
            # logging.error(str(e))

    def get_time_data(self, time):
        if time is not None:
            result = time.strftime('%Y-%m-%d')
        else:
            result = 'None'
        return result



