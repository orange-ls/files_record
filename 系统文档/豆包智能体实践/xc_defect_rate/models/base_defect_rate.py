# -*- coding: utf-8 -*-
# @Time: 2023-07-03
# @Author: hcq
# @File: base_defect_rate.py
import logging
from _pydecimal import ROUND_HALF_UP
from collections import defaultdict
from itertools import groupby

from _decimal import Decimal

from odoo import models, fields, api, http
from datetime import datetime, timedelta


class BaseDefectRate(models.Model):
    _name = 'base.defect.rate'
    _description = '不良率报表'

    prod_type = fields.Char(string='产品类别')
    material_code = fields.Char(string='物料号')
    original_factory = fields.Char(string='供应商信息')
    supplier_theory_rate = fields.Char(string='供应商理论不良率', digits=(5, 2))
    bad_rate_compared = fields.Char(string='不良对比')
    sale_amount = fields.Integer(string='总销量')
    one_year_repair_num = fields.Integer(string='一年内返修量')
    one_year_repair_rate = fields.Char(string='一年不良')
    two_year_repair_num = fields.Integer(string='两年内返修量')
    two_year_repair_rate = fields.Char(string='两年不良')
    three_year_repair_num = fields.Integer(string='三年内返修量')
    three_year_repair_rate = fields.Char(string='三年不良')
    four_year_repair_num = fields.Integer(string='四年内返修量')
    four_year_repair_rate = fields.Char(string='四年不良')
    five_year_repair_num = fields.Integer(string='五年内返修量')
    five_year_repair_rate = fields.Char(string='五年不良')
    one_year_pjgd = fields.Integer(string='一年内派工单计数')
    two_year_pjgd = fields.Integer(string='两年内派工单计数')
    three_year_pjgd = fields.Integer(string='三年内派工单计数')
    four_year_pjgd = fields.Integer(string='四年内派工单计数')
    five_year_pjgd = fields.Integer(string='五年内派工单计数')
    one_year_pjwghjs = fields.Integer(string='一年期内派件未更换计数')
    two_year_pjwghjs = fields.Integer(string='两年期内派件未更换计数')
    three_year_pjwghjs = fields.Integer(string='三年期内派件未更换计数')
    four_year_pjwghjs = fields.Integer(string='四年期内派件未更换计数')
    five_year_pjwghjs = fields.Integer(string='五年期内派件未更换计数')
    gzjwfxjs = fields.Integer(string='一年内故障件返回未复现故障计数')
    two_gzjwfxjs = fields.Integer(string='两年内故障件返回未复现故障计数')
    three_gzjwfxjs = fields.Integer(string='三年内故障件返回未复现故障计数')
    four_gzjwfxjs = fields.Integer(string='四年内故障件返回未复现故障计数')
    five_gzjwfxjs = fields.Integer(string='五年内故障件返回未复现故障计数')
    one_six_month_repair_num = fields.Integer(string='1-6个月返修量')
    one_six_month_repair_rate = fields.Char(string='1-6个月不良')
    seven_eighteen_month_repair_num = fields.Integer(string='7-18个月返修量')
    seven_eighteen_month_repair_rate = fields.Char(string='7-18个月不良')
    nineteen_more_month_repair_num = fields.Integer(string='19个月以上返修量')
    nineteen_more_month_repair_rate = fields.Char(string='19个月以上不良')

    @api.model
    def fields_get(self, allfields=None, attributes=None):
        remove_fields = ['supplier_theory_rate', 'sale_amount', 'one_year_repair_num', 'one_year_repair_rate',
                         'two_year_repair_num', 'two_year_repair_rate', 'three_year_repair_num',
                         'three_year_repair_rate', 'four_year_repair_num', 'four_year_repair_rate',
                         'five_year_repair_num', 'five_year_repair_rate', 'one_year_pjgd', 'one_year_pjwghjs',
                         'gzjwfxjs', 'create_uid', 'create_date', 'write_uid',
                         'write_date']
        res = super(BaseDefectRate, self).fields_get(allfields, attributes)
        for field in res.keys():
            res[field]['sortable'] = False
            if field in remove_fields:
                res[field]['searchable'] = False
        return res

    @api.model
    def get_year(self):
        """
        获取今年和前面三年
        """
        time = datetime.now() + timedelta(hours=8)
        now_year = time.year
        return now_year - 3, now_year - 2, now_year - 1, now_year

    @api.model
    def web_search_read(self, domain=None, fields=None, offset=0, limit=None, order=None):
        if not domain:
            t = self._context.get('type')
            flag = self._context.get('flag')
            searchParams = self.env.context.get('searchParams')
            start_time = searchParams.get('start_time')
            end_time = searchParams.get('end_time')
            end_time_date = datetime.strptime(end_time, '%Y-%m-%d').date()
            records = []
            sap_nos = self.get_sap_no(t, flag)
            sap_nos = [str(sap_no[0]) if sap_no else '' for sap_no in sap_nos]
            # 使用自定义排序键函数进行排序，将特定的SAP号码放到最后面
            sorted_sap_nos = sorted(sap_nos, key=self.custom_sort_key)
            paginated_sap_nos = sorted_sap_nos[offset:offset + limit]
            if t != 2 and paginated_sap_nos and flag != '2':
                records = self.get_record(self, paginated_sap_nos, start_time, end_time, end_time_date, t, records,
                                          flag)
            elif t != 2 and paginated_sap_nos and flag == '2':
                records = self.get_record(self, sorted_sap_nos, start_time, end_time, end_time_date, t, records, flag)
                paginated_records = records[offset:offset + limit]
                for index, record in enumerate(paginated_records):
                    record['id'] = int(index + 1)  # 使用唯一字段作为标识符
                return {'length': len(records), 'records': paginated_records}
            else:
                sql = f'''select material_code, sum(sales_num) as sales_nums from material_sales_volume
                                          where kt_ship_date between '{start_time}' and '{end_time}' and product_type = '笔记本产品'
                                          group by material_code'''
                self.env.cr.execute(sql)
                result = self.env.cr.dictfetchall()
                sales_data = {}
                for r in result:
                    sales_data[r['material_code']] = r['sales_nums']
                for sap_no in paginated_sap_nos:
                    record = self.get_recordV2(self, sap_no, start_time, end_time, end_time_date, t, records,
                                               sales_data)
                    records.append(record)
            for index, record in enumerate(records):
                record['id'] = int(index + 1)  # 使用唯一字段作为标识符
            return {'length': len(sorted_sap_nos), 'records': records}
        else:
            t = self._context.get('type')
            flag = self._context.get('flag')
            searchParams = self.env.context.get('searchParams')
            start_time = searchParams.get('start_time')
            end_time = searchParams.get('end_time')
            end_time_date = datetime.strptime(end_time, '%Y-%m-%d').date()
            records = []
            sap_nos = self.get_sap_no(t, flag)
            sap_nos = [str(sap_no[0]) if sap_no else '' for sap_no in sap_nos]
            # 使用自定义排序键函数进行排序，将特定的SAP号码放到最后面
            sorted_sap_nos = sorted(sap_nos, key=self.custom_sort_key)
            # paginated_sap_nos = sorted_sap_nos[offset:offset + limit]
            page_sql = f'LIMIT {limit} OFFSET {offset}' if limit else ''
            if t != 2:
                records = self.get_record(self, sorted_sap_nos, start_time, end_time, end_time_date, t, records, flag)
            else:
                sql = f'''select material_code, sum(sales_num) as sales_nums from material_sales_volume
                          where kt_ship_date between '{start_time}' and '{end_time}' and product_type = '笔记本产品'
                          group by material_code'''
                self.env.cr.execute(sql)
                result = self.env.cr.dictfetchall()
                sales_data = {}
                for r in result:
                    sales_data[r['material_code']] = r['sales_nums']
                for sap_no in sorted_sap_nos:
                    record = self.get_recordV2(self, sap_no, start_time, end_time, end_time_date, t, records,
                                               sales_data)
                    records.append(record)
            self._cr.execute("DELETE FROM base_defect_rate")
            base_defect_rate_model = self.env['base.defect.rate']
            base_defect_rate_model.create(records)
            where_sql = self.change_domain_to_sql(domain)
            sql = f'''select * from base_defect_rate WHERE 1=1 {where_sql} {page_sql}'''
            self._cr.execute(sql)
            records = self._cr.dictfetchall()
            sql_count = f'''select count(1) from base_defect_rate WHERE 1=1 {where_sql}'''
            self._cr.execute(sql_count)
            count = self._cr.fetchone()[0]
            return {'length': count, 'records': records}

    @api.model
    def change_domain_to_sql(self, domain):
        query = self._where_calc(domain)
        from_clause, where_clause, where_clause_params = query.get_sql()
        where_str = where_clause and (" AND %s" % where_clause) or ''
        where_clause_params = map(lambda x: "'" + str(x) + "'", where_clause_params)
        sst_params = where_str % tuple(where_clause_params)
        return sst_params

    @staticmethod
    def custom_sort_key(sap_no):
        # 将特定的SAP号码放到列表的最后面
        return '∞' if sap_no in ['302-001739', '302-001740', '301-000013'] else sap_no

    @staticmethod
    def get_record(self, sap_nos, start_time, end_time, end_time_date, t, records, flag):
        records = []
        sales_data = {}
        rate_data = {}
        product_type = '服务器' if t == 1 else 'PC'
        # 计算总销量
        sql_sales = f'''select material_code, sum(sales_num) as sales_nums from material_sales_volume
                          where kt_ship_date between '{start_time}' and '{end_time}' and product_type = '{product_type}'
                          group by material_code'''
        self.env.cr.execute(sql_sales)
        sale_result = self.env.cr.dictfetchall()
        for r in sale_result:
            sales_data[r['material_code']] = r['sales_nums']
        for sap_no in sap_nos:
            sql_query = f"""
                        SELECT
                            COALESCE(da.material_name, '') AS material_name,
                            COALESCE(da.supplier, '') AS factory,
                            COALESCE(sdr.supplier_defect_rate, 0.00) AS supplier_defect_rate
                        FROM
                            compute_product_report cp
                        LEFT JOIN
                            supplier_defect_rate sdr ON cp.gzjwlh = sdr.material_code
                        left join
                            default_type_data da on cp.gzjwlh = da.sap_no
                        WHERE
                            cp.gzjwlh = '{sap_no}'
                        LIMIT 1
                    """
            self.env.cr.execute(sql_query)
            query_result = self.env.cr.fetchone()
            record = {
                'prod_type': query_result[0],
                'material_code': sap_no,
                'original_factory': query_result[1],
                'supplier_theory_rate': query_result[2],
            }
            rate_str = "{:.2f}%".format(query_result[2] * 100)
            # record['sale_amount'] = re[1]
            record['sale_amount'] = sales_data.get(sap_no) or 0
            union_query = ""
            for i in range(1, 6):
                sql_query_v2 = f"""
                                SELECT count(1) FROM compute_product_report 
                                WHERE gzjwlh = '{sap_no}'
                                AND COALESCE(deliver_time,field_131ea__c) BETWEEN '{start_time}' AND '{end_time}'
                                AND csjl in ('故障件确认故障','介质保留','故障件未复现故障','新件测试正常')
                                and COALESCE(EXTRACT(DAY FROM (create_time - deliver_time)), work_days) <= 365 * {i}
                            """
                union_query += f"{sql_query_v2} UNION ALL "
            union_query = union_query.rstrip(' UNION ALL ')
            query_sql = "SELECT * FROM (" + union_query + ")AS subquery ORDER BY 1;"
            self.env.cr.execute(query_sql)
            results = self.env.cr.fetchall()
            # 根据查询结果中的顺序设置记录值
            record['one_year_repair_num'] = results[0][0]
            record['two_year_repair_num'] = results[1][0]
            record['three_year_repair_num'] = results[2][0]
            record['four_year_repair_num'] = results[3][0]
            record['five_year_repair_num'] = results[4][0]

            # 将 'supplier_theory_rate' 转换为 Decimal
            record['supplier_theory_rate'] = Decimal(record['supplier_theory_rate'])
            record['one_year_repair_rate'] = self.calculate_repair_rate(record['one_year_repair_num'],
                                                                        record['sale_amount'])
            record['two_year_repair_rate'] = self.calculate_repair_rate(record['two_year_repair_num'],
                                                                        record['sale_amount'])
            record['three_year_repair_rate'] = self.calculate_repair_rate(record['three_year_repair_num'],
                                                                          record['sale_amount'])
            record['four_year_repair_rate'] = self.calculate_repair_rate(record['four_year_repair_num'],
                                                                         record['sale_amount'])
            record['five_year_repair_rate'] = self.calculate_repair_rate(record['five_year_repair_num'],
                                                                         record['sale_amount'])
            record['bad_rate_compared'] = '高' if record['one_year_repair_rate'] != '-' and Decimal(
                record['one_year_repair_rate'].rstrip('%')) > record['supplier_theory_rate'] * Decimal(
                '100') else '低'
            record['supplier_theory_rate'] = rate_str
            records.append(record)

        if t == 1 and flag == '2':
            sql_repair = f'''
    SELECT 
    COALESCE(da.material_name, '') AS bjmc,
    COUNT(CASE WHEN COALESCE(EXTRACT(DAY FROM (create_time - deliver_time)), work_days) <= 365 * 1 THEN 1 END) AS one_year_repair_num,
    COUNT(CASE WHEN COALESCE(EXTRACT(DAY FROM (create_time - deliver_time)), work_days) <= 365 * 2 THEN 1 END) AS two_year_repair_num,
    COUNT(CASE WHEN COALESCE(EXTRACT(DAY FROM (create_time - deliver_time)), work_days) <= 365 * 3 THEN 1 END) AS three_year_repair_num,
    COUNT(CASE WHEN COALESCE(EXTRACT(DAY FROM (create_time - deliver_time)), work_days) <= 365 * 4 THEN 1 END) AS four_year_repair_num,
    COUNT(CASE WHEN COALESCE(EXTRACT(DAY FROM (create_time - deliver_time)), work_days) <= 365 * 5 THEN 1 END) AS five_year_repair_num
FROM 
    compute_product_report cp
    left join default_type_data da on cp.gzjwlh = da.sap_no
WHERE 
    COALESCE(deliver_time,field_131ea__c) BETWEEN '{start_time}' and '{end_time}'
    AND csjl in ('故障件确认故障','介质保留','故障件未复现故障','新件测试正常') 
    AND fhjlx IN ('工厂补发新件', '故障件', '未使用备件')
GROUP BY 
    da.material_name
ORDER BY 
    da.material_name;
            '''
            self.env.cr.execute(sql_repair)
            repair_result = self.env.cr.dictfetchall()
            aggregated_records = defaultdict(dict)
            sql_rate = '''
            	SELECT material_name,MAX(rate) AS rate FROM default_rate_data GROUP BY material_name
            '''
            self.env.cr.execute(sql_rate)
            rate_result = self.env.cr.dictfetchall()
            for r in rate_result:
                rate_data[r['material_name']] = r['rate']
            # 遍历 records，根据 prod_type 分组并计算聚合结果
            for record in records:
                prod_type = record['prod_type']
                if prod_type not in aggregated_records:
                    aggregated_records[prod_type] = {
                        'prod_type': record['prod_type'],
                        'sale_amount': 0,
                        'one_year_repair_num': 0,
                        'two_year_repair_num': 0,
                        'three_year_repair_num': 0,
                        'four_year_repair_num': 0,
                        'five_year_repair_num': 0
                    }
                # 累加 sale_amount 和各个 repair_num 到相应的 prod_type 中
                aggregated_records[prod_type]['sale_amount'] += record['sale_amount']
                for repair_re in repair_result:
                    if prod_type == repair_re['bjmc']:
                        aggregated_records[prod_type]['one_year_repair_num'] = repair_re['one_year_repair_num']
                        aggregated_records[prod_type]['two_year_repair_num'] = repair_re['two_year_repair_num']
                        aggregated_records[prod_type]['three_year_repair_num'] = repair_re['three_year_repair_num']
                        aggregated_records[prod_type]['four_year_repair_num'] = repair_re['four_year_repair_num']
                        aggregated_records[prod_type]['five_year_repair_num'] = repair_re['five_year_repair_num']
            sql_combined = f'''
            SELECT 
                COALESCE(da.material_name, '') AS bjmc, 
                COUNT(CASE WHEN COALESCE(EXTRACT(DAY FROM (create_time - deliver_time)), work_days) <= 365 * 1 THEN 1 END) AS one_year_pjgd,
                COUNT(CASE WHEN COALESCE(EXTRACT(DAY FROM (create_time - deliver_time)), work_days) <= 365 * 2 THEN 1 END) AS two_year_pjgd,
                COUNT(CASE WHEN COALESCE(EXTRACT(DAY FROM (create_time - deliver_time)), work_days) <= 365 * 3 THEN 1 END) AS three_year_pjgd,
                COUNT(CASE WHEN COALESCE(EXTRACT(DAY FROM (create_time - deliver_time)), work_days) <= 365 * 4 THEN 1 END) AS four_year_pjgd,
                COUNT(CASE WHEN COALESCE(EXTRACT(DAY FROM (create_time - deliver_time)), work_days) <= 365 * 5 THEN 1 END) AS five_year_pjgd,
                COUNT(CASE WHEN COALESCE(EXTRACT(DAY FROM (create_time - deliver_time)), work_days) <= 365 AND fhjlx = '未使用备件' THEN 1 END) AS one_year_pjwghjs,
                COUNT(CASE WHEN COALESCE(EXTRACT(DAY FROM (create_time - deliver_time)), work_days) <= 365 AND csjl = '故障件未复现故障' THEN 1 END) AS gzjwfxjs,
                COUNT(CASE WHEN COALESCE(EXTRACT(DAY FROM (create_time - deliver_time)), work_days) <= 365 * 2 AND fhjlx = '未使用备件' THEN 1 END) AS two_year_pjwghjs,
                COUNT(CASE WHEN COALESCE(EXTRACT(DAY FROM (create_time - deliver_time)), work_days) <= 365 * 3 AND fhjlx = '未使用备件' THEN 1 END) AS three_year_pjwghjs,
                COUNT(CASE WHEN COALESCE(EXTRACT(DAY FROM (create_time - deliver_time)), work_days) <= 365 * 4 AND fhjlx = '未使用备件' THEN 1 END) AS four_year_pjwghjs,
                COUNT(CASE WHEN COALESCE(EXTRACT(DAY FROM (create_time - deliver_time)), work_days) <= 365 * 5 AND fhjlx = '未使用备件' THEN 1 END) AS five_year_pjwghjs,
                COUNT(CASE WHEN COALESCE(EXTRACT(DAY FROM (create_time - deliver_time)), work_days) <= 365 * 2 AND csjl = '故障件未复现故障' THEN 1 END) AS two_gzjwfxjs,
                COUNT(CASE WHEN COALESCE(EXTRACT(DAY FROM (create_time - deliver_time)), work_days) <= 365 * 3 AND csjl = '故障件未复现故障' THEN 1 END) AS three_gzjwfxjs,
                COUNT(CASE WHEN COALESCE(EXTRACT(DAY FROM (create_time - deliver_time)), work_days) <= 365 * 4 AND csjl = '故障件未复现故障' THEN 1 END) AS four_gzjwfxjs,
                COUNT(CASE WHEN COALESCE(EXTRACT(DAY FROM (create_time - deliver_time)), work_days) <= 365 * 5 AND csjl = '故障件未复现故障' THEN 1 END) AS five_gzjwfxjs
            FROM 
                compute_product_report cp
                left join default_type_data da on cp.gzjwlh = da.sap_no
            where COALESCE(deliver_time,field_131ea__c) between '{start_time}' and '{end_time}'
                AND fhjlx IN ('工厂补发新件', '故障件', '未使用备件')
            GROUP BY 
                da.material_name;
            '''
            self.env.cr.execute(sql_combined)
            result = self.env.cr.fetchall()
            sql_type = f'''
            SELECT
                default_type_data.material_name,
                SUM ( sales_num ) AS sales_num
            FROM
    	        material_sales_volume LEFT JOIN default_type_data ON material_sales_volume.material_code = default_type_data.sap_no 
    	    WHERE
    	        default_type_data.material_name IS NOT NULL and material_sales_volume.kt_ship_date between '{start_time}' and '{end_time}'
            GROUP BY
                default_type_data.material_name
            '''
            self.env.cr.execute(sql_type)
            result_type = self.env.cr.fetchall()
            type_data = {}
            for r in result_type:
                type_data[r[0]] = r[1]
            # 按月份统计反修量
            sql_six_month = f"""
                SELECT
                    COALESCE(da.material_name, '') AS bjmc,
                    COUNT ( 1 ) AS num
                FROM
                    compute_product_report cp
                    left join default_type_data da on cp.gzjwlh = da.sap_no
                WHERE
                    COALESCE(deliver_time,field_131ea__c) BETWEEN '{start_time}' AND '{end_time}'
                    AND COALESCE(EXTRACT(DAY FROM (create_time - deliver_time)), work_days) <= 180
                    AND csjl IN ( '故障件确认故障', '介质保留' )
                GROUP BY
                    da.material_name
            """
            self.env.cr.execute(sql_six_month)
            results_six_month = self.env.cr.fetchall()
            sql_eighteen_month = f"""
                SELECT
                    COALESCE(da.material_name, '') AS bjmc,
                    COUNT (1) AS num
                FROM
                    compute_product_report cp
                    left join default_type_data da on cp.gzjwlh = da.sap_no
                WHERE
                    COALESCE(deliver_time,field_131ea__c) BETWEEN '{start_time}' AND '{end_time}'
                    AND COALESCE(EXTRACT(DAY FROM (create_time - deliver_time)), work_days) BETWEEN 181 AND 540
                    AND csjl IN ( '故障件确认故障', '介质保留' )
                GROUP BY
                    da.material_name
                """
            self.env.cr.execute(sql_eighteen_month)
            results_eighteen_month = self.env.cr.fetchall()
            sql_nineteen_month = f"""
                SELECT
                    COALESCE(da.material_name, '') AS bjmc,
                    COUNT (1) AS num
                FROM
                    compute_product_report cp
                    left join default_type_data da on cp.gzjwlh = da.sap_no
                WHERE
                    COALESCE(deliver_time,field_131ea__c) BETWEEN '{start_time}' AND '{end_time}'
                    AND COALESCE(EXTRACT(DAY FROM (create_time - deliver_time)), work_days) > 540
	                AND csjl IN ( '故障件确认故障', '介质保留' )
                GROUP BY
                    da.material_name
                """
            self.env.cr.execute(sql_nineteen_month)
            results_nineteen_month = self.env.cr.fetchall()
            # 部件故障返修率,一年反修量
            sql_one_year_new = f"""
                            SELECT
                                COALESCE(da.material_name, '') AS bjmc,
                                COUNT (1) AS num 
                            FROM
                                compute_product_report cp
                                left join default_type_data da on cp.gzjwlh = da.sap_no
                            WHERE
                                COALESCE(deliver_time,field_131ea__c) BETWEEN '{start_time}' AND '{end_time}'
                                AND work_days <= 365 AND work_days >= 0
                                AND csjl IN ( '故障件确认故障', '介质保留' )
                            GROUP BY
                                da.material_name
                            """
            self.env.cr.execute(sql_one_year_new)
            results_one_year_new = self.env.cr.fetchall()
            # 部件故障返修率,两年反修量
            sql_two_year_new = f"""
                                        SELECT
                                            COALESCE(da.material_name, '') AS bjmc,
                                            COUNT (1) AS num 
                                        FROM
                                            compute_product_report cp
                                            left join default_type_data da on cp.gzjwlh = da.sap_no
                                        WHERE
                                            COALESCE(deliver_time,field_131ea__c) BETWEEN '{start_time}' AND '{end_time}'
                                            AND work_days <= 730 AND work_days >= 0
                                            AND csjl IN ( '故障件确认故障', '介质保留' )
                                        GROUP BY
                                            da.material_name
                                        """
            self.env.cr.execute(sql_two_year_new)
            results_two_year_new = self.env.cr.fetchall()
            # 部件故障返修率,三年反修量
            sql_three_year_new = f"""
                                        SELECT
                                            COALESCE(da.material_name, '') AS bjmc,
                                            COUNT (1) AS num 
                                        FROM
                                            compute_product_report cp
                                            left join default_type_data da on cp.gzjwlh = da.sap_no
                                        WHERE
                                            COALESCE(deliver_time,field_131ea__c) BETWEEN '{start_time}' AND '{end_time}'
                                            AND work_days <= 1095 AND work_days >= 0
                                            AND csjl IN ( '故障件确认故障', '介质保留' )
                                        GROUP BY
                                            da.material_name
                                        """
            self.env.cr.execute(sql_three_year_new)
            results_three_year_new = self.env.cr.fetchall()

            records_v2 = []
            for prod_type, record in aggregated_records.items():
                record['sale_amount'] = type_data.get(prod_type) or 0
                record['one_year_pjgd'] = 0
                record['one_year_pjwghjs'] = 0
                record['two_year_pjwghjs'] = 0
                record['three_year_pjwghjs'] = 0
                record['four_year_pjwghjs'] = 0
                record['five_year_pjwghjs'] = 0
                record['gzjwfxjs'] = 0
                record['two_gzjwfxjs'] = 0
                record['three_gzjwfxjs'] = 0
                record['four_gzjwfxjs'] = 0
                record['five_gzjwfxjs'] = 0
                record['one_six_month_repair_num'] = 0
                record['seven_eighteen_month_repair_num'] = 0
                record['nineteen_more_month_repair_num'] = 0
                record['one_year_repair_num_new'] = 0
                record['two_year_repair_num_new'] = 0
                record['three_year_repair_num_new'] = 0

                for re in result:
                    if prod_type == re[0]:
                        record['one_year_pjgd'] = re[1] or 0
                        record['two_year_pjgd'] = re[2] or 0
                        record['three_year_pjgd'] = re[3] or 0
                        record['four_year_pjgd'] = re[4] or 0
                        record['five_year_pjgd'] = re[5] or 0
                        record['one_year_pjwghjs'] = re[6] or 0
                        record['gzjwfxjs'] = re[7] or 0
                        record['two_year_pjwghjs'] = re[8] or 0
                        record['three_year_pjwghjs'] = re[9] or 0
                        record['four_year_pjwghjs'] = re[10] or 0
                        record['five_year_pjwghjs'] = re[11] or 0
                        record['two_gzjwfxjs'] = re[12] or 0
                        record['three_gzjwfxjs'] = re[13] or 0
                        record['four_gzjwfxjs'] = re[14] or 0
                        record['five_gzjwfxjs'] = re[15] or 0
                for r in results_six_month:
                    # rate_data_six_month[r[0]] = r[1]
                    if prod_type == r[0]:
                        record['one_six_month_repair_num'] = r[1]
                        break
                for r in results_eighteen_month:
                    if prod_type == r[0]:
                        record['seven_eighteen_month_repair_num'] = r[1]
                        break
                for r in results_nineteen_month:
                    if prod_type == r[0]:
                        record['nineteen_more_month_repair_num'] = r[1]
                        break
                # 故障返修率 一到三年
                for r in results_one_year_new:
                    if prod_type == r[0]:
                        record['one_year_repair_num_new'] = r[1]
                for r in results_two_year_new:
                    if prod_type == r[0]:
                        record['two_year_repair_num_new'] = r[1]
                for r in results_three_year_new:
                    if prod_type == r[0]:
                        record['three_year_repair_num_new'] = r[1]

                record['supplier_theory_rate'] = rate_data.get(prod_type) or '0.00%'
                record['one_year_repair_rate'] = self.calculate_repair_rate(record['one_year_repair_num'],
                                                                            record['sale_amount'])
                record['two_year_repair_rate'] = self.calculate_repair_rate(record['two_year_repair_num'],
                                                                            record['sale_amount'])
                record['three_year_repair_rate'] = self.calculate_repair_rate(record['three_year_repair_num'],
                                                                              record['sale_amount'])
                record['four_year_repair_rate'] = self.calculate_repair_rate(record['four_year_repair_num'],
                                                                             record['sale_amount'])
                record['five_year_repair_rate'] = self.calculate_repair_rate(record['five_year_repair_num'],
                                                                             record['sale_amount'])
                record['one_six_month_repair_rate'] = self.calculate_repair_rate(record['one_six_month_repair_num'],
                                                                                 record['sale_amount'])
                record['seven_eighteen_month_repair_rate'] = self.calculate_repair_rate(record['seven_eighteen_month_repair_num'],
                                                                                 record['sale_amount'])
                record['nineteen_more_month_repair_rate'] = self.calculate_repair_rate(record['nineteen_more_month_repair_num'],
                                                                                 record['sale_amount'])
                record['one_year_repair_rate_new'] = self.calculate_repair_rate(record['one_year_repair_num_new'],
                                                                                 record['sale_amount'])
                record['two_year_repair_rate_new'] = self.calculate_repair_rate(record['two_year_repair_num_new'],
                                                                                 record['sale_amount'])
                record['three_year_repair_rate_new'] = self.calculate_repair_rate(record['three_year_repair_num_new'],
                                                                                 record['sale_amount'])
                record['bad_rate_compared'] = '高' if record['one_year_repair_rate'] != '-' and record[
                    'supplier_theory_rate'] and Decimal(
                    record['one_year_repair_rate'].rstrip('%')) > (
                                                          Decimal(record['supplier_theory_rate'].rstrip('%'))) else '低'
                records_v2.append(record)
            return records_v2

        return records

    # 计算返修率
    def calculate_repair_rate(self, repair_num, total_num):
        if total_num == 0 or total_num is None:
            return '-'
        rate = Decimal(repair_num) / Decimal(total_num) * Decimal('100')
        # 使用 Decimal 的四舍五入方法保留三位小数
        rounded_rate = rate.quantize(Decimal('0.001'), rounding=ROUND_HALF_UP)
        return f'{rounded_rate:.3f}%'


    @staticmethod
    def get_recordV2(self, sap_no, start_time, end_time, end_time_date, t, records, sales_data):
        # trans_sap_no = self.normalize_sapno(sap_no)
        # sql_query_num = f"""
        #                                                     SELECT COALESCE(SUM(CAST(sl AS FLOAT)), 0) FROM bi_sales_detail WHERE wldm='{trans_sap_no}' AND gdfhrq BETWEEN '{start_time}' AND '{end_time}'
        #                                                        """
        # self.env.cr.execute(sql_query_num)
        # amount = self.env.cr.fetchone()[0]
        amount = sales_data.get(sap_no) or 0
        sql_query = f"""
SELECT
                            COALESCE(da.material_name, '') AS material_name,
                            COALESCE(cp.gys, '') AS factory,
                            COALESCE(sdr.supplier_defect_rate, 0.00) AS supplier_defect_rate
                        FROM
                            compute_product_report cp
                        LEFT JOIN
                            supplier_defect_rate sdr ON cp.gzjwlh = sdr.material_code
                        left join
                            default_type_data da on cp.gzjwlh = da.sap_no
                        WHERE
                            cp.gzjwlh = '{sap_no}'
                        LIMIT 1
                        """
        self.env.cr.execute(sql_query)
        query_result = self.env.cr.fetchone()
        record = {
            'prod_type': query_result[0],
            'material_code': sap_no,
            'original_factory': query_result[1],
            'supplier_theory_rate': query_result[2],
        }
        rate_str = "{:.2f}%".format(query_result[2] * 100)
        record['sale_amount'] = amount
        union_query = ""
        for i in range(1, 6):
            sql_query = f"""
SELECT count(1) FROM compute_product_report 
                                WHERE gzjwlh = '{sap_no}'
                                AND COALESCE(deliver_time,field_131ea__c) 
                                BETWEEN '{start_time}' AND '{end_time}'
                                AND csjl in ('故障件确认故障','介质保留','故障件未复现故障')
                                and (work_days <= 365 * {i} and work_days >= 0)
                            """
            union_query += f"{sql_query} UNION ALL "
        union_query = union_query.rstrip(' UNION ALL ')
        self.env.cr.execute(union_query)
        results = self.env.cr.fetchall()
        # 根据查询结果中的顺序设置记录值
        record['one_year_repair_num'] = results[0][0]
        record['two_year_repair_num'] = results[1][0]
        record['three_year_repair_num'] = results[2][0]
        record['four_year_repair_num'] = results[3][0]
        record['five_year_repair_num'] = results[4][0]

        # 计算返修率
        def calculate_repair_rate(repair_num, total_num):
            if total_num == 0 or total_num is None:
                return '-'
            rate = Decimal(repair_num) / Decimal(total_num) * Decimal('100')
            # 使用 Decimal 的四舍五入方法保留三位小数
            rounded_rate = rate.quantize(Decimal('0.001'), rounding=ROUND_HALF_UP)
            return f'{rounded_rate:.3f}%'

        # 将 'supplier_theory_rate' 转换为 Decimal
        record['supplier_theory_rate'] = Decimal(record['supplier_theory_rate'])
        record['one_year_repair_rate'] = calculate_repair_rate(record['one_year_repair_num'],
                                                               record['sale_amount'])
        record['two_year_repair_rate'] = calculate_repair_rate(record['two_year_repair_num'],
                                                               record['sale_amount'])
        record['three_year_repair_rate'] = calculate_repair_rate(record['three_year_repair_num'],
                                                                 record['sale_amount'])
        record['four_year_repair_rate'] = calculate_repair_rate(record['four_year_repair_num'],
                                                                record['sale_amount'])
        record['five_year_repair_rate'] = calculate_repair_rate(record['five_year_repair_num'],
                                                                record['sale_amount'])
        record['bad_rate_compared'] = '高' if record['one_year_repair_rate'] != '-' and Decimal(
            record['one_year_repair_rate'].rstrip('%')) > record['supplier_theory_rate'] * Decimal(
            '100') else '低'
        record['supplier_theory_rate'] = rate_str
        return record

    def custom_round(number, decimal_places=0):
        """
        自定义四舍五入方法，使用 Decimal 类型
        :param number: 要四舍五入的数字
        :param decimal_places: 保留的小数位数（默认为0，表示整数）
        :return: 四舍五入后的结果
        """
        if decimal_places < 0:
            raise ValueError("decimal_places不能小于0")

        # 创建 Decimal 对象并进行四舍五入
        rounded_number = Decimal(str(number)).quantize(Decimal('0.' + '0' * decimal_places), rounding=ROUND_HALF_UP)
        return rounded_number

    @staticmethod
    def normalize_sapno(sapno):
        if '-' in sapno:
            prefix, suffix = sapno.split('-')  # 分割 sapno 参数

            if len(prefix) == 3:
                prefix = '0' * 9 + prefix  # 补 9 个 0
            elif len(prefix) == 2:
                prefix = '0' * 10 + prefix  # 补 10 个 0

            total_length = 18
            return prefix.zfill(total_length - len(suffix) - 1) + suffix

    @api.model
    def search_count(self, args):
        t = self._context.get('type')
        flag = self._context.get('flag')
        sap_nos = self.get_sap_no(t, flag)
        count = len(sap_nos)
        return count

    @api.model
    def change_domain_to_sql(self, domain):
        query = self._where_calc(domain)
        from_clause, where_clause, where_clause_params = query.get_sql()
        where_str = where_clause and (" AND %s" % where_clause) or ''
        where_clause_params = map(lambda x: "'" + str(x) + "'", where_clause_params)
        sst_params = where_str % tuple(where_clause_params)
        return sst_params

    @api.model
    def get_sheet_title(self, flag):
        return {
            '0': 'PC产品不良率',
            '1': '服务器产品不良率',
            '2': '笔记本产品不良率',
        }.get(flag)

    @api.model
    def get_sap_no(self, t, flag):
        # if flag == 2:
        #     sql = f'''	SELECT DISTINCT sap_no FROM default_type_data '''
        #     self.env.cr.execute(sql)
        #     return self.env.cr.fetchall()
        product_type = '服务器' if t == 1 else ('PC' if t == 0 else '笔记本产品')
        sql = f'''	SELECT DISTINCT gzjwlh
                    FROM compute_product_report cp left join material_sales_volume ms on cp.gzjwlh = ms.material_code
                        WHERE csjl in ('故障件确认故障','介质保留','故障件未复现故障') and ms.product_type = '{product_type}'
                        ORDER BY
                gzjwlh '''
        self.env.cr.execute(sql)
        return self.env.cr.fetchall()
