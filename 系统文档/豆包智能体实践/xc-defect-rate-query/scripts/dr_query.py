#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""不良率系统开放接口命令行客户端（仅用标准库，可直接拷到公网机器运行）

登录复用接口文档中的认证接口换取 session_id，之后的请求通过 Cookie 携带会话。
输出统一为 UTF-8 JSON：成功 {"ok": true, "data": ...}；失败 {"ok": false, "error": {...}} 且退出码为 1。

用法示例：
    python dr_query.py ping
    python dr_query.py lookup --report supply --field proj_name_sn --keyword "PC服务器集中采购"
    python dr_query.py meta --report supply
    python dr_query.py query --report supply --filter "exceed_rate>0" --order "-exceed_rate" --fields "proj_name_sn,wldm,xsnf,sjbll,gysllbll,exceed_rate"
    python dr_query.py aggregate --report supply --group-by "proj_name_sn" --metrics "sum_sjgz,ratio:sjgz/xl"
"""
import argparse
import configparser
import hashlib
import json
import os
import re
import socket
import ssl
import sys
import tempfile
import time
import traceback
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
SESSION_TTL = 30 * 60
FETCH_PAGE_SIZE = 1000
DEFAULT_PREVIEW = 50
DEFAULT_MAX_ROWS = 50000
DEFAULT_LOOKUP = 20

DEFAULTS = {
    'base_url': '', 'l': '', 'p': '', 'd': '',
    'auth_path': '/quotationApi/sn/authenticate',
    'query_path': '/quotationApi/defect_rate',
    'cookie_name': 'session_id',
    'timeout': '60',
    'verify_ssl': 'true',
    'cache_session': 'true',
}
ENV_KEYS = {'base_url': 'DR_BASE_URL', 'l': 'DR_LOGIN', 'p': 'DR_PASSWORD', 'd': 'DR_DB'}
# 报表与维度参数的对应关系，用于把命令行选项翻译成接口入参
REPORT_DIMS = {
    'supply': {'flag': 'flag'},
    'warranty': {'year_mode': 'year_mode', 'category_mode': 'category_mode'},
    'memory': {'memory_type': 'memory_type', 'category_mode': 'category_mode', 'year': 'year'},
    'rolling': {'year_range': 'year_range', 'category_mode': 'category_mode'},
}
# 选项名 → 参数名（多个报表共用 category_mode，argparse 目标统一去掉连字符）
OPTION_PARAMS = {
    'flag': 'flag', 'year_mode': 'year_mode', 'category_mode': 'category_mode',
    'memory_type': 'memory_type', 'year': 'year', 'year_range': 'year_range',
}
# 这些选项的值可能以 - 开头（如 --order "-exceed_rate"），需要改写成 --选项=值 再交给 argparse
VALUE_OPTIONS = {
    '--filter', '--filters', '--order', '--fields', '--params-json', '--group-by', '--metrics', '--save',
    '--out', '--from-json', '--flag', '--year', '--year-range', '--year-mode', '--category-mode',
    '--memory-type', '--preview', '--page', '--page-size', '--limit', '--max-rows', '--keyword',
}


def config_path():
    # 每次调用时读取环境变量，避免导入时就固定路径
    return os.environ.get('DR_CONFIG') or os.path.join(HERE, 'config.ini')


def normalize_argv(argv):
    argv = sys.argv[1:] if argv is None else argv
    result = []
    index = 0
    while index < len(argv):
        token = argv[index]
        if token in VALUE_OPTIONS and index + 1 < len(argv) and argv[index + 1].startswith('-'):
            result.append('%s=%s' % (token, argv[index + 1]))
            index += 2
            continue
        result.append(token)
        index += 1
    return result


class DrError(Exception):
    """kind：config / network / auth / param / server / http"""

    def __init__(self, kind, message):
        super(DrError, self).__init__(message)
        self.kind = kind


# ──────────────────────────────────────────────
# 配置与会话缓存
# ──────────────────────────────────────────────

def load_config():
    cfg = dict(DEFAULTS)
    path = config_path()
    if os.path.exists(path):
        parser = configparser.ConfigParser(interpolation=None)
        try:
            parser.read(path, encoding='utf-8')
        except (configparser.Error, UnicodeDecodeError) as error:
            raise DrError('config', '配置文件 %s 格式错误：%s' % (path, error))
        if parser.has_section('api'):
            for key in cfg:
                cfg[key] = parser.get('api', key, fallback=cfg[key]).strip()
    # 环境变量优先：便于沙箱注入凭据而不落盘
    for key, env in ENV_KEYS.items():
        if os.environ.get(env):
            cfg[key] = os.environ[env]
    missing = [key for key in ('base_url', 'l', 'p', 'd') if not cfg[key]]
    if missing:
        raise DrError('config', '未配置：%s。请把 config.ini.template 复制为 scripts/config.ini 并填写 [api]，'
                                '或设置环境变量 DR_BASE_URL / DR_LOGIN / DR_PASSWORD / DR_DB' % '、'.join(missing))
    cfg['base_url'] = cfg['base_url'].rstrip('/')
    try:
        cfg['timeout'] = float(cfg['timeout'])
    except ValueError:
        raise DrError('config', 'timeout 必须是数字（秒）')
    cfg['verify_ssl'] = cfg['verify_ssl'].lower() in ('1', 'true', 'yes', 'on')
    cfg['cache_session'] = cfg['cache_session'].lower() in ('1', 'true', 'yes', 'on')
    return cfg


def _cache_path(cfg):
    key = hashlib.sha1('|'.join([cfg['base_url'], cfg['l'], cfg['d']]).encode('utf-8')).hexdigest()[:16]
    return os.path.join(tempfile.gettempdir(), 'dr_session_%s.json' % key)


def _load_session(cfg):
    try:
        with open(_cache_path(cfg), 'r', encoding='utf-8') as fp:
            cache = json.load(fp)
        if time.time() - cache.get('ts', 0) < SESSION_TTL:
            return cache.get('sid')
    except (OSError, ValueError):
        pass
    return None


def _save_session(cfg, sid):
    if not cfg.get('cache_session', True):
        return
    try:
        with open(_cache_path(cfg), 'w', encoding='utf-8') as fp:
            json.dump({'sid': sid, 'ts': time.time()}, fp)
    except OSError:
        pass  # 缓存只用于减少登录次数，写不了不影响查询


# ──────────────────────────────────────────────
# HTTP 客户端
# ──────────────────────────────────────────────

class DrClient(object):
    def __init__(self, cfg=None):
        self.cfg = cfg or load_config()
        self.sid = _load_session(self.cfg)
        context = None
        if self.cfg['base_url'].startswith('https') and not self.cfg['verify_ssl']:
            # 仅为自签名证书环境保留的开关，默认校验证书
            context = ssl.create_default_context()
            context.check_hostname = False
            context.verify_mode = ssl.CERT_NONE
        self._context = context

    def _post(self, path, params, with_session=True):
        url = self.cfg['base_url'] + path
        # 按接口文档发扁平 JSON：quotationApi 接口都从请求体顶层取参，包进 JSON-RPC 的 params 会取不到
        body = json.dumps(params, ensure_ascii=False)
        headers = {'Content-Type': 'application/json', 'Accept': 'application/json'}
        if with_session:
            headers['Cookie'] = '%s=%s' % (self.cfg['cookie_name'], self.sid)
        request = urllib.request.Request(url, data=body.encode('utf-8'), headers=headers, method='POST')
        for attempt in range(3):
            try:
                with urllib.request.urlopen(request, timeout=self.cfg['timeout'], context=self._context) as response:
                    return json.loads(response.read().decode('utf-8'))
            except urllib.error.HTTPError as error:
                detail = ''
                try:
                    detail = error.read().decode('utf-8', 'replace')
                except Exception:
                    # 读取错误体失败不掩盖原始错误
                    detail = ''
                if error.code in (401, 403):
                    raise DrError('auth', '会话无效（HTTP %s），请重新登录' % error.code)
                if error.code == 404:
                    raise DrError('http', '接口不存在（HTTP 404）：%s，请确认不良率模块已升级且网关已放行该路径' % path)
                if error.code >= 500 and attempt < 2:
                    time.sleep(2 ** attempt)
                    continue
                raise DrError('http', 'HTTP %s：%s' % (error.code, detail[:300]))
            except (urllib.error.URLError, socket.timeout, OSError) as error:
                if attempt == 2:
                    raise DrError('network', '无法连接不良率系统 %s：%s（请确认当前网络可访问 base_url）' % (
                        self.cfg['base_url'], getattr(error, 'reason', error)))
                time.sleep(2 ** attempt)
        raise DrError('network', '请求失败：重试次数已用完')

    def login(self, force=False):
        if self.sid and not force:
            return
        payload = self._post(self.cfg['auth_path'],
                             {'l': self.cfg['l'], 'p': self.cfg['p'], 'd': self.cfg['d']}, with_session=False)
        result = payload.get('result', payload) if isinstance(payload, dict) else {}
        data = result.get('data') if isinstance(result, dict) else None
        if not isinstance(result, dict) or result.get('code') != 200 or not (data or {}).get('session_id'):
            message = result.get('message') if isinstance(result, dict) else payload
            raise DrError('auth', '登录失败：%s（请检查 config.ini 中的 l / p / d）' % message)
        self.sid = data['session_id']
        _save_session(self.cfg, self.sid)

    def _call(self, path, params, retry_auth=True):
        if not self.sid:
            self.login()
        payload = self._post(path, params)
        if not isinstance(payload, dict):
            raise DrError('server', '接口返回格式异常：%s' % json.dumps(payload, ensure_ascii=False)[:300])
        if 'error' in payload:
            error = payload.get('error') or {}
            if retry_auth and error.get('code') == 100:
                # Odoo 会话过期：清缓存重新登录后再试一次
                self.login(force=True)
                return self._call(path, params, retry_auth=False)
            raise DrError('server', '接口返回错误：%s' % error.get('message', error))
        result = payload.get('result')
        if not isinstance(result, dict) or 'code' not in result:
            raise DrError('server', '接口返回格式异常：%s' % json.dumps(payload, ensure_ascii=False)[:300])
        if result.get('code') != 200:
            raise DrError('param' if result.get('code') == 400 else 'server',
                          result.get('message') or '接口返回失败')
        return result.get('data')

    def ping(self):
        reports = []
        for item in self.meta().get('reports', []):
            reports.append({'report': item['report'], 'name': item['name'], 'row_count': item.get('row_count'),
                            'refreshed_at': item.get('refreshed_at')})
        return {'base_url': self.cfg['base_url'], 'login': self.cfg['l'], 'reports': reports}

    def meta(self):
        return self._call(self.cfg['query_path'] + '/meta', {})

    def query(self, report, params):
        return self._call(self.cfg['query_path'] + '/query', dict(params, report=report))

    def aggregate(self, report, params):
        return self._call(self.cfg['query_path'] + '/aggregate', dict(params, report=report))

    def query_all(self, report, params, max_rows=DEFAULT_MAX_ROWS):
        """按服务端单页上限翻页拉取，直到取完或达到 max_rows"""
        first = self.query(report, dict(params, page=1, page_size=FETCH_PAGE_SIZE))
        total = int(first.get('total') or 0)
        records = list(first.get('records') or [])
        truncated = False
        page = 1
        page_size = first.get('page_size') or FETCH_PAGE_SIZE
        while len(records) < total and len(records) < max_rows:
            page += 1
            chunk = self.query(report, dict(params, page=page, page_size=page_size))
            rows = chunk.get('records') or []
            if not rows:
                break
            records.extend(rows)
        if len(records) > max_rows:
            records, truncated = records[:max_rows], True
        first.update({'records': records, 'fetched': len(records), 'truncated': truncated,
                      'page': 1, 'page_size': len(records), 'pages': 1})
        return first


# ──────────────────────────────────────────────
# 命令行参数解析
# ──────────────────────────────────────────────

_KEYWORD_FILTER = re.compile(
    r'^\s*([A-Za-z_][A-Za-z0-9_]*)\s+(not\s+in|in|is\s+not\s+null|is\s+null|not\s+null)\s*(.*)$', re.I)
# 长操作符在前，保证 "!=" 不被识别成 "="
_SYMBOL_FILTERS = [('>=', 'gte'), ('<=', 'lte'), ('!=', 'neq'), ('<>', 'neq'), ('=~', 'like'), ('~', 'like'),
                   ('>', 'gt'), ('<', 'lt'), ('=', 'eq')]


def parse_filter(text):
    """把 "exceed_rate>0" / "xsnf!=汇总" / "wldm~302-" / "wldm in (a,b)" / "xl is null" 解析成接口筛选条件"""
    text = text.strip()
    keyword = _KEYWORD_FILTER.match(text)
    if keyword:
        field, word, rest = keyword.group(1), re.sub(r'\s+', ' ', keyword.group(2).lower()), keyword.group(3).strip()
        if word in ('in', 'not in'):
            values = [value.strip() for value in rest.strip('()').split(',')] if rest.strip('()') else []
            return {'field': field, 'op': word.replace(' ', '_'), 'value': values}
        return {'field': field, 'op': 'not_null' if 'not' in word else 'is_null'}
    best = None
    for symbol, op in _SYMBOL_FILTERS:
        index = text.find(symbol)
        if index <= 0:
            continue
        # 位置相同取更长的操作符；位置更靠前的优先（值里出现符号时以第一个为准）
        if best is None or index < best[0] or (index == best[0] and len(symbol) > len(best[1])):
            best = (index, symbol, op)
    if not best:
        raise DrError('param', '筛选条件格式错误：%s。示例：exceed_rate>0、xsnf!=汇总、wldm~302-、wldm in (a,b)、xl is null' % text)
    index, symbol, op = best
    return {'field': text[:index].strip(), 'op': op, 'value': text[index + len(symbol):].strip()}


def parse_filters(raw_filters, raw_json):
    filters = []
    if raw_json:
        try:
            filters = json.loads(raw_json)
        except ValueError:
            raise DrError('param', '--filters 不是合法的 JSON 数组：%s' % raw_json[:80])
        if not isinstance(filters, list):
            raise DrError('param', '--filters 必须是 JSON 数组')
    return filters + [parse_filter(item) for item in (raw_filters or [])]


def parse_metrics(text):
    if not text:
        return None
    text = text.strip()
    if text.startswith('['):
        try:
            return json.loads(text)
        except ValueError:
            raise DrError('param', '--metrics 不是合法的 JSON 数组：%s' % text[:80])
    metrics = []
    for token in [item.strip() for item in text.split(',') if item.strip()]:
        # ratio:分子/分母[:别名] → {"func": "ratio", ...}；其余简写交给服务端解析
        if token.lower().startswith('ratio:'):
            match = re.match(
                r'^ratio:([A-Za-z_][A-Za-z0-9_]*)/([A-Za-z_][A-Za-z0-9_]*)(?::([A-Za-z_][A-Za-z0-9_]*))?$', token)
            if not match:
                raise DrError('param', 'ratio 指标格式错误：%s，应为 ratio:分子/分母[:别名]' % token)
            metric = {'func': 'ratio', 'numerator': match.group(1), 'denominator': match.group(2)}
            if match.group(3):
                metric['as'] = match.group(3)
            metrics.append(metric)
        else:
            metrics.append(token)
    return metrics


def split_list(text, name):
    if not text:
        return None
    items = [item.strip() for item in text.split(',') if item.strip()]
    if not items:
        raise DrError('param', '%s 不能为空' % name)
    return items


def build_params(args, report):
    if report not in REPORT_DIMS:
        raise DrError('param', '不支持的报表：%s，可选值：%s' % (report, ' / '.join(REPORT_DIMS)))
    params = {}
    for option, param in OPTION_PARAMS.items():
        value = getattr(args, option, None)
        if value is None:
            continue
        if param not in REPORT_DIMS[report]:
            raise DrError('param', '--%s 不是报表 %s 的维度参数（可选：%s）' % (
                option, report, ' / '.join(REPORT_DIMS[report])))
        params[param] = value
    filters = parse_filters(args.filter, args.filters)
    if filters:
        params['filters'] = filters
    order = split_list(args.order, '--order')
    if order:
        params['order'] = order
    fields = split_list(args.fields, '--fields')
    if fields:
        params['fields'] = fields
    if args.params_json:
        try:
            extra = json.loads(args.params_json)
        except ValueError:
            raise DrError('param', '--params-json 不是合法的 JSON 对象：%s' % args.params_json[:80])
        if not isinstance(extra, dict):
            raise DrError('param', '--params-json 必须是 JSON 对象')
        params.update(extra)
    return params


def build_parser():
    parser = argparse.ArgumentParser(
        description='不良率系统开放接口客户端（输出 JSON）',
        epilog='筛选示例：--filter "exceed_rate>0" --filter "is_na_customer=是" --filter "wldm~302-" --filter "xsnf!=汇总"')
    sub = parser.add_subparsers(dest='command')
    sub.required = True

    meta = sub.add_parser('meta', help='报表元数据：维度选项、字段字典、行数、数据刷新时间')
    meta.add_argument('--report', help='只看某个报表：supply / warranty / memory / rolling')

    ping = sub.add_parser('ping', help='检查登录与数据新鲜度')

    lookup = sub.add_parser('lookup', help='按关键词列出库里实际存在的名称，确认完整名称后再查')
    _add_report_args(lookup)
    lookup.add_argument('--field', required=True, help='要查找的文本字段，如 proj_name_sn / wlmc / category')
    lookup.add_argument('--keyword', default='', help='关键词（包含匹配，不区分大小写）；留空则按行数列出全部')
    lookup.add_argument('--limit', type=int, help='最多列出多少个名称，默认 %s，上限 500' % DEFAULT_LOOKUP)

    query = sub.add_parser('query', help='明细查询（与页面数据一致）')
    _add_report_args(query)
    query.add_argument('--page', type=int, help='页码，从 1 开始')
    query.add_argument('--page-size', type=int, help='每页条数，服务端上限 1000')
    query.add_argument('--all', action='store_true', help='自动翻页拉取全部结果（受 --max-rows 限制）')
    query.add_argument('--max-rows', type=int, default=DEFAULT_MAX_ROWS, help='--all 时的行数上限，默认 %s' % DEFAULT_MAX_ROWS)

    aggregate = sub.add_parser('aggregate', help='分组聚合 / Top N')
    _add_report_args(aggregate)
    aggregate.add_argument('--group-by', required=True, help='分组字段，逗号分隔，最多 3 个')
    aggregate.add_argument('--metrics', help='指标：count / sum_sjgz / 字段名(默认求和) / ratio:分子/分母；或 JSON 数组')
    aggregate.add_argument('--limit', type=int, help='返回行数，默认 50，上限 500')

    for item in (query, aggregate, lookup):
        item.add_argument('--preview', type=int, default=DEFAULT_PREVIEW,
                          help='终端只输出前 N 条（默认 %s），完整数据用 --save 保存' % DEFAULT_PREVIEW)
        item.add_argument('--save', help='把完整结果保存为 JSON 文件，终端只输出前 --preview 条')
        item.add_argument('--raw', action='store_true', help='终端输出完整记录，不做预览截断')
    return parser


def _add_report_args(parser, report_required=True):
    parser.add_argument('--report', required=report_required, help='supply / warranty / memory / rolling')
    parser.add_argument('--flag', help='[supply] 0=物料维度，1=项目维度（默认 1）')
    parser.add_argument('--year-mode', help='[warranty] natural=自然年，nth_year=汇总第几年')
    parser.add_argument('--category-mode', help='[warranty/rolling/memory] 物料/分类维度，取值见 meta')
    parser.add_argument('--memory-type', help='[memory] DDR4内存 / DDR5内存')
    parser.add_argument('--year', help='[memory] 年份，如 2026')
    parser.add_argument('--year-range', help='[rolling] 年份范围，如 2025-2026')
    parser.add_argument('--filter', action='append', help='筛选条件，可重复：字段 操作符 值（~ 为包含匹配）')
    parser.add_argument('--filters', help='筛选条件 JSON 数组（需要字段间比较等高级用法时使用）')
    parser.add_argument('--order', help='排序：字段升序，-字段 降序，逗号分隔')
    parser.add_argument('--fields', help='返回字段，逗号分隔；默认返回页面展示字段')
    parser.add_argument('--params-json', help='附加接口入参（JSON 对象），会覆盖上面的选项')


# ──────────────────────────────────────────────
# 输出
# ──────────────────────────────────────────────

def _write_stdout(text):
    # 统一按 UTF-8 输出，避免 Windows 控制台默认 GBK 导致中文乱码
    text += '\n'
    buffer = getattr(sys.stdout, 'buffer', None)
    if buffer is not None:
        buffer.write(text.encode('utf-8'))
        buffer.flush()
    else:
        sys.stdout.write(text)


def emit(result):
    _write_stdout(json.dumps(result, ensure_ascii=False, separators=(',', ':')))


def trim_records(data, preview, save_path, meta=None):
    """控制终端输出量：完整结果落盘，终端只保留前 preview 条"""
    records = data.get('records') or []
    output = dict(data)
    if save_path:
        directory = os.path.dirname(os.path.abspath(save_path))
        if not os.path.isdir(directory):
            os.makedirs(directory)
        # 保存时带上查询参数，便于 dr_export.py --from-json 复述筛选条件
        with open(save_path, 'w', encoding='utf-8') as fp:
            json.dump(dict(meta or {}, data=data), fp, ensure_ascii=False, indent=1)
        output['saved_to'] = os.path.abspath(save_path)
    shown = records if preview is None else records[:preview]
    output['records'] = shown
    if len(shown) < len(records):
        output['omitted'] = len(records) - len(shown)
        output['hint'] = ('终端仅输出前 %d 条；完整 %d 条%s。缩窄筛选条件，或加 --save <文件> / --preview N / --raw'
                          % (len(shown), len(records), '已保存到 %s' % output.get('saved_to', '')
                             if save_path else '未输出'))
    # 查空不等于没有数据：带上筛选条件却查空时，多半是筛选值写法与库里不一致
    if not records and ((meta or {}).get('params') or {}).get('filters'):
        output['hint'] = ('未匹配到数据不代表系统里没有。先核对维度取值与筛选值的写法；'
                          '按名称等文本字段筛选时，先用 lookup 确认库里的完整名称再查')
    return output


def build_request(args):
    """把命令行参数组装成接口调用：(动作, 报表, 入参)；ping / meta 没有业务入参"""
    if args.command in ('ping', 'meta'):
        return args.command, None, None
    params = build_params(args, args.report)
    if args.command == 'aggregate':
        params['group_by'] = split_list(args.group_by, '--group-by')
        metrics = parse_metrics(args.metrics)
        if metrics:
            params['metrics'] = metrics
        if args.limit is not None:
            params['limit'] = args.limit
    return args.command, args.report, params


def build_lookup_params(args):
    """lookup 复用聚合接口：按字段分组计数，关键词用包含匹配过滤"""
    params = build_params(args, args.report)
    if args.keyword:
        params['filters'] = (params.get('filters') or []) + [
            {'field': args.field, 'op': 'like', 'value': args.keyword}]
    params['group_by'] = [args.field]
    params['metrics'] = ['count']
    params['order'] = ['-count']
    params['limit'] = args.limit if args.limit is not None else DEFAULT_LOOKUP
    return params


def lookup_values(client, args, params):
    data = client.aggregate(args.report, params)
    rows = [{'value': row.get(args.field), 'count': row.get('count')} for row in data.get('records') or []]
    result = {
        'report': args.report,
        'field': args.field,
        'keyword': args.keyword,
        'context': data.get('context'),
        'total_groups': len(rows),
        'limit': params['limit'],
        # 命中数达到上限说明还有同名分组未列出，需细化关键词
        'truncated': len(rows) >= params['limit'],
        'records': rows,
        'refreshed_at': data.get('refreshed_at'),
    }
    if args.keyword and args.keyword.strip() and len(rows) >= params['limit']:
        result['hint'] = '命中名称达到上限，可能未列全：请加更具体的关键词（如同时带客户名与批次词）'
    return result


def run(args):
    client = DrClient()
    if args.command == 'ping':
        return client.ping()
    if args.command == 'meta':
        data = client.meta()
        if args.report:
            matches = [item for item in data.get('reports', []) if item['report'] == args.report]
            if not matches:
                raise DrError('param', '不支持的报表：%s，可选值：%s' % (args.report, ' / '.join(REPORT_DIMS)))
            data = dict(data, reports=matches)
        return data
    if args.command == 'lookup':
        params = build_lookup_params(args)
        meta = {'command': 'lookup', 'report': args.report, 'params': params}
        return trim_records(lookup_values(client, args, params), None if args.raw else args.preview, None, meta)
    action, report, params = build_request(args)
    meta = {'command': action, 'report': report, 'params': params}
    if action == 'query':
        if getattr(args, 'all', False):
            return trim_records(client.query_all(report, params, args.max_rows),
                                None if args.raw else args.preview, args.save, meta)
        return trim_records(client.query(report, params), None if args.raw else args.preview, args.save, meta)
    return trim_records(client.aggregate(report, params), None if args.raw else args.preview, args.save, meta)


def main(argv=None):
    parser = build_parser()
    try:
        args = parser.parse_args(normalize_argv(argv))
        if getattr(args, 'page_size', None) and args.page_size > FETCH_PAGE_SIZE:
            raise DrError('param', '--page-size 不能超过 %s' % FETCH_PAGE_SIZE)
        emit({'ok': True, 'data': run(args)})
        return 0
    except DrError as error:
        emit({'ok': False, 'error': {'type': error.kind, 'message': str(error)}})
        return 1
    except Exception as error:
        # 未预期异常：输出类型与信息；设置 DR_DEBUG=1 时在 stderr 打印完整堆栈便于排障
        if os.environ.get('DR_DEBUG'):
            traceback.print_exc()
        emit({'ok': False, 'error': {'type': 'unknown', 'message': '%s: %s' % (type(error).__name__, error)}})
        return 1


if __name__ == '__main__':
    sys.exit(main())
