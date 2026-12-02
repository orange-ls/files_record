
from odoo import models, fields, api, http


class MaterialManage(models.Model):
    _name = 'material.manage'
    _description = '69对应302物料管理'

    material_code_69 = fields.Char(string='69料号')
    material_code_302 = fields.Char(string='302料号')
    material_desc = fields.Char(string='物料描述')
