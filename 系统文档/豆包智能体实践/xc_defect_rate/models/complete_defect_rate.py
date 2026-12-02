from collections import defaultdict

from dateutil.relativedelta import relativedelta

from odoo import models, fields, api
from datetime import datetime


class CompleteDefectRate(models.Model):
    _name = 'complete.defect.rate'
    _description = '整机故障返还率'

    model = fields.Char(string='产品类别')
    sales_num = fields.Integer(string='近12个月当月在保数量和')
    repair_num = fields.Integer(string='近12个月报修确认故障整机量')
    complete_rate = fields.Char(string='整机返还率')

    @api.model
    def search_read(self, domain=None, fields=None, offset=0, limit=None, order=None):
        searchParams = self.env.context.get('searchParams')
        start_time = searchParams.get('start_time')
        # 先查询出所有整机的SN号
        results = self.select_sales_sql(start_time)

        cursor = self._cr
        kp_sn_set = set()
        kp_total_sales_count = 0
        st_sn_set = set()
        st_total_sales_count = 0

        for row in results:
            if row[1] == '鲲鹏服务器':
                complete_sn_list = row[3]  # 这是一个列表
                kp_sn_set.update(complete_sn_list)
                kp_total_sales_count += row[2]
            if row[1] == '昇腾服务器':
                complete_sn_list = row[3]  # 这是一个列表
                st_sn_set.update(complete_sn_list)
                st_total_sales_count += row[2]

        kp_sn_list = list(kp_sn_set)
        st_sn_list = list(st_sn_set)
        server_sn_list = kp_sn_list + st_sn_list
        server_total_sales_count = kp_total_sales_count + st_total_sales_count

        end_repair_time = datetime.strptime(start_time, '%Y-%m-%d')
        start_repair_time = (end_repair_time - relativedelta(years=1)).strftime('%Y-%m-%d')
        end_repair_time = end_repair_time.strftime('%Y-%m-%d')
        kp_sn_list_str = ', '.join(f"'{sn}'" for sn in kp_sn_list)
        st_sn_list_str = ', '.join(f"'{sn}'" for sn in st_sn_list)
        server_sn_list_str = ', '.join(f"'{sn}'" for sn in server_sn_list)
        if kp_sn_list_str:
            kp_sql_repair = f'''
            SELECT count(1)
            FROM compute_product_report cr LEFT JOIN sn_service_complete_info si ON cr."field_G59Xd__c" = si.complete_sn
            WHERE "field_G59Xd__c" IN ({kp_sn_list_str})
              AND create_time BETWEEN '{start_repair_time}' AND '{end_repair_time}'
              AND field_7v131__c = '5rguxPdg3'
              AND bjmc NOT IN ('SSD', 'HDD')
              AND csjl = '故障件确认故障'
              AND gys = '华为'
              AND cr.create_time < si.maintenance_service_end_date
            '''
            cursor.execute(kp_sql_repair)
            kp_repair_count = cursor.fetchone()[0]
        else:
            kp_repair_count = 0
        if st_sn_list_str:
            st_sql_repair = f'''
            SELECT count(1)
            FROM compute_product_report cr LEFT JOIN sn_service_complete_info si ON cr."field_G59Xd__c" = si.complete_sn
            WHERE "field_G59Xd__c" IN ({st_sn_list_str})
              AND create_time BETWEEN '{start_repair_time}' AND '{end_repair_time}'
              AND field_7v131__c = '5rguxPdg3'
              AND bjmc NOT IN ('SSD', 'HDD')
              AND csjl = '故障件确认故障'
              AND gys = '华为'
              AND cr.create_time < si.maintenance_service_end_date
            '''
            cursor.execute(st_sql_repair)
            st_repair_count = cursor.fetchone()[0]
        else:
            st_repair_count = 0
        if server_sn_list_str:
            server_sql_repair = f'''
            SELECT count(1)
            FROM compute_product_report cr LEFT JOIN sn_service_complete_info si ON cr."field_G59Xd__c" = si.complete_sn
            WHERE "field_G59Xd__c" IN ({server_sn_list_str})
              AND create_time BETWEEN '{start_repair_time}' AND '{end_repair_time}'
              AND field_7v131__c = '5rguxPdg3'
              AND bjmc NOT IN ('SSD', 'HDD')
              AND csjl = '故障件确认故障'
              AND gys = '华为'
              AND cr.create_time < si.maintenance_service_end_date
            '''
            cursor.execute(server_sql_repair)
            server_repair_count = cursor.fetchone()[0]
        else:
            server_repair_count = 0

        # 计算利率
        kp_rate = (kp_repair_count / kp_total_sales_count) * 12 if kp_total_sales_count > 0 else 0
        kp_defect_rate_percentage = f"{kp_rate * 100:.3f}%" if kp_rate else "0.00%"
        kp_record = {
            'model': '鲲鹏服务器',
            'sales_num': kp_total_sales_count,
            'repair_num': kp_repair_count,
            'complete_rate': kp_defect_rate_percentage,
        }
        st_rate = (st_repair_count / st_total_sales_count) * 12 if st_total_sales_count > 0 else 0
        st_defect_rate_percentage = f"{st_rate * 100:.3f}%" if st_rate else "0.00%"
        st_record = {
            'model': '昇腾服务器',
            'sales_num': st_total_sales_count,
            'repair_num': st_repair_count,
            'complete_rate': st_defect_rate_percentage,
        }
        server_rate = (server_repair_count / server_total_sales_count) * 12 if server_total_sales_count > 0 else 0
        server_defect_rate_percentage = f"{server_rate * 100:.3f}%" if server_rate else "0.00%"
        server_record = {
            'model': '鲲鹏/昇腾服务器',
            'sales_num': server_total_sales_count,
            'repair_num': server_repair_count,
            'complete_rate': server_defect_rate_percentage,
            }
        records = []
        records.append(kp_record)
        records.append(st_record)
        records.append(server_record)
        for index, record in enumerate(records):
            record['id'] = int(index + 1)  # 使用唯一字段作为标识符
        # 返回结果
        return records

    @api.model
    def fields_get(self, allfields=None, attributes=None):
        remove_fields = ['create_uid', 'create_date', 'write_uid', 'write_date', 'ID', 'sales_num', 'repair_num', 'complete_rate']
        res = super(CompleteDefectRate, self).fields_get(allfields, attributes)
        for field in res.keys():
            res[field]['sortable'] = False
            if field in remove_fields:
                res[field]['searchable'] = False
        return res


    def get_same_day_of_previous_months(self, date_str):
        # 将输入字符串转换为日期对象
        input_date = datetime.strptime(date_str, '%Y-%m-%d')

        # 初始化一个列表来保存结果
        same_days = [date_str]

        # 遍历过去11个月并格式化为字符串
        for _ in range(11):
            # 计算上一个月的同一天
            previous_month = input_date - relativedelta(months=1)
            same_days.append(previous_month.strftime('%Y-%m-%d'))
            # 更新input_date为上一个月的同一天
            input_date = previous_month

        return same_days

    # 将销量的查询sql语句封装成方法
    def select_sales_sql(self, start_time):
        time_list = self.get_same_day_of_previous_months(start_time)
        date_ranges_sql = ' UNION ALL SELECT '.join([f"'{date}'::DATE" for date in time_list])
        # 构建完整的SQL查询
        sql_query = f"""
                WITH date_ranges AS (
                    SELECT {date_ranges_sql}
                ),
                complete_sn_list AS (
                    SELECT DISTINCT 
                        complete_sn, 
                        "date",
                        CASE 
                            WHEN complete_model LIKE '%KunTai R%' OR complete_model LIKE '%KunTai RK%' OR complete_model LIKE '%华科凌云 HK%' 
                                OR complete_model LIKE '%KunTaiR%' OR complete_model LIKE '%KUNTAI R%' OR model LIKE '2U%' OR model LIKE '4U%' THEN '鲲鹏服务器'
                            WHEN complete_model LIKE '%KunTai A%' OR model LIKE 'A%' THEN '昇腾服务器'
                            ELSE '其他'
                        END AS model_type
                    FROM 
                        sn_service_complete_info
                    JOIN
                        date_ranges ON deliver_time <= "date" AND maintenance_service_end_date >= "date"
                    WHERE 
                        del_flag != '1' and deliver_time <= '2024-11-20'
                ),
                in_warranty_info AS (
                    SELECT
                        "date",
                        model_type,
                        COUNT(*) AS in_warranty_count 
                    FROM
                        sn_service_complete_info
                    JOIN
                        date_ranges ON deliver_time <= "date" AND maintenance_service_end_date >= "date"
                    JOIN
                        complete_sn_list USING ("date", complete_sn)
                    WHERE
                        del_flag != '1' and deliver_time <= '2024-11-20'
                    GROUP BY
                        "date",
                        model_type
                )
                SELECT
                    "date",
                    model_type,
                    in_warranty_count,
                    ARRAY_AGG(complete_sn) AS complete_sn_list 
                FROM
                    in_warranty_info
                    LEFT JOIN complete_sn_list USING ("date", model_type) 
                GROUP BY
                    "date",
                    model_type,
                    in_warranty_count 
                ORDER BY
                    "date",
                    model_type;
                """
        cursor = self._cr
        cursor.execute(sql_query)
        results = cursor.fetchall()
        return results

    # 导出分子数据
    def export_server_data(self, flag, start_time):
        # 获取各服务器的总数据
        results = self.select_sales_sql(start_time)
        kp_sn_set = set()
        st_sn_set = set()
        # server_sn_set = set()
        for row in results:
            if row[1] == '鲲鹏服务器':
                kp_sn_set.update(row[3])
            if row[1] == '昇腾服务器':
                st_sn_set.update(row[3])
            # 所有服务器的数据
            # server_sn_set.update(row[3])
        kp_sn_list = list(kp_sn_set)
        st_sn_list = list(st_sn_set)
        # server_sn_list = list(server_sn_set)

        kp_sn_list_str = ', '.join(f"'{sn}'" for sn in kp_sn_list)
        st_sn_list_str = ', '.join(f"'{sn}'" for sn in st_sn_list)
        # server_sn_list_str = ', '.join(f"'{sn}'" for sn in server_sn_list)
        # 设置查询的时间区间
        end_repair_time = datetime.strptime(start_time, '%Y-%m-%d')
        start_repair_time = (end_repair_time - relativedelta(years=1)).strftime('%Y-%m-%d')
        end_repair_time = end_repair_time.strftime('%Y-%m-%d')

        record_data = []
        if "鲲鹏服务器" in flag:
            kp_sql = f"""
                SELECT cr.*,'鲲鹏服务器' as model_type
                FROM compute_product_report cr LEFT JOIN sn_service_complete_info si ON cr."field_G59Xd__c" = si.complete_sn
                WHERE "field_G59Xd__c" IN ({kp_sn_list_str})
                  AND create_time BETWEEN '{start_repair_time}' AND '{end_repair_time}'
                  AND field_7v131__c = '5rguxPdg3'
                  AND bjmc NOT IN ('SSD', 'HDD')
                  AND csjl = '故障件确认故障'
                  AND gys = '华为'
                  AND cr.create_time < si.maintenance_service_end_date
            """
            self._cr.execute(kp_sql)
            kp_data = self._cr.dictfetchall()
            record_data.extend(kp_data)
        if "昇腾服务器" in flag:
            st_sql = f"""
                SELECT cr.*,'昇腾服务器' as model_type
                FROM compute_product_report cr LEFT JOIN sn_service_complete_info si ON cr."field_G59Xd__c" = si.complete_sn
                WHERE "field_G59Xd__c" IN ({st_sn_list_str})
                  AND create_time BETWEEN '{start_repair_time}' AND '{end_repair_time}'
                  AND field_7v131__c = '5rguxPdg3'
                  AND bjmc NOT IN ('SSD', 'HDD')
                  AND csjl = '故障件确认故障'
                  AND gys = '华为'
                  AND cr.create_time < si.maintenance_service_end_date
            """
            self._cr.execute(st_sql)
            st_data = self._cr.dictfetchall()
            record_data.extend(st_data)
        return record_data
