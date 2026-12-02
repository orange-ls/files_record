import logging

from odoo import models, fields, api


class MaterialChildBom(models.Model):
    _name = 'sy.material.child.bom'
    _description = '同步物料bom关系'

    parent_sap_no = fields.Char(string='父物料代码', index=True)
    wldm = fields.Char(string='物料代码', index=True)
    bom_sap_no = fields.Char(string='bom物料代码', index=True)
    mtrl_qty = fields.Integer(string='物料数量')

    @api.model
    def synchro_bi_data(self):
        logging.info('======================start')
        t = ['0', '1', '2']
        sap_nos = self.get_sap_no(t)
        sap_nos = [str(sap_no[0]) if sap_no else '' for sap_no in sap_nos]
        for sap_no in sap_nos:
            trans_sap_no = self.normalize_sapno(sap_no)
            sql_query_bom_num = f"""WITH RECURSIVE BomHierarchy AS (
            SELECT wldm, bom_sap_no, mtrl_qty
            FROM sy_material_bom
            WHERE bom_sap_no = '{trans_sap_no}'
            UNION ALL
            SELECT sb.wldm, sb.bom_sap_no, sb.mtrl_qty
            FROM sy_material_bom sb
            INNER JOIN BomHierarchy bh ON sb.bom_sap_no = bh.wldm
        )
        SELECT bh.wldm, 
                MAX(bh.bom_sap_no) AS bom_sap_no, 
                MAX(bh.mtrl_qty) AS mtrl_qty
            FROM BomHierarchy bh
            GROUP BY bh.wldm"""
            try:
                self.env.cr.execute(sql_query_bom_num)
                results = self.env.cr.fetchall()

                if results:
                    for result in results:
                        # 创建 MaterialChildBom 记录
                        self.create({
                            'parent_sap_no': trans_sap_no,  # 父物料代码
                            'wldm': result[0],  # 物料代码
                            'bom_sap_no': result[1],  # bom物料代码
                            'mtrl_qty': result[2]  # 物料数量
                        })
            except Exception as e:
                # 捕获异常并记录日志
                logging.error(f"Error in synchro_bi_data for sap_no {sap_no}: {str(e)}")




    @api.model
    def get_sap_no(self, t):
        sql = f'''	SELECT DISTINCT material_code
                    FROM base_repair_details
                        WHERE hand_method != '调试' 
                    AND type in ({', '.join(map(str, t))})
                        ORDER BY
                material_code '''
        self.env.cr.execute(sql)
        return self.env.cr.fetchall()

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