
from odoo import models, fields, api, http


class DefaultData(models.Model):
    _name = 'default.data'
    _description = '304/306/309拆解'

    sap_no = fields.Char(string='原料号')
    material_code = fields.Char(string='物料号')
    material_desc = fields.Char(string='物料描述')
    number = fields.Integer(string='数量')
