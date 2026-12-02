# -*- coding: utf-8 -*-
import logging

from datetime import datetime

from odoo import models, fields, api

_logger = logging.getLogger(__name__)


class SupplyDefectRateSendLog(models.Model):
    _name = 'supply.defect.rate.send.log'
    _description = '不良率报表邮件发送日志'
    _rec_name = 'proj_name_sn'
    _order = 'send_date desc, id desc'

    proj_name_sn = fields.Char('项目名称_溯源')
    crm_no_sn = fields.Char('CRM立项编号')
    wldm = fields.Char('故障件物料号')
    wlms = fields.Char('物料描述')
    wlmc = fields.Char('故障件名称')
    xsnf = fields.Char('销售年份')
    hardware_rate = fields.Char('硬件更换不良率')
    gysllbll = fields.Char('供应商理论不良率')
    blbd = fields.Char('不良率对比')
    send_date = fields.Datetime('发送时间', default=fields.Datetime.now)
    send_batch_id = fields.Char('发送批次号', index=True)

    @api.model
    def get_fingerprint(self, record):
        """根据记录的关键字段生成唯一标识，用于判断是否已发送过"""
        parts = [
            str(record.get('proj_name_sn', '') or ''),
            str(record.get('crm_no_sn', '') or ''),
            str(record.get('wldm', '') or ''),
            str(record.get('wlms', '') or ''),
            str(record.get('wlmc', '') or ''),
            str(record.get('xsnf', '') or ''),
        ]
        return '|'.join(parts)

    @api.model
    def find_existing_fingerprints(self, records):
        """批量查询已发送过的指纹集合"""
        if not records:
            return set()
        existing_fps = set()
        for record in records:
            fp = self.get_fingerprint(record)
            parts = fp.split('|')
            if len(parts) == 6:
                dom = [
                    ('proj_name_sn', '=', parts[0]),
                    ('crm_no_sn', '=', parts[1]),
                    ('wldm', '=', parts[2]),
                    ('wlms', '=', parts[3]),
                    ('wlmc', '=', parts[4]),
                    ('xsnf', '=', parts[5]),
                ]
                if self.search(dom, limit=1):
                    existing_fps.add(fp)
        return existing_fps

    @api.model
    def bulk_log_send(self, records, batch_id):
        """批量记录发送日志"""
        log_vals_list = []
        now = datetime.now()
        for record in records:
            log_vals_list.append({
                'proj_name_sn': record.get('proj_name_sn', '') or '',
                'crm_no_sn': record.get('crm_no_sn', '') or '',
                'wldm': record.get('wldm', '') or '',
                'wlms': record.get('wlms', '') or '',
                'wlmc': record.get('wlmc', '') or '',
                'xsnf': record.get('xsnf', '') or '',
                'hardware_rate': record.get('hardware_rate', '') or '',
                'gysllbll': record.get('gysllbll', '') or '',
                'blbd': record.get('blbd', '') or '',
                'send_date': now,
                'send_batch_id': batch_id,
            })
        if log_vals_list:
            self.create(log_vals_list)
            _logger.info(f'[不良率报表邮件] 已记录 {len(log_vals_list)} 条发送日志，批次号: {batch_id}')
