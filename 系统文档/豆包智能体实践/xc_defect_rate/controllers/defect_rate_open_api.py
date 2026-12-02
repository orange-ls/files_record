# -*- coding: utf-8 -*-
import json
import logging
import time

from odoo import http
from odoo.http import request

from ..report_query_engine import QueryParamError

_logger = logging.getLogger(__name__)

_QUERY_MODEL = 'xc.defect.rate.open.query'
_LOG_PARAM_LEN = 2000


class DefectRateOpenApiController(http.Controller):
    """不良率开放接口（只读），供公网 Agent 调用

    登录复用 /quotationApi/sn/authenticate，之后请求头 Cookie 携带 session_id；
    请求体为扁平 JSON（入参直接放顶层，与其它 quotationApi 接口一致，不是 JSON-RPC 的 params 信封）；
    返回结构与其它 quotationApi 接口一致：{code, message, data}
    """

    @http.route('/quotationApi/defect_rate/meta', type='json', auth='user', methods=['POST'])
    def defect_rate_meta(self):
        return self._handle('meta', lambda params: request.env[_QUERY_MODEL].get_meta())

    @http.route('/quotationApi/defect_rate/query', type='json', auth='user', methods=['POST'])
    def defect_rate_query(self):
        return self._handle('query', lambda params: request.env[_QUERY_MODEL].query(params.get('report'), params))

    @http.route('/quotationApi/defect_rate/aggregate', type='json', auth='user', methods=['POST'])
    def defect_rate_aggregate(self):
        return self._handle(
            'aggregate', lambda params: request.env[_QUERY_MODEL].aggregate(params.get('report'), params))

    @staticmethod
    def _handle(name, handler):
        start = time.time()
        params = request.jsonrequest or {}
        try:
            result = {'code': 200, 'message': '查询成功', 'data': handler(params)}
        except QueryParamError as e:
            result = {'code': 400, 'message': str(e), 'data': None}
        except Exception:
            _logger.exception('[defect_rate_open_api] %s 查询失败，入参：%s', name, _brief(params))
            request.env.cr.rollback()
            # 不向调用方暴露数据库异常细节
            result = {'code': 500, 'message': '查询失败，请联系管理员查看服务日志', 'data': None}
        data = result.get('data') or {}
        _logger.info(
            '[defect_rate_open_api] %s 入参：%s 出参：code=%s message=%s 返回条数=%s 耗时=%.2fs',
            name, _brief(params), result['code'], result['message'],
            data.get('total', len(data.get('records') or [])), time.time() - start)
        return result


def _brief(params):
    text = json.dumps(params, ensure_ascii=False, default=str)
    return text if len(text) <= _LOG_PARAM_LEN else text[:_LOG_PARAM_LEN] + '...'
