# -*- coding: utf-8 -*-
# @Time: 2023-07-04
# @Author: hcq
# @File: base_repair_details.py
import datetime

from odoo import models, fields, api, http


class BaseRepairDetails(models.Model):
    _name = 'base.repair.details'
    _description = '报修明细'

    type = fields.Integer(string='0:PC,1:服务器,2:笔记本')
    customer_name = fields.Char(string='客户名称')
    city = fields.Char(string='设备交付城市')
    # location = fields.Char(string='备件存放地')
    mode = fields.Char(string='整机型号')
    sn = fields.Char(string='报修服务器SN')
    kt_ship_date = fields.Date(string='鲲泰出货时间')
    sla = fields.Char(string='SLA时效')
    material_name = fields.Char(string='物料名称')
    material_code = fields.Char(string='物料号', required=True)
    repair_num = fields.Integer(string='报修数量', required=True)
    bad_sn = fields.Char(string='坏件SN')
    repair_desc = fields.Char(string='故障现象')
    hand_method = fields.Char(string='处理方式', required=True)
    guaranteed = fields.Char(string='保内/外')
    # issued_sn = fields.Char(string='已发备件SN')
    repair_date = fields.Date(string='报修时间', required=True)
    work_day = fields.Integer(string='设备工作天数', compute='_compute_work_days', store=True)
    # send_date = fields.Date(string='给用户发件时间')
    # get_date = fields.Date(string='备件抵达时间')
    rma = fields.Char(string='RMA单号')
    repair_status = fields.Char(string='状态')
    factory = fields.Char(string='原厂')
    remark = fields.Text(string='备注')

    @api.model
    def get_sheet_title(self, flag):
        return {
            '0': 'PC产品报修明细',
            '1': '服务器产品报修明细',
            '2': '笔记本产品报修明细',
        }.get(flag)

    @api.depends('kt_ship_date', 'repair_date')
    def _compute_work_days(self):
        for cls in self:
            if not isinstance(cls.repair_date, datetime.date) or not isinstance(cls.kt_ship_date,
                                                                                datetime.date):
                cls.work_day = 0
                continue
            cls.work_day = (cls.repair_date - cls.kt_ship_date).days

    @api.model
    def fields_get(self, allfields=None, attributes=None):
        remove_fields = ['type', 'create_uid', 'create_date', 'write_uid', 'write_date']
        res = super(BaseRepairDetails, self).fields_get(allfields, attributes)
        for field in res.keys():
            if field in remove_fields:
                res[field]['sortable'] = False
                res[field]['searchable'] = False
        return res

    @api.model
    def create(self, vals_list):
        flag = self._context.get('type')
        vals_list['type'] = flag
        resp = super(BaseRepairDetails, self).create(vals_list)
        return resp