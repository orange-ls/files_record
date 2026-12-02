
from odoo import models, fields, api, http


class DefaultRateData(models.Model):
    _name = 'default.rate.data'
    _description = '产品不良率数据源'

    material_name = fields.Char(string='产品类别')
    rate = fields.Char(string='平均年换损率')
