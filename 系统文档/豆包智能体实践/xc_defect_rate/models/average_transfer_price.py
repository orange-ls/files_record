
from odoo import models, fields, api, http


class AverageTransferPrice(models.Model):
    _name = 'average.transfer.price'
    _description = '移交价清单'

    material_code = fields.Char(string='物料编码')
    material_desc = fields.Char(string='物料描述')
    price = fields.Float(string='移动平均价')
