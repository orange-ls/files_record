
from odoo import models, fields, api, http


class DefaultData(models.Model):
    _name = 'default.type.data'
    _description = 'BOM组件部件名称与供应商名录'

    sap_no = fields.Char(string='物料号')
    material_desc = fields.Char(string='物料描述')
    material_name = fields.Char(string='部件名称')
    supplier = fields.Char(string='供应商')
