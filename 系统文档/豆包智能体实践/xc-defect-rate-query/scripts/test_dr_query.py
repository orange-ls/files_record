# -*- coding: utf-8 -*-
"""dr_query.py / dr_export.py 自测：python scripts/test_dr_query.py

用本地假服务模拟不良率系统的登录与查询接口，不依赖真实环境。
"""
import contextlib
import io
import json
import os
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import dr_export  # noqa: E402
import dr_query  # noqa: E402

ROWS = [
    {'proj_name_sn': '项目' + str(index), 'wldm': '302-00000%d' % index, 'xsnf': '2024' if index % 2 else '汇总',
     'sjbll': '%.2f%%' % index, 'gysllbll': '0.50%', 'exceed_rate': float(index) - 0.5, 'xl': 10 * index}
    for index in range(1, 8)
]
META = {'reports': [{'report': 'supply', 'name': '维修品质不良率报表', 'row_count': 7, 'refreshed_at': '2026-11-27 10:00:00'}],
        'filter_ops': ['eq', 'neq', 'gt'], 'agg_funcs': ['count', 'sum'], 'limits': {}}
PAGE_CAP = 5


def _match(row, item):
    value = row.get(item['field'])
    op = item['op']
    if op == 'is_null':
        return value is None
    if op == 'not_null':
        return value is not None
    if value is None:
        return op == 'neq'
    target = item.get('value')
    if op in ('in', 'not_in'):
        hit = str(value) in [str(v) for v in target]
        return hit if op == 'in' else not hit
    if op == 'like':
        return str(target) in str(value)
    if op == 'eq':
        return str(value) == str(target)
    if op == 'neq':
        return str(value) != str(target)
    # 命令行传入的都是字符串，比较大小前转成数字（真实服务端按字段类型转换）
    value, target = float(value), float(target)
    compare = (value > target) - (value < target)
    return {'gt': compare > 0, 'gte': compare >= 0, 'lt': compare < 0, 'lte': compare <= 0}[op]


class MockOdoo(object):
    """模拟：认证接口 + 查询接口（校验 Cookie，可模拟会话过期）

    与真实服务端一致，直接用请求体顶层作为入参，不做 JSON-RPC 解包。
    """

    def __init__(self):
        self.requests = []
        self.rows = ROWS
        self.auth_count = 0
        self.sid = None
        self.expire_next = False
        self.fail_with = None
        handler = self._handler()
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    @property
    def base_url(self):
        return 'http://127.0.0.1:%s' % self.server.server_port

    def _handler(self):
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _send(self, payload, status=200):
                body = json.dumps(payload, ensure_ascii=False).encode('utf-8')
                self.send_response(status)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self):
                # 不能写成 params.get('params', {})：真实服务端不解包，那样会掩盖客户端发错请求体
                params = json.loads(self.rfile.read(int(self.headers.get('Content-Length', 0))).decode('utf-8'))
                outer.requests.append((self.path, self.headers.get('Cookie'), params))
                if self.path == '/quotationApi/sn/authenticate':
                    outer.auth_count += 1
                    if (params.get('l'), params.get('p'), params.get('d')) == ('tester', 'secret-pass', 'xc_db'):
                        outer.sid = 'SID-%d' % outer.auth_count
                        self._send({'jsonrpc': '2.0', 'id': None,
                                    'result': {'code': 200, 'message': '登录授权成功',
                                               'data': {'uid': 1, 'session_id': outer.sid}}})
                    else:
                        self._send({'jsonrpc': '2.0', 'id': None,
                                    'result': {'code': 201, 'message': '登录授权失败', 'data': None}})
                    return
                if outer.expire_next:
                    outer.expire_next = False
                    outer.sid = None
                if self.headers.get('Cookie') != 'session_id=%s' % outer.sid:
                    self._send({'jsonrpc': '2.0', 'id': None,
                                'error': {'code': 100, 'message': 'Odoo Session Expired'}})
                    return
                action = self.path.rsplit('/', 1)[1]
                if outer.fail_with:
                    self._send({'jsonrpc': '2.0', 'id': None, 'result': dict(outer.fail_with, data=None)})
                    return
                self._send({'jsonrpc': '2.0', 'id': None, 'result': {'code': 200, 'message': '查询成功',
                                                                    'data': getattr(outer, action)(params)}})

        return Handler

    def meta(self, params):
        return META

    def query(self, params):
        rows = [row for row in self.rows if all(_match(row, item) for item in params.get('filters', []))]
        page, size = int(params.get('page') or 1), min(int(params.get('page_size') or 100), PAGE_CAP)
        start = (page - 1) * size
        return {'report': 'supply', 'name': '维修品质不良率报表', 'context': {'flag': params.get('flag', '1')},
                'total': len(rows), 'page': page, 'page_size': size, 'pages': -(-len(rows) // size),
                'fields': ['proj_name_sn', 'wldm', 'xsnf', 'exceed_rate'],
                'field_labels': {'proj_name_sn': '项目名称_溯源', 'wldm': '故障件物料号', 'xsnf': '销售年份',
                                 'exceed_rate': '实际不良率-供应商理论不良率'},
                'records': rows[start:start + size], 'refreshed_at': '2026-11-27 10:00:00'}

    def aggregate(self, params):
        if params.get('metrics') == ['count']:
            # lookup 走的路径：按分组字段计数，与真实服务端一样做包含匹配
            field = params['group_by'][0]
            groups = {}
            for row in self.rows:
                if all(_match(row, item) for item in params.get('filters', [])):
                    groups[row[field]] = groups.get(row[field], 0) + 1
            ordered = sorted(groups.items(), key=lambda item: -item[1])[:int(params.get('limit') or 50)]
            return {'columns': [{'name': field, 'label': field}],
                    'records': [{field: name, 'count': count} for name, count in ordered],
                    'refreshed_at': '2026-11-27 10:00:00'}
        return {'report': 'supply', 'name': '维修品质不良率报表', 'context': {'flag': params.get('flag', '1')},
                'columns': [{'name': 'proj_name_sn', 'label': '项目名称_溯源'}, {'name': 'sum_sjgz', 'label': '累计实际故障'}],
                'records': [{'proj_name_sn': '项目1', 'sum_sjgz': 3}], 'refreshed_at': '2026-11-27 10:00:00'}

    def stop(self):
        self.server.shutdown()
        self.server.server_close()


class DrScriptTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = MockOdoo()
        cls.tmp = tempfile.mkdtemp()
        cls.config = os.path.join(cls.tmp, 'config.ini')
        with open(cls.config, 'w', encoding='utf-8') as fp:
            fp.write('[api]\nbase_url = %s\nl = tester\np = secret-pass\nd = xc_db\ncache_session = false\n'
                     % cls.server.base_url)
        cls.bad_config = os.path.join(cls.tmp, 'bad.ini')
        with open(cls.bad_config, 'w', encoding='utf-8') as fp:
            fp.write('[api]\nbase_url = %s\nl = tester\np = wrong-password\nd = xc_db\ncache_session = false\n'
                     % cls.server.base_url)

    @classmethod
    def tearDownClass(cls):
        cls.server.stop()

    def setUp(self):
        self.server.requests = []
        self.server.auth_count = 0
        self.server.fail_with = None
        self.server.expire_next = False
        self.server.rows = ROWS

    def run_script(self, module, argv, config=None):
        stdout, stderr = io.StringIO(), io.StringIO()
        with override_env({'DR_CONFIG': config or self.config}):
            for key in ('DR_BASE_URL', 'DR_LOGIN', 'DR_PASSWORD', 'DR_DB'):
                os.environ.pop(key, None)
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                code = module.main(argv)
        return code, json.loads(stdout.getvalue())

    def business_params(self):
        return [params for path, _, params in self.server.requests if path.startswith('/quotationApi/defect_rate/')]

    def test_ping_logs_in_with_cookie(self):
        code, output = self.run_script(dr_query, ['ping'])

        self.assertEqual(code, 0)
        self.assertEqual(output['data']['reports'][0]['refreshed_at'], '2026-11-27 10:00:00')
        self.assertEqual(self.server.auth_count, 1)
        self.assertEqual(self.server.requests[-1][1], 'session_id=SID-%d' % self.server.auth_count)
        # 真实服务端拿整个请求体当入参，meta 无入参时请求体就是空对象
        self.assertEqual(self.server.requests[-1][2], {})
        self.assertNotIn('secret-pass', json.dumps(output, ensure_ascii=False))

    def test_filters_and_order_are_translated(self):
        code, output = self.run_script(dr_query, [
            'query', '--report', 'supply', '--flag', '1',
            '--filter', 'exceed_rate>0', '--filter', 'xsnf!=汇总', '--filter', 'wldm~302-',
            '--filter', 'wldm in (302-000001,302-000002)', '--filter', 'xl is null',
            '--order', '-exceed_rate,proj_name_sn', '--fields', 'proj_name_sn,wldm,exceed_rate',
        ])

        self.assertEqual(code, 0, output)
        sent = self.business_params()[0]
        self.assertEqual(sent['filters'], [
            {'field': 'exceed_rate', 'op': 'gt', 'value': '0'},
            {'field': 'xsnf', 'op': 'neq', 'value': '汇总'},
            {'field': 'wldm', 'op': 'like', 'value': '302-'},
            {'field': 'wldm', 'op': 'in', 'value': ['302-000001', '302-000002']},
            {'field': 'xl', 'op': 'is_null'},
        ])
        self.assertEqual(sent['order'], ['-exceed_rate', 'proj_name_sn'])
        self.assertEqual(sent['fields'], ['proj_name_sn', 'wldm', 'exceed_rate'])
        self.assertEqual(sent['flag'], '1')

    def test_filter_parser_edge_cases(self):
        self.assertEqual(dr_query.parse_filter('sjbll_num>=1.5'), {'field': 'sjbll_num', 'op': 'gte', 'value': '1.5'})
        self.assertEqual(dr_query.parse_filter('is_na_customer=是'), {'field': 'is_na_customer', 'op': 'eq', 'value': '是'})
        self.assertEqual(dr_query.parse_filter('wldm not in (a, b)'), {'field': 'wldm', 'op': 'not_in', 'value': ['a', 'b']})
        self.assertEqual(dr_query.parse_filter('wldm is not null'), {'field': 'wldm', 'op': 'not_null'})
        self.assertEqual(dr_query.parse_filter('wldm=中>国'), {'field': 'wldm', 'op': 'eq', 'value': '中>国'})
        with self.assertRaises(dr_query.DrError):
            dr_query.parse_filter('没有操作符')
        self.assertEqual(dr_query.parse_metrics('sum_sjgz,ratio:sjgz/xl:rate,count'), [
            'sum_sjgz', {'func': 'ratio', 'numerator': 'sjgz', 'denominator': 'xl', 'as': 'rate'}, 'count'])

    def test_query_preview_limits_terminal_output(self):
        code, output = self.run_script(dr_query, ['query', '--report', 'supply', '--preview', '2'])

        self.assertEqual(code, 0)
        self.assertEqual(len(output['data']['records']), 2)
        self.assertEqual(output['data']['omitted'], 3)
        self.assertIn('--save', output['data']['hint'])

    def test_query_all_pages_and_save_full_result(self):
        saved = os.path.join(self.tmp, 'nested', 'anomaly.json')
        code, output = self.run_script(dr_query, [
            'query', '--report', 'supply', '--all', '--preview', '2', '--filter', 'exceed_rate>0', '--save', saved])

        self.assertEqual(code, 0, output)
        self.assertEqual(len(self.business_params()), 2)
        self.assertEqual([item['page'] for item in self.business_params()], [1, 2])
        self.assertEqual(output['data']['fetched'], len(ROWS))
        self.assertEqual(len(output['data']['records']), 2)
        with open(saved, 'r', encoding='utf-8') as fp:
            full = json.load(fp)
        self.assertEqual(len(full['data']['records']), len(ROWS))
        self.assertEqual(full['params']['filters'], [{'field': 'exceed_rate', 'op': 'gt', 'value': '0'}])

    def test_session_expired_relogin(self):
        self.server.expire_next = True

        code, output = self.run_script(dr_query, ['query', '--report', 'supply', '--preview', '1'])

        self.assertEqual(code, 0, output)
        self.assertEqual(self.server.auth_count, 2)

    def test_server_param_error_and_login_error(self):
        self.server.fail_with = {'code': 400, 'message': 'page_size 必须在 1 ~ 1000 之间：1001'}
        code, output = self.run_script(dr_query, ['query', '--report', 'supply'])
        self.assertEqual((code, output['ok'], output['error']['type']), (1, False, 'param'))
        self.assertIn('1001', output['error']['message'])

        code, output = self.run_script(dr_query, ['ping'], config=self.bad_config)
        self.assertEqual((code, output['error']['type']), (1, 'auth'))
        self.assertNotIn('wrong-password', json.dumps(output, ensure_ascii=False))
        self.assertIn('登录失败', output['error']['message'])

    def test_wrong_dimension_option_rejected_before_request(self):
        code, output = self.run_script(dr_query, ['query', '--report', 'warranty', '--flag', '1'])

        self.assertEqual(code, 1)
        self.assertIn('不是报表 warranty 的维度参数', output['error']['message'])
        self.assertEqual(self.business_params(), [])

    def test_main_without_argv_reads_sys_argv(self):
        # 直接以脚本方式运行时 argv 为 None，必须回退到 sys.argv
        stdout = io.StringIO()
        with override_env({'DR_CONFIG': self.config}), mock.patch.object(sys, 'argv', ['dr_query.py', 'ping']):
            with contextlib.redirect_stdout(stdout):
                code = dr_query.main()

        self.assertEqual(code, 0)
        self.assertEqual(json.loads(stdout.getvalue())['data']['reports'][0]['report'], 'supply')

    def test_missing_config(self):
        with override_env({'DR_CONFIG': os.path.join(self.tmp, 'not-exist.ini')}):
            for key in ('DR_BASE_URL', 'DR_LOGIN', 'DR_PASSWORD', 'DR_DB'):
                os.environ.pop(key, None)
            with contextlib.redirect_stdout(io.StringIO()):
                code = dr_query.main(['ping'])
        self.assertEqual(code, 1)

    def test_aggregate_metrics_and_limit(self):
        code, output = self.run_script(dr_query, [
            'aggregate', '--report', 'supply', '--group-by', 'proj_name_sn,wldm',
            '--metrics', 'sum_sjgz,ratio:sjgz/xl:rate,count', '--limit', '5'])

        self.assertEqual(code, 0, output)
        sent = self.business_params()[0]
        self.assertEqual(sent['group_by'], ['proj_name_sn', 'wldm'])
        self.assertEqual(sent['metrics'], ['sum_sjgz', {'func': 'ratio', 'numerator': 'sjgz',
                                                        'denominator': 'xl', 'as': 'rate'}, 'count'])
        self.assertEqual(sent['limit'], 5)
        self.assertEqual(output['data']['records'][0]['sum_sjgz'], 3)

    def test_lookup_lists_real_names_before_filtering(self):
        code, output = self.run_script(
            dr_query, ['lookup', '--report', 'supply', '--field', 'proj_name_sn', '--keyword', '项目'])

        self.assertEqual(code, 0, output)
        sent = self.business_params()[0]
        self.assertEqual((sent['group_by'], sent['metrics'], sent['order'], sent['limit']),
                         (['proj_name_sn'], ['count'], ['-count'], 20))
        self.assertEqual(sent['filters'], [{'field': 'proj_name_sn', 'op': 'like', 'value': '项目'}])
        self.assertEqual(output['data']['records'][:2], [{'value': '项目1', 'count': 1}, {'value': '项目2', 'count': 1}])
        self.assertEqual((output['data']['total_groups'], output['data']['truncated']), (7, False))
        self.assertNotIn('hint', output['data'])

        code, output = self.run_script(
            dr_query, ['lookup', '--report', 'supply', '--field', 'proj_name_sn', '--keyword', '项目', '--limit', '3'])
        self.assertEqual((len(output['data']['records']), output['data']['truncated']), (3, True))
        self.assertIn('未列全', output['data']['hint'])

    def test_empty_result_with_filters_gets_hint(self):
        code, output = self.run_script(
            dr_query, ['query', '--report', 'supply', '--filter', 'proj_name_sn=不存在的项目'])

        self.assertEqual(code, 0, output)
        self.assertEqual(output['data']['total'], 0)
        self.assertIn('不代表系统里没有', output['data']['hint'])
        self.assertIn('lookup', output['data']['hint'])

        # 没有筛选条件的空结果不提示（例如维度下确实没有数据）
        self.server.rows = []
        code, output = self.run_script(dr_query, ['query', '--report', 'supply'])
        self.assertNotIn('hint', output['data'])

    def test_export_from_api_and_from_json(self):
        out_api = os.path.join(self.tmp, 'api.xlsx')
        code, output = self.run_script(dr_export, ['--report', 'supply', '--filter', 'exceed_rate>0', '--out', out_api])
        self.assertEqual(code, 0, output)
        self.assertEqual((output['data']['rows'], output['data']['format']), (len(ROWS), 'xlsx'))

        saved = os.path.join(self.tmp, 'saved.json')
        self.run_script(dr_query, ['query', '--report', 'supply', '--filter', 'exceed_rate>0', '--all', '--save', saved])
        out_json = os.path.join(self.tmp, 'from_json.xlsx')
        code, output = self.run_script(dr_export, ['--from-json', saved, '--out', out_json])
        self.assertEqual((code, output['data']['rows']), (0, len(ROWS)))

        from openpyxl import load_workbook
        for path in (out_api, out_json):
            workbook = load_workbook(path)
            sheet = workbook.worksheets[0]
            self.assertEqual([cell.value for cell in sheet[1]],
                             ['项目名称_溯源', '故障件物料号', '销售年份', '实际不良率-供应商理论不良率'])
            self.assertEqual(sheet.max_row, len(ROWS) + 1)
            self.assertEqual(workbook['查询说明']['B3'].value, '[{"field": "exceed_rate", "op": "gt", "value": "0"}]')


class override_env(object):
    def __init__(self, values):
        self.values = values

    def __enter__(self):
        self.saved = {key: os.environ.get(key) for key in self.values}
        os.environ.update(self.values)
        return self

    def __exit__(self, *args):
        for key, value in self.saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


if __name__ == '__main__':
    unittest.main()
