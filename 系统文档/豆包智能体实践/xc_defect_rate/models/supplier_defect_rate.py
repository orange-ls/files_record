# -*- coding: utf-8 -*-
# @Time: 2023-07-10
# @Author: hcq
# @File: supplier_defect_rate.py
from odoo import models, fields, api, http


class SupplierDefectRate(models.Model):
    _name = 'supplier.defect.rate'
    _description = '供应商平均不良率'

    type = fields.Integer(string='0:PC,1:服务器,2:笔记本')
    material_code = fields.Char(string='物料代码', required=True)
    material_name = fields.Char(string='名称')
    material_desc = fields.Char(string='描述')
    supplier_defect_rate = fields.Float(string='供应商平均不良率', digits=(5, 4), required=True)
    _sql_constraints = [('type_material_code_unique', 'unique (type, material_code)', '物料代码重复'), ]

    @api.model
    def create(self, vals_list):
        flag = self._context.get('type')
        vals_list['type'] = flag
        resp = super(SupplierDefectRate, self).create(vals_list)
        return resp

    @api.model
    def fields_get(self, allfields=None, attributes=None):
        remove_fields = ['type', 'create_uid', 'create_date', 'write_uid', 'write_date']
        res = super(SupplierDefectRate, self).fields_get(allfields, attributes)
        for field in res.keys():
            if field in remove_fields:
                res[field]['sortable'] = False
                res[field]['searchable'] = False
        return res
