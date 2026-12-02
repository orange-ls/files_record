# -*- coding: utf-8 -*-
"""不良率开放接口离线单测：python xc_addons/xc_defect_rate/scripts/test_defect_rate_open_api.py

不依赖 Odoo 运行环境，验证 SQL 白名单/参数化、异常口径与接口返回结构。
"""
import decimal
import importlib
import sys
import types
import unittest
from pathlib import Path


MODULE_DIR = Path(__file__).resolve().parents[1]
ENGINE_NAME = "xc_addons.xc_defect_rate.report_query_engine"
CONTROLLER_NAME = "xc_addons.xc_defect_rate.controllers.defect_rate_open_api"
MODEL_NAME = "xc_addons.xc_defect_rate.models.defect_rate_open_query"


def _register_package(name, path):
    if name not in sys.modules:
        package = types.ModuleType(name)
        package.__path__ = [str(path)]
        sys.modules[name] = package


def _install_odoo_stubs():
    odoo = types.ModuleType("odoo")
    http = types.ModuleType("odoo.http")

    class Controller(object):
        pass

    class Request(object):
        def __init__(self):
            self.jsonrequest = {}
            self.env = None

    http.Controller = Controller
    http.request = Request()

    def route(*args, **kwargs):
        def decorator(func):
            func.routing = {"routes": args[0], "auth": kwargs.get("auth"), "methods": kwargs.get("methods")}
            return func
        return decorator

    http.route = route
    odoo.http = http
    # 模型文件只用到 @api.model 装饰器和 AbstractModel 基类，原样透传即可
    api = types.ModuleType("odoo.api")
    api.model = lambda func: func
    models = types.ModuleType("odoo.models")
    models.AbstractModel = type("AbstractModel", (object,), {})
    odoo.api = api
    odoo.models = models
    sys.modules.setdefault("odoo", odoo)
    sys.modules.setdefault("odoo.http", http)
    sys.modules.setdefault("odoo.api", api)
    sys.modules.setdefault("odoo.models", models)


_install_odoo_stubs()
_register_package("xc_addons", MODULE_DIR.parent)
_register_package("xc_addons.xc_defect_rate", MODULE_DIR)
_register_package("xc_addons.xc_defect_rate.models", MODULE_DIR / "models")
_register_package("xc_addons.xc_defect_rate.controllers", MODULE_DIR / "controllers")

engine = importlib.import_module(ENGINE_NAME)
model_module = importlib.import_module(MODEL_NAME)
controller = importlib.import_module(CONTROLLER_NAME)


class QueryEngineTest(unittest.TestCase):
    def test_unknown_report_rejected(self):
        with self.assertRaisesRegex(engine.QueryParamError, "不支持的报表"):
            engine.build_query_sql("unknown")

    def test_rate_numeric_expression_uses_non_capturing_group(self):
        # PG 的 substring 遇捕获分组只返回分组内容（'46.88%' → '.88'），必须用 (?:...)
        expression = engine._rate_num("sjbll")

        self.assertIn("substring(\"sjbll\" from '^[0-9]+(?:[.][0-9]+)?')", expression)
        self.assertNotIn("([.][0-9]+)", expression)
        self.assertNotIn("%", expression.replace("%s", ""))

    def test_supply_default_context_and_fields(self):
        spec = engine.build_query_sql("supply")

        self.assertEqual(spec["context"], {"flag": "1"})
        self.assertIn("proj_name_sn", spec["fields"])
        self.assertIn("is_na_customer", spec["fields"])
        self.assertNotIn("exceed_rate", spec["fields"])
        self.assertEqual(spec["count_values"], ["1"])
        self.assertEqual(spec["data_values"], ["1", 100, 0])
        # 维度列必须在内层带出，否则外层按维度过滤时报列不存在
        self.assertIn('"hw_gys_ratio", "flag" FROM supply_defect_rate) t WHERE t."flag" = %s',
                      spec["count_sql"])

    def test_supply_material_dimension_drops_project_fields(self):
        spec = engine.build_query_sql("supply", {"flag": "0"})

        self.assertNotIn("proj_name_sn", spec["fields"])
        self.assertNotIn("is_na_customer", spec["fields"])
        self.assertEqual(spec["data_values"], ["0", 100, 0])

    def test_invalid_dimension_rejected(self):
        with self.assertRaisesRegex(engine.QueryParamError, "维度 取值不合法"):
            engine.build_query_sql("supply", {"flag": "2"})
        with self.assertRaisesRegex(engine.QueryParamError, "年份范围 取值不合法"):
            engine.build_query_sql("rolling", {"year_range": "2025; DROP TABLE x"})

    def test_rolling_default_year_range(self):
        spec = engine.build_query_sql("rolling")

        self.assertRegex(spec["context"]["year_range"], r"^\d{4}-\d{4}$")
        self.assertEqual(spec["field_labels"]["month_01"][:4], spec["context"]["year_range"][:4])

    def test_anomaly_filter_is_parameterized(self):
        payload = "0; DROP TABLE supply_defect_rate; --"
        spec = engine.build_query_sql("supply", {
            "flag": "1",
            "filters": [
                {"field": "exceed_rate", "op": "gt", "value": "0"},
                {"field": "proj_name_sn", "op": "like", "value": payload},
            ],
        })

        self.assertIn('t."exceed_rate" > %s', spec["data_sql"])
        self.assertIn('(t."proj_name_sn" ILIKE %s)', spec["data_sql"])
        self.assertNotIn("DROP TABLE", spec["data_sql"])
        self.assertEqual(spec["data_values"], ["1", 0.0, "%0; DROP TABLE supply\\_defect\\_rate; --%", 100, 0])
        # 数值字段收到非数字直接拒绝，不会拼进 SQL
        with self.assertRaisesRegex(engine.QueryParamError, "必须是数字"):
            engine.build_query_sql("supply", {"filters": [
                {"field": "exceed_rate", "op": "gt", "value": payload}]})

    def test_user_input_never_reaches_sql_text(self):
        with self.assertRaisesRegex(engine.QueryParamError, "字段不存在"):
            engine.build_query_sql("supply", {"filters": [
                {"field": "1=1; --", "op": "eq", "value": "x"}]})
        with self.assertRaisesRegex(engine.QueryParamError, "操作符不合法"):
            engine.build_query_sql("supply", {"filters": [
                {"field": "wldm", "op": "; DROP TABLE x", "value": "1"}]})
        with self.assertRaisesRegex(engine.QueryParamError, "排序项不可用"):
            engine.build_query_sql("supply", {"order": [{"field": "create_uid", "dir": "desc"}]})
        with self.assertRaisesRegex(engine.QueryParamError, "不可查询的字段"):
            engine.build_query_sql("supply", {"fields": "id,create_date"})

    def test_neq_keeps_null_rows_and_in_is_coerced(self):
        spec = engine.build_query_sql("supply", {"filters": [
            ["xsnf", "neq", "汇总"],
            ["xsnf", "in", ["2024", "2025"]],
            ["xl", "gte", "100"],
        ]})

        self.assertIn('(t."xsnf" <> %s OR t."xsnf" IS NULL)', spec["data_sql"])
        self.assertIn('(t."xsnf" = ANY(%s))', spec["data_sql"])
        self.assertEqual(spec["data_values"], ["1", "汇总", ["2024", "2025"], 100, 100, 0])

    def test_empty_in_matches_nothing(self):
        spec = engine.build_query_sql("supply", {"filters": [["wldm", "in", []]]})

        self.assertIn("FALSE", spec["data_sql"])
        self.assertEqual(spec["data_values"], ["1", 100, 0])

    def test_like_is_contains_match(self):
        spec = engine.build_query_sql("supply", {"filters": [
            ["proj_name_sn", "like", "第二期"],
            ["wldm", "like", "302_001"],
            ["proj_name_sn", "like", "2022%"],
        ]})

        # 不带 % 的值自动两侧补 %：不补的话 ILIKE 退化成全等，按关键词查项目名会查空
        self.assertEqual(spec["data_values"], ["1", "%第二期%", "%302\\_001%", "2022%", 100, 0])
        # 自定义模式里的 % 与 _ 保持通配含义，不会被转义
        self.assertNotIn("2022\\%", str(spec["data_values"]))
        with self.assertRaisesRegex(engine.QueryParamError, "like 只能用于文本字段"):
            engine.build_query_sql("supply", {"filters": [["xl", "like", "1"]]})
        with self.assertRaisesRegex(engine.QueryParamError, "不支持操作符 like"):
            engine.build_query_sql("supply", {"filters": [
                {"field": "proj_name_sn", "op": "like", "value_field": "crm_no_sn"}]})

    def test_value_field_comparison(self):
        spec = engine.build_query_sql("supply", {"filters": [
            {"field": "sjbll_num", "op": "gt", "value_field": "gysllbll_num"}]})

        self.assertIn('t."sjbll_num" > t."gysllbll_num"', spec["data_sql"])
        self.assertEqual(spec["data_values"], ["1", 100, 0])
        with self.assertRaisesRegex(engine.QueryParamError, "类型不一致"):
            engine.build_query_sql("supply", {"filters": [
                {"field": "wldm", "op": "eq", "value_field": "xl"}]})

    def test_order_and_pagination(self):
        spec = engine.build_query_sql("supply", {
            "order": ["-exceed_rate", {"field": "wldm", "dir": "asc"}],
            "page": "3", "page_size": "50",
        })

        self.assertIn('ORDER BY t."exceed_rate" DESC NULLS LAST, t."wldm" ASC NULLS LAST '
                      'LIMIT %s OFFSET %s', spec["data_sql"])
        self.assertEqual(spec["data_values"], ["1", 50, 100])
        self.assertEqual(spec["page"], 3)
        with self.assertRaisesRegex(engine.QueryParamError, "page_size"):
            engine.build_query_sql("supply", {"page_size": 1001})

    def test_aggregate_top_n(self):
        spec = engine.build_aggregate_sql("supply", {
            "group_by": "proj_name_sn,wldm",
            "filters": [{"field": "xsnf", "op": "neq", "value": "汇总"}],
            "metrics": [
                {"func": "sum", "field": "sjgz"},
                {"func": "ratio", "numerator": "sjgz", "denominator": "xl", "as": "actual_rate"},
                "avg_sjgh",
            ],
            "limit": 10,
        })

        self.assertIn('SELECT t."proj_name_sn", t."wldm", SUM(t."sjgz") AS "sum_sjgz", '
                      'ROUND(SUM(t."sjgz") * 100.0 / NULLIF(SUM(t."xl"), 0), 2) AS "actual_rate", '
                      'AVG(t."sjgh") AS "avg_sjgh" FROM (', spec["sql"])
        self.assertIn("GROUP BY 1, 2 ORDER BY \"sum_sjgz\" DESC NULLS LAST LIMIT %s", spec["sql"])
        self.assertEqual(spec["values"], ["1", "汇总", 10])
        self.assertEqual([c["name"] for c in spec["columns"]],
                         ["proj_name_sn", "wldm", "sum_sjgz", "actual_rate", "avg_sjgh"])
        self.assertEqual(spec["columns"][3]["label"], "实际故障/销量(%)")

    def test_aggregate_validation(self):
        base = {"group_by": ["proj_name_sn"]}
        with self.assertRaisesRegex(engine.QueryParamError, "group_by 不能为空"):
            engine.build_aggregate_sql("supply", {})
        with self.assertRaisesRegex(engine.QueryParamError, "group_by 中不存在"):
            engine.build_aggregate_sql("supply", {"group_by": ["exceed_rate"]})
        with self.assertRaisesRegex(engine.QueryParamError, "排序项不可用"):
            engine.build_aggregate_sql("supply", dict(base, order=["wldm"]))
        with self.assertRaisesRegex(engine.QueryParamError, "别名重复"):
            engine.build_aggregate_sql("supply", dict(base, metrics=[
                {"func": "sum", "field": "sjgz"}, {"func": "sum", "field": "xl", "as": "sum_sjgz"}]))
        with self.assertRaisesRegex(engine.QueryParamError, "必须是数值字段"):
            engine.build_aggregate_sql("supply", dict(base, metrics=[{"func": "sum", "field": "wldm"}]))

    def test_aggregate_default_orders_by_first_metric(self):
        spec = engine.build_aggregate_sql("warranty", {"group_by": ["category"], "metrics": ["repair_num"]})

        self.assertIn('GROUP BY 1 ORDER BY "sum_repair_num" DESC NULLS LAST LIMIT %s', spec["sql"])
        self.assertEqual(spec["values"], ["natural", "material", 50])

    def test_describe_report_labels_follow_context(self):
        described = engine.describe_report("rolling")
        labels = {f["name"]: f["label"] for f in described["fields"]}

        self.assertEqual(labels["category"], "物料号")
        self.assertEqual(labels["month_12"], labels["month_01"][:4] + "/12-" + str(int(labels["month_01"][:4]) + 1) + "/11")
        self.assertTrue(all(f["derived"] for f in described["fields"] if f["name"].endswith("_num")))
        self.assertIn("trend_num", labels)

        trend = engine.build_query_sql("rolling", {"filters": [{"field": "trend_num", "op": "gt", "value": 0}]})
        self.assertIn('t."trend_num" > %s', trend["data_sql"])
        self.assertEqual(trend["data_values"], [trend["context"]["year_range"], "material", 0.0, 100, 0])

        warranty = engine.build_query_sql("warranty", {"category_mode": "big_type"})
        self.assertEqual(warranty["field_labels"]["category"], "备件大类")

        memory = engine.describe_report("memory", {"year": [{"value": "2026", "label": "2026"}]})
        year_dim = [d for d in memory["dims"] if d["name"] == "year"][0]
        self.assertEqual(year_dim["default"], str(engine.datetime.date.today().year))
        self.assertEqual(year_dim["options"], [{"value": "2026", "label": "2026"}])


class ScriptedCursor(object):
    """按 SQL 种类返回结果，并遵循真实游标语义：新执行的 SQL 会替换上一条尚未取走的结果"""

    def __init__(self):
        self.executed = []
        self.columns = []
        self.pending = []

    def execute(self, sql, values=None):
        self.executed.append(sql)
        if "COUNT(*), to_char" in sql:
            self.columns, self.pending = ["count", "refreshed_at"], [(17576, "2026-11-27 10:00:00")]
        elif "SELECT DISTINCT" in sql:
            self.columns, self.pending = ["year"], [("2025",), ("2026",)]
        elif sql.startswith("SELECT COUNT(*) FROM ("):
            self.columns, self.pending = ["count"], [(3,)]
        else:
            self.columns, self.pending = ["proj_name_sn", "sum_sjgz", "rate"], [
                ("项目1", decimal.Decimal("12"), decimal.Decimal("1.50"))]

    def fetchone(self):
        rows = self.fetchall()
        return rows[0] if rows else None

    def fetchall(self):
        rows, self.pending = self.pending, []
        return rows

    def dictfetchall(self):
        return [dict(zip(self.columns, row)) for row in self.fetchall()]


class RecordingCursor(object):
    def __init__(self):
        self.rollback_count = 0

    def rollback(self):
        self.rollback_count += 1


class RealModelTest(unittest.TestCase):
    """用真实模型类跑：光靠桩模型测不出模型内部的 SQL 执行顺序问题"""

    def setUp(self):
        self.cursor = ScriptedCursor()
        self.model = model_module.DefectRateOpenQuery()
        self.model._cr = self.cursor

    def test_aggregate_returns_its_own_rows_before_stat(self):
        result = self.model.aggregate("supply", {"group_by": ["proj_name_sn"], "metrics": ["sum_sjgz"]})

        # 刷新时间是在同一游标上追加查询得到的，不能把聚合结果冲掉
        self.assertEqual(result["records"], [{"proj_name_sn": "项目1", "sum_sjgz": 12.0, "rate": 1.5}])
        self.assertEqual(result["refreshed_at"], "2026-11-27 10:00:00")
        self.assertEqual(result["limit"], 50)
        self.assertTrue(self.cursor.executed[-1].startswith("SELECT COUNT(*), to_char"))

    def test_query_returns_page_rows_and_total(self):
        result = self.model.query("supply", {"flag": "1", "page_size": 2})

        self.assertEqual((result["total"], result["pages"], result["page_size"]), (3, 2, 2))
        self.assertEqual(result["context"], {"flag": "1"})
        self.assertEqual(len(result["records"]), 1)
        # 默认只返回页面展示字段，派生字段需显式指定
        self.assertEqual(sorted(result["field_labels"]), sorted(result["fields"]))
        self.assertIn("sjbll", result["field_labels"])
        self.assertNotIn("exceed_rate", result["field_labels"])
        with self.assertRaises(engine.QueryParamError):
            self.model.query("supply", {"flag": "9"})

    def test_meta_reports_dynamic_options_and_stats(self):
        data = self.model.get_meta()
        reports = {item["report"]: item for item in data["reports"]}

        self.assertEqual(sorted(reports), ["memory", "rolling", "supply", "warranty"])
        self.assertEqual((reports["supply"]["row_count"], reports["supply"]["refreshed_at"]), (17576, "2026-11-27 10:00:00"))
        memory_year = [dim for dim in reports["memory"]["dims"] if dim["name"] == "year"][0]
        self.assertEqual([item["value"] for item in memory_year["options"]], ["2025", "2026"])
        rolling_range = [dim for dim in reports["rolling"]["dims"] if dim["name"] == "year_range"][0]
        self.assertEqual([item["value"] for item in rolling_range["options"]], ["2025", "2026"])
        self.assertEqual(data["limits"], {"max_page_size": 1000, "max_agg_rows": 500})


class RecordingEnvironment(dict):
    def __init__(self):
        super().__init__()
        self.cr = RecordingCursor()


class QueryModelStub(object):
    def __init__(self, result=None, error=None):
        self.result = result
        self.error = error
        self.calls = []

    def query(self, report, params):
        self.calls.append(("query", report, params))
        if self.error:
            raise self.error
        return self.result


class ControllerTest(unittest.TestCase):
    def setUp(self):
        self.model = QueryModelStub(result={"total": 0, "records": []})
        self.request = controller.request
        self.env = RecordingEnvironment()
        self.env[controller._QUERY_MODEL] = self.model
        self.request.env = self.env
        self.request.jsonrequest = {"report": "supply", "flag": "1"}

    def test_success_envelope(self):
        result = controller.DefectRateOpenApiController().defect_rate_query()

        self.assertEqual(result, {"code": 200, "message": "查询成功",
                                  "data": {"total": 0, "records": []}})
        self.assertEqual(self.model.calls, [("query", "supply", {"report": "supply", "flag": "1"})])

    def test_param_error_returns_400_without_rollback(self):
        self.model.error = engine.QueryParamError("page_size 必须在 1 ~ 1000 之间")

        result = controller.DefectRateOpenApiController().defect_rate_query()

        self.assertEqual(result["code"], 400)
        self.assertEqual(result["message"], "page_size 必须在 1 ~ 1000 之间")
        self.assertEqual(self.env.cr.rollback_count, 0)

    def test_server_error_hides_detail_and_rolls_back(self):
        self.model.error = RuntimeError("password=hunter2")

        result = controller.DefectRateOpenApiController().defect_rate_query()

        self.assertEqual(result["code"], 500)
        self.assertEqual(result["message"], "查询失败，请联系管理员查看服务日志")
        self.assertNotIn("hunter2", str(result))
        self.assertEqual(self.env.cr.rollback_count, 1)

    def test_routes_require_session(self):
        for name in ("defect_rate_meta", "defect_rate_query", "defect_rate_aggregate"):
            routing = getattr(controller.DefectRateOpenApiController, name).routing
            self.assertEqual(routing["auth"], "user", name)
            self.assertEqual(routing["methods"], ["POST"], name)
            self.assertTrue(routing["routes"].startswith("/quotationApi/defect_rate/"), name)


if __name__ == "__main__":
    unittest.main()
