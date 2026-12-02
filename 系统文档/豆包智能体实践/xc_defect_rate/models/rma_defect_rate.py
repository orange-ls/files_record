from collections import defaultdict

from dateutil.relativedelta import relativedelta

from odoo import models, fields, api
from datetime import datetime

class RmaDefectRate(models.Model):
    _name = 'rma.defect.rate'
    _description = 'RMA返还率'

    prod_type = fields.Char(string='类别')
    delivery_year = fields.Char(string='交付年')
    sale_total = fields.Char(string='年销售存量')
    one_year_rma = fields.Char(string='1年RMA率')
    two_year_rma = fields.Char(string='2年RMA率')
    three_year_rma = fields.Char(string='3年RMA率')
    four_year_rma = fields.Char(string='4年RMA率')
    five_year_rma = fields.Char(string='5年RMA率')



    @api.model
    def fields_get(self, allfields=None, attributes=None):
        remove_fields = ['create_uid', 'create_date', 'write_uid', 'write_date', 'ID', 'sales_num', 'repair_num', 'complete_rate']
        res = super(RmaDefectRate, self).fields_get(allfields, attributes)
        for field in res.keys():
            res[field]['sortable'] = False
            if field in remove_fields:
                res[field]['searchable'] = False
        return res

    @api.model
    def search_read(self, domain=None, fields=None, offset=0, limit=None, order=None):
        # 获取选择的时间范围
        searchParams = self.env.context.get('searchParams')
        start_time = searchParams.get('start_time')
        end_time = searchParams.get('end_time')
        select_date_total = 0
        select_date_set = set()
        select_date_list = []
        kp_select_date = 0
        kp_select_date_set = set()
        kp_select_date_list = []
        st_select_date = 0
        st_select_date_set = set()
        st_select_date_list = []

        # 服务器类别
        one_year_total = 0
        one_year_set = set()
        one_year_list = []
        two_year_total = 0
        two_year_set = set()
        two_year_list = []
        three_year_total = 0
        three_year_set = set()
        three_year_list = []
        four_year_total = 0
        four_year_set = set()
        four_year_list = []
        five_year_total = 0
        five_year_set = set()
        five_year_list = []
        six_year_total = 0
        six_year_set = set()
        six_year_list = []

        # 鲲鹏服务器类别
        kp_one_year = 0
        kp_two_year = 0
        kp_three_year = 0
        kp_four_year = 0
        kp_five_year = 0
        kp_six_year = 0
        kp_one_year_set = set()
        kp_one_year_list = []
        kp_two_year_set = set()
        kp_two_year_list = []
        kp_three_year_set = set()
        kp_three_year_list = []
        kp_four_year_set = set()
        kp_four_year_list = []
        kp_five_year_set = set()
        kp_five_year_list = []
        kp_six_year_set = set()
        kp_six_year_list = []

        # 昇腾服务器类别
        st_one_year = 0
        st_two_year = 0
        st_three_year = 0
        st_four_year = 0
        st_five_year = 0
        st_six_year = 0
        st_one_year_set = set()
        st_one_year_list = []
        st_two_year_set = set()
        st_two_year_list = []
        st_three_year_set = set()
        st_three_year_list = []
        st_four_year_set = set()
        st_four_year_list = []
        st_five_year_set = set()
        st_five_year_list = []
        st_six_year_set = set()
        st_six_year_list = []

        year_list = [{'year': '2021', 'server_set': one_year_set, 'server_list': one_year_list, 'kp_set': kp_one_year_set, 'kp_list': kp_one_year_list, 'st_set': st_one_year_set, 'st_list': st_one_year_list},
                     {'year': '2022', 'server_set': two_year_set, 'server_list': two_year_list, 'kp_set': kp_two_year_set, 'kp_list': kp_two_year_list, 'st_set': st_two_year_set, 'st_list': st_two_year_list},
                     {'year': '2023', 'server_set': three_year_set, 'server_list': three_year_list, 'kp_set': kp_three_year_set, 'kp_list': kp_three_year_list, 'st_set': st_three_year_set, 'st_list': st_three_year_list},
                     {'year': '2024', 'server_set': four_year_set, 'server_list': four_year_list, 'kp_set': kp_four_year_set, 'kp_list': kp_four_year_list, 'st_set': st_four_year_set, 'st_list': st_four_year_list},
                     {'year': '2025', 'server_set': five_year_set, 'server_list': five_year_list, 'kp_set': kp_five_year_set, 'kp_list': kp_five_year_list, 'st_set': st_five_year_set, 'st_list': st_five_year_list},
                     {'year': '2026', 'server_set': six_year_set, 'server_list': six_year_list, 'kp_set': kp_six_year_set, 'kp_list': kp_six_year_list, 'st_set': st_six_year_set, 'st_list': st_six_year_list}]

        # 从溯源系统 服务器整机存量表中获取数据（分母）
        for year in year_list:
            sql_query = f'''
                SELECT DISTINCT 
                    complete_sn,
                    CASE
                    WHEN complete_model LIKE '%KunTai R%' OR complete_model LIKE '%KunTai RK%' OR complete_model LIKE '%华科凌云 HK%' 
                        OR complete_model LIKE '%KunTaiR%' OR complete_model LIKE '%KUNTAI R%' OR model LIKE '2U%' OR model LIKE '4U%' THEN '鲲鹏服务器'
                    WHEN complete_model LIKE '%KunTai A%' OR model LIKE 'A%' THEN '昇腾服务器'
                    ELSE '其他'
                    END AS model_type
                FROM 
                    sn_service_complete_info
                WHERE 
                    del_flag != '1' and EXTRACT(YEAR FROM deliver_time) = '{year["year"]}'
            '''
            self.env.cr.execute(sql_query)
            result = self.env.cr.dictfetchall()

            for row in result:
                year['server_set'].add(row['complete_sn'])
                if row['model_type'] == '鲲鹏服务器':
                    year['kp_set'].add(row['complete_sn'])
                elif row['model_type'] == '昇腾服务器':
                    year['st_set'].add(row['complete_sn'])
                else:
                    continue
            # 将去重后的整机sn加入到对应的列表中
            year['server_list'].extend(list(year['server_set']))
            year['kp_list'].extend(list(year['kp_set']))
            year['st_list'].extend(list(year['st_set']))

            # # 计算各年份的服务器数量
            # sql_total_num = f'''
            #     SELECT
            #         COUNT(DISTINCT complete_sn) AS total_num
            #     FROM
            #         sn_service_complete_info
            #     WHERE
            #         del_flag != '1' and EXTRACT(YEAR FROM deliver_time) = '{year["year"]}'
            #     '''
            # self.env.cr.execute(sql_total_num)
            # total_num = self.env.cr.fetchone()[0]

            if year['year'] == '2021':
                one_year_total = len(year['server_list'])
                kp_one_year = len(year['kp_list'])
                st_one_year = len(year['st_list'])
                continue
            elif year['year'] == '2022':
                two_year_total = len(year['server_list'])
                kp_two_year = len(year['kp_list'])
                st_two_year = len(year['st_list'])
                continue
            elif year['year'] == '2023':
                three_year_total = len(year['server_list'])
                kp_three_year = len(year['kp_list'])
                st_three_year = len(year['st_list'])
                continue
            elif year['year'] == '2024':
                four_year_total = len(year['server_list'])
                kp_four_year = len(year['kp_list'])
                st_four_year = len(year['st_list'])
                continue
            elif year['year'] == '2025':
                five_year_total = len(year['server_list'])
                kp_five_year = len(year['kp_list'])
                st_five_year = len(year['st_list'])
                continue
            elif year['year'] == '2026':
                six_year_total = len(year['server_list'])
                kp_six_year = len(year['kp_list'])
                st_six_year = len(year['st_list'])
                continue

        # 计算选定时间段的分母
        sql_select_date = f'''
                        SELECT DISTINCT
                            complete_sn,
                            CASE
                    WHEN complete_model LIKE '%KunTai R%' OR complete_model LIKE '%KunTai RK%' OR complete_model LIKE '%华科凌云 HK%' 
                        OR complete_model LIKE '%KunTaiR%' OR complete_model LIKE '%KUNTAI R%' OR model LIKE '2U%' OR model LIKE '4U%' THEN '鲲鹏服务器'
                    WHEN complete_model LIKE '%KunTai A%' OR model LIKE 'A%' THEN '昇腾服务器'
                    ELSE '其他'
                            END AS model_type
                        FROM
                            sn_service_complete_info
                        WHERE
                            del_flag != '1' and deliver_time between '{start_time}' and  '{end_time}'
                    '''
        self.env.cr.execute(sql_select_date)
        select_date_result = self.env.cr.dictfetchall()

        for sdr in select_date_result:
            select_date_set.add(sdr['complete_sn'])
            if sdr['model_type'] == '鲲鹏服务器':
                kp_select_date_set.add(sdr['complete_sn'])
            elif sdr['model_type'] == '昇腾服务器':
                st_select_date_set.add(sdr['complete_sn'])
            else:
                continue

        select_date_list = list(select_date_set)
        kp_select_date_list = list(kp_select_date_set)
        st_select_date_list = list(st_select_date_set)
        select_date_total = len(select_date_list)
        kp_select_date = len(kp_select_date_list)
        st_select_date = len(st_select_date_list)

        # 从计算收发报表中获取数据（分子）
        one_one_rma = 0
        one_two_rma = 0
        one_three_rma = 0
        one_four_rma = 0
        one_five_rma = 0

        two_one_rma = 0
        two_two_rma = 0
        two_three_rma = 0
        two_four_rma = 0
        two_five_rma = 0

        three_one_rma = 0
        three_two_rma = 0
        three_three_rma = 0
        three_four_rma = 0
        three_five_rma = 0

        four_one_rma = 0
        four_two_rma = 0
        four_three_rma = 0
        four_four_rma = 0
        four_five_rma = 0

        five_one_rma = 0
        five_two_rma = 0
        five_three_rma = 0
        five_four_rma = 0
        five_five_rma = 0

        six_one_rma = 0
        six_two_rma = 0
        six_three_rma = 0
        six_four_rma = 0
        six_five_rma = 0

        select_one_rma = 0
        select_two_rma = 0
        select_three_rma = 0
        select_four_rma = 0
        select_five_rma = 0

        kp_one_one_rma = 0
        kp_one_two_rma = 0
        kp_one_three_rma = 0
        kp_one_four_rma = 0
        kp_one_five_rma = 0

        kp_two_one_rma = 0
        kp_two_two_rma = 0
        kp_two_three_rma = 0
        kp_two_four_rma = 0
        kp_two_five_rma = 0

        kp_three_one_rma = 0
        kp_three_two_rma = 0
        kp_three_three_rma = 0
        kp_three_four_rma = 0
        kp_three_five_rma = 0

        kp_four_one_rma = 0
        kp_four_two_rma = 0
        kp_four_three_rma = 0
        kp_four_four_rma = 0
        kp_four_five_rma = 0

        kp_five_one_rma = 0
        kp_five_two_rma = 0
        kp_five_three_rma = 0
        kp_five_four_rma = 0
        kp_five_five_rma = 0

        kp_six_one_rma = 0
        kp_six_two_rma = 0
        kp_six_three_rma = 0
        kp_six_four_rma = 0
        kp_six_five_rma = 0

        kp_select_one_rma = 0
        kp_select_two_rma = 0
        kp_select_three_rma = 0
        kp_select_four_rma = 0
        kp_select_five_rma = 0

        st_one_one_rma = 0
        st_one_two_rma = 0
        st_one_three_rma = 0
        st_one_four_rma = 0
        st_one_five_rma = 0

        st_two_one_rma = 0
        st_two_two_rma = 0
        st_two_three_rma = 0
        st_two_four_rma = 0
        st_two_five_rma = 0

        st_three_one_rma = 0
        st_three_two_rma = 0
        st_three_three_rma = 0
        st_three_four_rma = 0
        st_three_five_rma = 0

        st_four_one_rma = 0
        st_four_two_rma = 0
        st_four_three_rma = 0
        st_four_four_rma = 0
        st_four_five_rma = 0

        st_five_one_rma = 0
        st_five_two_rma = 0
        st_five_three_rma = 0
        st_five_four_rma = 0
        st_five_five_rma = 0

        st_six_one_rma = 0
        st_six_two_rma = 0
        st_six_three_rma = 0
        st_six_four_rma = 0
        st_six_five_rma = 0

        st_select_one_rma = 0
        st_select_two_rma = 0
        st_select_three_rma = 0
        st_select_four_rma = 0
        st_select_five_rma = 0

        # 获取服务器的分子
        molecular_year = ['2021', '2022', '2023', '2024', '2025', '2026']
        for year in molecular_year:
            one_year_molecular = 0
            two_year_molecular = 0
            three_year_molecular = 0
            four_year_molecular = 0
            five_year_molecular = 0

            kp_one_year_molecular = 0
            kp_two_year_molecular = 0
            kp_three_year_molecular = 0
            kp_four_year_molecular = 0
            kp_five_year_molecular = 0

            st_one_year_molecular = 0
            st_two_year_molecular = 0
            st_three_year_molecular = 0
            st_four_year_molecular = 0
            st_five_year_molecular = 0
            for days in range(1, 6):
                server_molecular = get_molecular_sql(self, year, days, "")
                kp_molecular = get_molecular_sql(self, year,  days, "WHERE model LIKE '2U%' OR model LIKE '4U%'")
                st_molecular = get_molecular_sql(self, year, days, "WHERE model LIKE 'A%'")
                if days == 1:
                    one_year_molecular = server_molecular
                    kp_one_year_molecular = kp_molecular
                    st_one_year_molecular = st_molecular
                elif days == 2:
                    two_year_molecular = server_molecular
                    kp_two_year_molecular = kp_molecular
                    st_two_year_molecular = st_molecular
                elif days == 3:
                    three_year_molecular = server_molecular
                    kp_three_year_molecular = kp_molecular
                    st_three_year_molecular = st_molecular
                elif days == 4:
                    four_year_molecular = server_molecular
                    kp_four_year_molecular = kp_molecular
                    st_four_year_molecular = st_molecular
                elif days == 5:
                    five_year_molecular = server_molecular
                    kp_five_year_molecular = kp_molecular
                    st_five_year_molecular = st_molecular
            # 计算各年份的RMA率
            if year == '2021' and one_year_total != 0:
                one_one_rma = f"{(one_year_molecular / one_year_total) * 100:.3f}%"
                one_two_rma = f"{(two_year_molecular / one_year_total) * 100:.3f}%"
                one_three_rma = f"{(three_year_molecular / one_year_total) * 100:.3f}%"
                one_four_rma = f"{(four_year_molecular / one_year_total) * 100:.3f}%"
                one_five_rma = f"{(five_year_molecular / one_year_total) * 100:.3f}%"

                kp_one_one_rma = f"{(kp_one_year_molecular / one_year_total) * 100:.3f}%"
                kp_one_two_rma = f"{(kp_two_year_molecular / one_year_total) * 100:.3f}%"
                kp_one_three_rma = f"{(kp_three_year_molecular / one_year_total) * 100:.3f}%"
                kp_one_four_rma = f"{(kp_four_year_molecular / one_year_total) * 100:.3f}%"
                kp_one_five_rma = f"{(kp_five_year_molecular / one_year_total) * 100:.3f}%"

                st_one_one_rma = f"{(st_one_year_molecular / one_year_total) * 100:.3f}%"
                st_one_two_rma = f"{(st_two_year_molecular / one_year_total) * 100:.3f}%"
                st_one_three_rma = f"{(st_three_year_molecular / one_year_total) * 100:.3f}%"
                st_one_four_rma = f"{(st_four_year_molecular / one_year_total) * 100:.3f}%"
                st_one_five_rma = f"{(st_five_year_molecular / one_year_total) * 100:.3f}%"
            elif year == '2022' and two_year_total != 0:
                two_one_rma = f"{(one_year_molecular / two_year_total) * 100:.3f}%"
                two_two_rma = f"{(two_year_molecular / two_year_total) * 100:.3f}%"
                two_three_rma = f"{(three_year_molecular / two_year_total) * 100:.3f}%"
                two_four_rma = f"{(four_year_molecular / two_year_total) * 100:.3f}%"
                two_five_rma = f"{(five_year_molecular / two_year_total) * 100:.3f}%"

                kp_two_one_rma = f"{(kp_one_year_molecular / two_year_total) * 100:.3f}%"
                kp_two_two_rma = f"{(kp_two_year_molecular / two_year_total) * 100:.3f}%"
                kp_two_three_rma = f"{(kp_three_year_molecular / two_year_total) * 100:.3f}%"
                kp_two_four_rma = f"{(kp_four_year_molecular / two_year_total) * 100:.3f}%"
                kp_two_five_rma = f"{(kp_five_year_molecular / two_year_total) * 100:.3f}%"

                st_two_one_rma = f"{(st_one_year_molecular / two_year_total) * 100:.3f}%"
                st_two_two_rma = f"{(st_two_year_molecular / two_year_total) * 100:.3f}%"
                st_two_three_rma = f"{(st_three_year_molecular / two_year_total) * 100:.3f}%"
                st_two_four_rma = f"{(st_four_year_molecular / two_year_total) * 100:.3f}%"
                st_two_five_rma = f"{(st_five_year_molecular / two_year_total) * 100:.3f}%"
            elif year == '2023' and three_year_total != 0:
                three_one_rma = f"{(one_year_molecular / three_year_total) * 100:.3f}%"
                three_two_rma = f"{(two_year_molecular / three_year_total) * 100:.3f}%"
                three_three_rma = f"{(three_year_molecular / three_year_total) * 100:.3f}%"
                three_four_rma = f"{(four_year_molecular / three_year_total) * 100:.3f}%"
                three_five_rma = f"{(five_year_molecular / three_year_total) * 100:.3f}%"

                kp_three_one_rma = f"{(kp_one_year_molecular / three_year_total) * 100:.3f}%"
                kp_three_two_rma = f"{(kp_two_year_molecular / three_year_total) * 100:.3f}%"
                kp_three_three_rma = f"{(kp_three_year_molecular / three_year_total) * 100:.3f}%"
                kp_three_four_rma = f"{(kp_four_year_molecular / three_year_total) * 100:.3f}%"
                kp_three_five_rma = f"{(kp_five_year_molecular / three_year_total) * 100:.3f}%"

                st_three_one_rma = f"{(st_one_year_molecular / three_year_total) * 100:.3f}%"
                st_three_two_rma = f"{(st_two_year_molecular / three_year_total) * 100:.3f}%"
                st_three_three_rma = f"{(st_three_year_molecular / three_year_total) * 100:.3f}%"
                st_three_four_rma = f"{(st_four_year_molecular / three_year_total) * 100:.3f}%"
                st_three_five_rma = f"{(st_five_year_molecular / three_year_total) * 100:.3f}%"
            elif year == '2024' and four_year_total != 0:
                four_one_rma = f"{(one_year_molecular / four_year_total) * 100:.3f}%"
                four_two_rma = f"{(two_year_molecular / four_year_total) * 100:.3f}%"
                four_three_rma = f"{(three_year_molecular / four_year_total) * 100:.3f}%"
                four_four_rma = f"{(four_year_molecular / four_year_total) * 100:.3f}%"
                four_five_rma = f"{(five_year_molecular / four_year_total) * 100:.3f}%"

                kp_four_one_rma = f"{(kp_one_year_molecular / four_year_total) * 100:.3f}%"
                kp_four_two_rma = f"{(kp_two_year_molecular / four_year_total) * 100:.3f}%"
                kp_four_three_rma = f"{(kp_three_year_molecular / four_year_total) * 100:.3f}%"
                kp_four_four_rma = f"{(kp_four_year_molecular / four_year_total) * 100:.3f}%"
                kp_four_five_rma = f"{(kp_five_year_molecular / four_year_total) * 100:.3f}%"

                st_four_one_rma = f"{(st_one_year_molecular / four_year_total) * 100:.3f}%"
                st_four_two_rma = f"{(st_two_year_molecular / four_year_total) * 100:.3f}%"
                st_four_three_rma = f"{(st_three_year_molecular / four_year_total) * 100:.3f}%"
                st_four_four_rma = f"{(st_four_year_molecular / four_year_total) * 100:.3f}%"
                st_four_five_rma = f"{(st_five_year_molecular / four_year_total) * 100:.3f}%"
            elif year == '2025' and five_year_total != 0:
                five_one_rma = f"{(one_year_molecular / five_year_total) * 100:.3f}%"
                five_two_rma = f"{(two_year_molecular / five_year_total) * 100:.3f}%"
                five_three_rma = f"{(three_year_molecular / five_year_total) * 100:.3f}%"
                five_four_rma = f"{(four_year_molecular / five_year_total) * 100:.3f}%"
                five_five_rma = f"{(five_year_molecular / five_year_total) * 100:.3f}%"

                kp_five_one_rma = f"{(kp_one_year_molecular / five_year_total) * 100:.3f}%"
                kp_five_two_rma = f"{(kp_two_year_molecular / five_year_total) * 100:.3f}%"
                kp_five_three_rma = f"{(kp_three_year_molecular / five_year_total) * 100:.3f}%"
                kp_five_four_rma = f"{(kp_four_year_molecular / five_year_total) * 100:.3f}%"
                kp_five_five_rma = f"{(kp_five_year_molecular / five_year_total) * 100:.3f}%"

                st_five_one_rma = f"{(st_one_year_molecular / five_year_total) * 100:.3f}%"
                st_five_two_rma = f"{(st_two_year_molecular / five_year_total) * 100:.3f}%"
                st_five_three_rma = f"{(st_three_year_molecular / five_year_total) * 100:.3f}%"
                st_five_four_rma = f"{(st_four_year_molecular / five_year_total) * 100:.3f}%"
                st_five_five_rma = f"{(st_five_year_molecular / five_year_total) * 100:.3f}%"
            elif year == '2026' and six_year_total != 0:
                six_one_rma = f"{(one_year_molecular / six_year_total) * 100:.3f}%"
                six_two_rma = f"{(two_year_molecular / six_year_total) * 100:.3f}%"
                six_three_rma = f"{(three_year_molecular / six_year_total) * 100:.3f}%"
                six_four_rma = f"{(four_year_molecular / six_year_total) * 100:.3f}%"
                six_five_rma = f"{(five_year_molecular / six_year_total) * 100:.3f}%"

                kp_six_one_rma = f"{(kp_one_year_molecular / six_year_total) * 100:.3f}%"
                kp_six_two_rma = f"{(kp_two_year_molecular / six_year_total) * 100:.3f}%"
                kp_six_three_rma = f"{(kp_three_year_molecular / six_year_total) * 100:.3f}%"
                kp_six_four_rma = f"{(kp_four_year_molecular / six_year_total) * 100:.3f}%"
                kp_six_five_rma = f"{(kp_five_year_molecular / six_year_total) * 100:.3f}%"

                st_six_one_rma = f"{(st_one_year_molecular / six_year_total) * 100:.3f}%"
                st_six_two_rma = f"{(st_two_year_molecular / six_year_total) * 100:.3f}%"
                st_six_three_rma = f"{(st_three_year_molecular / six_year_total) * 100:.3f}%"
                st_six_four_rma = f"{(st_four_year_molecular / six_year_total) * 100:.3f}%"
                st_six_five_rma = f"{(st_five_year_molecular / six_year_total) * 100:.3f}%"

        # 获取指定时间区间的分子
        for days in range(1, 6):
            server_molecular = select_get_molecular_sql(self, start_time, end_time, days, "")
            kp_server_molecular = select_get_molecular_sql(self, start_time, end_time, days, "WHERE model LIKE '2U%' OR model LIKE '4U%'")
            st_server_molecular = select_get_molecular_sql(self, start_time, end_time, days, "WHERE model LIKE 'A%'")
            if days == 1:
                select_one_rma = f"{(server_molecular / select_date_total) * 100:.3f}%" if select_date_total != 0 else 0
                kp_select_one_rma = f"{(kp_server_molecular / kp_select_date) * 100:.3f}%" if kp_select_date != 0 else 0
                st_select_one_rma = f"{(st_server_molecular / st_select_date) * 100:.3f}%" if st_select_date != 0 else 0
            elif days == 2:
                select_two_rma = f"{(server_molecular / select_date_total) * 100:.3f}%" if select_date_total != 0 else 0
                kp_select_two_rma = f"{(kp_server_molecular / kp_select_date) * 100:.3f}%" if kp_select_date != 0 else 0
                st_select_two_rma = f"{(st_server_molecular / st_select_date) * 100:.3f}%" if st_select_date != 0 else 0
            elif days == 3:
                select_three_rma = f"{(server_molecular / select_date_total) * 100:.3f}%" if select_date_total != 0 else 0
                kp_select_three_rma = f"{(kp_server_molecular / kp_select_date) * 100:.3f}%" if kp_select_date != 0 else 0
                st_select_three_rma = f"{(st_server_molecular / st_select_date) * 100:.3f}%" if st_select_date != 0 else 0
            elif days == 4:
                select_four_rma = f"{(server_molecular / select_date_total) * 100:.3f}%" if select_date_total != 0 else 0
                kp_select_four_rma = f"{(kp_server_molecular / kp_select_date) * 100:.3f}%" if kp_select_date != 0 else 0
                st_select_four_rma = f"{(st_server_molecular / st_select_date) * 100:.3f}%" if st_select_date != 0 else 0
            elif days == 5:
                select_five_rma = f"{(server_molecular / select_date_total) * 100:.3f}%" if select_date_total != 0 else 0
                kp_select_five_rma = f"{(kp_server_molecular / kp_select_date) * 100:.3f}%" if kp_select_date != 0 else 0
                st_select_five_rma = f"{(st_server_molecular / st_select_date) * 100:.3f}%" if st_select_date != 0 else 0

        # 组装数据
        data = [
            {'prod_type': '服务器',
                'delivery_year': '2021',
                'sale_total': f'{one_year_total}',
                'one_year_rma': f'{one_one_rma}',
                'two_year_rma': f'{one_two_rma}',
                'three_year_rma': f'{one_three_rma}',
                'four_year_rma': f'{one_four_rma}',
                'five_year_rma': f'{one_five_rma}'},
            {'prod_type': '服务器',
                'delivery_year': '2022',
                'sale_total': f'{two_year_total}',
                'one_year_rma': f'{two_one_rma}',
                'two_year_rma': f'{two_two_rma}',
                'three_year_rma': f'{two_three_rma}',
                'four_year_rma': f'{two_four_rma}',
                'five_year_rma': f'{two_five_rma}'},
            {'prod_type': '服务器',
                'delivery_year': '2023',
                'sale_total': f'{three_year_total}',
                'one_year_rma': f'{three_one_rma}',
                'two_year_rma': f'{three_two_rma}',
                'three_year_rma': f'{three_three_rma}',
                'four_year_rma': f'{three_four_rma}',
                'five_year_rma': f'{three_five_rma}'},
            {'prod_type': '服务器',
                'delivery_year': '2024',
                'sale_total': f'{four_year_total}',
                'one_year_rma': f'{four_one_rma}',
                'two_year_rma': f'{four_two_rma}',
                'three_year_rma': f'{four_three_rma}',
                'four_year_rma': f'{four_four_rma}',
                'five_year_rma': f'{four_five_rma}'},
            {'prod_type': '服务器',
                'delivery_year': '2025',
                'sale_total': f'{five_year_total}',
                'one_year_rma': f'{five_one_rma}',
                'two_year_rma': f'{five_two_rma}',
                'three_year_rma': f'{five_three_rma}',
                'four_year_rma': f'{five_four_rma}',
                'five_year_rma': f'{five_five_rma}'},
            {'prod_type': '服务器',
                'delivery_year': '2026',
                'sale_total': f'{six_year_total}',
                'one_year_rma': f'{six_one_rma}',
                'two_year_rma': f'{six_two_rma}',
                'three_year_rma': f'{six_three_rma}',
                'four_year_rma': f'{six_four_rma}',
                'five_year_rma': f'{six_five_rma}'},
            {'prod_type': '服务器',
                'delivery_year': f'{start_time}至{end_time}',
                'sale_total': f'{select_date_total}',
                'one_year_rma': f'{select_one_rma}',
                'two_year_rma': f'{select_two_rma}',
                'three_year_rma': f'{select_three_rma}',
                'four_year_rma': f'{select_four_rma}',
                'five_year_rma': f'{select_five_rma}'},
            {'prod_type': '鲲鹏服务器',
                'delivery_year': '2021',
                'sale_total': f'{kp_one_year}',
                'one_year_rma': f'{kp_one_one_rma}',
                'two_year_rma': f'{kp_one_two_rma}',
                'three_year_rma': f'{kp_one_three_rma}',
                'four_year_rma': f'{kp_one_four_rma}',
                'five_year_rma': f'{kp_one_five_rma}'},
            {'prod_type': '鲲鹏服务器',
                'delivery_year': '2022',
                'sale_total': f'{kp_two_year}',
                'one_year_rma': f'{kp_two_one_rma}',
                'two_year_rma': f'{kp_two_two_rma}',
                'three_year_rma': f'{kp_two_three_rma}',
                'four_year_rma': f'{kp_two_four_rma}',
                'five_year_rma': f'{kp_two_five_rma}'},
            {'prod_type': '鲲鹏服务器',
                'delivery_year': '2023',
                'sale_total': f'{kp_three_year}',
                'one_year_rma': f'{kp_three_one_rma}',
                'two_year_rma': f'{kp_three_two_rma}',
                'three_year_rma': f'{kp_three_three_rma}',
                'four_year_rma': f'{kp_three_four_rma}',
                'five_year_rma': f'{kp_three_five_rma}'},
            {'prod_type': '鲲鹏服务器',
                'delivery_year': '2024',
                'sale_total': f'{kp_four_year}',
                'one_year_rma': f'{kp_four_one_rma}',
                'two_year_rma': f'{kp_four_two_rma}',
                'three_year_rma': f'{kp_four_three_rma}',
                'four_year_rma': f'{kp_four_four_rma}',
                'five_year_rma': f'{kp_four_five_rma}'},
            {'prod_type': '鲲鹏服务器',
                'delivery_year': '2025',
                'sale_total': f'{kp_five_year}',
                'one_year_rma': f'{kp_five_one_rma}',
                'two_year_rma': f'{kp_five_two_rma}',
                'three_year_rma': f'{kp_five_three_rma}',
                'four_year_rma': f'{kp_five_four_rma}',
                'five_year_rma': f'{kp_five_five_rma}'},
            {'prod_type': '鲲鹏服务器',
                'delivery_year': '2026',
                'sale_total': f'{kp_six_year}',
                'one_year_rma': f'{kp_six_one_rma}',
                'two_year_rma': f'{kp_six_two_rma}',
                'three_year_rma': f'{kp_six_three_rma}',
                'four_year_rma': f'{kp_six_four_rma}',
                'five_year_rma': f'{kp_six_five_rma}'},
            {'prod_type': '鲲鹏服务器',
                'delivery_year': f'{start_time}至{end_time}',
                'sale_total': f'{kp_select_date}',
                'one_year_rma': f'{kp_select_one_rma}',
                'two_year_rma': f'{kp_select_two_rma}',
                'three_year_rma': f'{kp_select_three_rma}',
                'four_year_rma': f'{kp_select_four_rma}',
                'five_year_rma': f'{kp_select_five_rma}'},
            {'prod_type': '昇腾服务器',
                'delivery_year': '2021',
                'sale_total': f'{st_one_year}',
                'one_year_rma': f'{st_one_one_rma}',
                'two_year_rma': f'{st_one_two_rma}',
                'three_year_rma': f'{st_one_three_rma}',
                'four_year_rma': f'{st_one_four_rma}',
                'five_year_rma': f'{st_one_five_rma}'},
            {'prod_type': '昇腾服务器',
                'delivery_year': '2022',
                'sale_total': f'{st_two_year}',
                'one_year_rma': f'{st_two_one_rma}',
                'two_year_rma': f'{st_two_two_rma}',
                'three_year_rma': f'{st_two_three_rma}',
                'four_year_rma': f'{st_two_four_rma}',
                'five_year_rma': f'{st_two_five_rma}'},
            {'prod_type': '昇腾服务器',
                'delivery_year': '2023',
                'sale_total': f'{st_three_year}',
                'one_year_rma': f'{st_three_one_rma}',
                'two_year_rma': f'{st_three_two_rma}',
                'three_year_rma': f'{st_three_three_rma}',
                'four_year_rma': f'{st_three_four_rma}',
                'five_year_rma': f'{st_three_five_rma}'},
            {'prod_type': '昇腾服务器',
                'delivery_year': '2024',
                'sale_total': f'{st_four_year}',
                'one_year_rma': f'{st_four_one_rma}',
                'two_year_rma': f'{st_four_two_rma}',
                'three_year_rma': f'{st_four_three_rma}',
                'four_year_rma': f'{st_four_four_rma}',
                'five_year_rma': f'{st_four_five_rma}'},
            {'prod_type': '昇腾服务器',
                'delivery_year': '2025',
                'sale_total': f'{st_five_year}',
                'one_year_rma': f'{st_five_one_rma}',
                'two_year_rma': f'{st_five_two_rma}',
                'three_year_rma': f'{st_five_three_rma}',
                'four_year_rma': f'{st_five_four_rma}',
                'five_year_rma': f'{st_five_five_rma}'},
            {'prod_type': '昇腾服务器',
                'delivery_year': '2026',
                'sale_total': f'{st_six_year}',
                'one_year_rma': f'{st_six_one_rma}',
                'two_year_rma': f'{st_six_two_rma}',
                'three_year_rma': f'{st_six_three_rma}',
                'four_year_rma': f'{st_six_four_rma}',
                'five_year_rma': f'{st_six_five_rma}'},
            {'prod_type': '昇腾服务器',
                'delivery_year': f'{start_time}至{end_time}',
                'sale_total': f'{st_select_date}',
                'one_year_rma': f'{st_select_one_rma}',
                'two_year_rma': f'{st_select_two_rma}',
                'three_year_rma': f'{st_select_three_rma}',
                'four_year_rma': f'{st_select_four_rma}',
                'five_year_rma': f'{st_select_five_rma}'},
        ]
        return data


@api.model
def get_molecular_sql(self, year, days, sn_list):
    sql_molecular_query = f'''
                    SELECT 
                        count(DISTINCT "field_G59Xd__c")
                    From
                        compute_product_report
                    WHERE 
                        EXTRACT(YEAR FROM field_131ea__c - INTERVAL '90' DAY) = '{year}'
                        AND EXTRACT(DAY FROM (create_time - field_131ea__c) + INTERVAL '90' DAY) < {365*days}
                        AND "field_G59Xd__c" IN (SELECT DISTINCT complete_sn FROM sn_service_complete_info {sn_list})
                        AND csjl in ('故障件确认故障','介质保留')
                        AND field_7v131__c = '5rguxPdg3'
                '''
    self.env.cr.execute(sql_molecular_query)
    molecular_num = self.env.cr.fetchone()
    # 判断结果是否为空
    if molecular_num:
        molecular_num = molecular_num[0]
    else:
        molecular_num = 0
    return molecular_num


def select_get_molecular_sql(self, start_time, end_time, days, sn_list):
    sql_molecular_query = f'''
                    SELECT 
                        count(DISTINCT "field_G59Xd__c")
                    From
                        compute_product_report
                    WHERE 
                        DATE(field_131ea__c - INTERVAL '90' DAY) BETWEEN TO_DATE('{start_time}','YYYY-MM-DD') AND TO_DATE('{end_time}','YYYY-MM-DD')
                        AND EXTRACT(DAY FROM (create_time - field_131ea__c) + INTERVAL '90' DAY) < {365*days}
                        AND "field_G59Xd__c" IN (SELECT DISTINCT complete_sn FROM sn_service_complete_info {sn_list})
                        AND csjl in ('故障件确认故障','介质保留')
                        AND field_7v131__c = '5rguxPdg3'
                '''
    self.env.cr.execute(sql_molecular_query)
    molecular_num = self.env.cr.fetchone()
    # 判断结果是否为空
    if molecular_num:
        molecular_num = molecular_num[0]
    else:
        molecular_num = 0
    return molecular_num
