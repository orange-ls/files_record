#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""不良率数据导出 Excel（自动翻页拉全量，在本地生成文件）

用法示例：
    python dr_export.py --report supply --flag 1 --filter "exceed_rate>0" --out "不良率异常项目.xlsx"
    python dr_export.py --from-json result.json --out "result.xlsx"

未安装 openpyxl 时自动降级为 CSV（UTF-8 BOM，可直接用 Excel 打开）。
输出 JSON：{"ok": true, "data": {"file": ..., "rows": ..., "format": ...}}
"""
import argparse
import csv
import datetime
import json
import os
import re
import sys
import traceback

from dr_query import (DEFAULT_MAX_ROWS, DrClient, DrError, _add_report_args, build_params, emit,
                      normalize_argv)

MAX_COL_WIDTH = 50
MIN_COL_WIDTH = 10
INVALID_SHEET_CHARS = re.compile(r'[\\/*?:\[\]]')


def _safe_value(value):
    # 以 = 开头的文本加前导空格，防止被 Excel 当作公式执行
    if isinstance(value, str):
        return ' ' + value if value.startswith('=') else value
    return value


def _column_widths(headers):
    widths = []
    for header in headers:
        text = str(header)
        # 中文字符按 2 个宽度估算
        length = sum(2 if ord(char) > 127 else 1 for char in text)
        widths.append(max(MIN_COL_WIDTH, min(MAX_COL_WIDTH, length + 4)))
    return widths


def write_xlsx(path, sheet_name, columns, records, notes):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    thin = Side(border_style='thin')
    border = Border(top=thin, left=thin, right=thin, bottom=thin)
    alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
    head_font = Font(name='微软雅黑', bold=True, color='000000', size=12)
    head_fill = PatternFill(fill_type='solid', fgColor='FFFF00')
    data_font = Font(name='宋体', size=11, color='000000')

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = sheet_name
    headers = [column['label'] for column in columns]
    widths = _column_widths(headers)
    for index, header in enumerate(headers, 1):
        cell = sheet.cell(1, index, value=header)
        cell.font, cell.fill, cell.border, cell.alignment = head_font, head_fill, border, alignment
        sheet.column_dimensions[get_column_letter(index)].width = widths[index - 1]
    for row_index, record in enumerate(records, 2):
        for col_index, column in enumerate(columns, 1):
            cell = sheet.cell(row_index, col_index, value=_safe_value(record.get(column['name'])))
            cell.font, cell.border, cell.alignment = data_font, border, alignment
    sheet.freeze_panes = 'A2'
    if records:
        sheet.auto_filter.ref = 'A1:%s%d' % (get_column_letter(len(columns)), len(records) + 1)

    note_sheet = workbook.create_sheet('查询说明')
    for row_index, (name, value) in enumerate(notes, 1):
        note_sheet.cell(row_index, 1, value=name).font = head_font
        note_sheet.cell(row_index, 2, value=value)
    note_sheet.column_dimensions['A'].width = 16
    note_sheet.column_dimensions['B'].width = 80
    workbook.save(path)


def write_csv(path, columns, records, notes):
    with open(path, 'w', encoding='utf-8-sig', newline='') as fp:
        writer = csv.writer(fp)
        for name, value in notes:
            writer.writerow([name, value])
        writer.writerow([])
        writer.writerow([column['label'] for column in columns])
        for record in records:
            writer.writerow([_safe_value(record.get(column['name'])) for column in columns])


def _columns(data):
    labels = data.get('field_labels') or {}
    if data.get('fields'):
        return [{'name': name, 'label': labels.get(name, name)} for name in data['fields']]
    return [dict(column) for column in data.get('columns') or []]


def _notes(data, params):
    context = '，'.join('%s=%s' % (key, value) for key, value in sorted((data.get('context') or {}).items()))
    filters = json.dumps(params.get('filters'), ensure_ascii=False) if params.get('filters') else '无'
    return [
        ('报表', data.get('name') or data.get('report') or ''),
        ('维度', context or '无'),
        ('筛选条件', filters),
        ('分组/指标', json.dumps(params.get('metrics'), ensure_ascii=False) if params.get('metrics') else '无'),
        ('数据刷新时间', data.get('refreshed_at') or '未知'),
        ('导出时间', datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')),
        ('记录数', len(data.get('records') or [])),
    ]


def default_output(report):
    return '不良率_%s_%s.xlsx' % (report, datetime.datetime.now().strftime('%Y%m%d_%H%M%S'))


def export_data(data, params, out_path):
    columns = _columns(data)
    records = data.get('records') or []
    notes = _notes(data, params)
    stem = os.path.splitext(out_path)[0]
    try:
        sheet_name = INVALID_SHEET_CHARS.sub('_', (data.get('name') or data.get('report') or 'Sheet'))[:31]
        write_xlsx(out_path, sheet_name, columns, records, notes)
        return {'file': os.path.abspath(out_path), 'format': 'xlsx'}
    except ImportError:
        csv_path = stem + '.csv'
        write_csv(csv_path, columns, records, notes)
        return {'file': os.path.abspath(csv_path), 'format': 'csv',
                'hint': '未安装 openpyxl，已导出 CSV；执行 pip install openpyxl 后可导出 xlsx'}


def run(args):
    params = {}
    if args.from_json:
        if not os.path.isfile(args.from_json):
            raise DrError('param', '文件不存在：%s' % args.from_json)
        with open(args.from_json, 'r', encoding='utf-8') as fp:
            saved = json.load(fp)
        # 兼容 dr_query.py --save 的包装格式（含 params）和纯 data 两种文件
        wrapped = isinstance(saved, dict) and isinstance(saved.get('data'), dict)
        data = saved['data'] if wrapped else saved
        params = (saved.get('params') if wrapped else None) or {}
    else:
        params = build_params(args, args.report)
        data = DrClient().query_all(args.report, params, args.max_rows)
        if data.get('truncated'):
            raise DrError('param', '结果超过 --max-rows=%s 已截断，请缩窄筛选条件' % args.max_rows)
    out_path = args.out or default_output(data.get('report') or 'data')
    directory = os.path.dirname(os.path.abspath(out_path))
    if not os.path.isdir(directory):
        os.makedirs(directory)
    if os.path.splitext(out_path)[1].lower() != '.xlsx':
        out_path += '.xlsx'
    result = export_data(data, params, out_path)
    result['rows'] = len(data.get('records') or [])
    return result


def build_parser():
    parser = argparse.ArgumentParser(description='不良率数据导出 Excel / CSV（输出 JSON）')
    parser.add_argument('--out', help='输出文件路径（.xlsx）；目录不存在会自动创建')
    parser.add_argument('--max-rows', type=int, default=DEFAULT_MAX_ROWS, help='最多导出行数，默认 %s' % DEFAULT_MAX_ROWS)
    _add_report_args(parser, report_required=False)
    parser.add_argument('--from-json', help='从 dr_query.py --save 保存的 JSON 文件导出，不再访问接口')
    return parser


def main(argv=None):
    try:
        args = build_parser().parse_args(normalize_argv(argv))
        if not args.from_json and not args.report:
            raise DrError('param', '请指定 --report，或用 --from-json 从已保存的结果导出')
        emit({'ok': True, 'data': run(args)})
        return 0
    except DrError as error:
        emit({'ok': False, 'error': {'type': error.kind, 'message': str(error)}})
        return 1
    except Exception as error:
        if os.environ.get('DR_DEBUG'):
            traceback.print_exc()
        emit({'ok': False, 'error': {'type': 'unknown', 'message': '%s: %s' % (type(error).__name__, error)}})
        return 1


if __name__ == '__main__':
    sys.exit(main())
