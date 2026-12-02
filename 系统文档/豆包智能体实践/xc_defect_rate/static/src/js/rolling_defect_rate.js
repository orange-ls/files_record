odoo.define('rolling_defect_rate', function (require) {
    "use strict";
    const ListView = require('web.ListView');
    const viewRegistry = require('web.view_registry');
    const ListController = require('web.ListController');
    const session = require('web.session');
    const framework = require("web.framework");
    const BasicModel = require('web.BasicModel');
    const ListRenderer = require('web.ListRenderer');

    // 维度模式与列头标签的映射
    const ROLLING_CATEGORY_LABELS = {
        'material': '物料号',
        'bundling': '捆绑料号',
        'big_type': '备件大类',
        'big_type_1': '备件大类Ⅰ级',
        'pro_2': '产品Ⅱ级分类',
        'pro_3': '产品Ⅲ级分类'
    };

    // 默认年份范围：前一年-当前年
    function defaultYearRange() {
        let year = new Date().getFullYear();
        return (year - 1) + '-' + year;
    }

    // 月份补零
    function pad2(num) {
        return num < 10 ? '0' + num : '' + num;
    }

    // 计算第index(1..12)个滚动窗口标签，如 '2024/01-2024/12'（与后端_get_window_labels规则一致）
    function getWindowLabel(yearRange, index) {
        let startYear = parseInt(yearRange.split('-')[0], 10);
        let endTotal = index + 11;
        let endYear = startYear, endMonth = endTotal;
        if (endTotal > 12) {
            endYear = startYear + 1;
            endMonth = endTotal - 12;
        }
        return startYear + '/' + pad2(index) + '-' + endYear + '/' + pad2(endMonth);
    }

    const RollingListController = ListController.extend({
        init: function (parent, model, renderer, params) {
            document.title = params.displayName;
            this._super.apply(this, arguments);
        },

        willStart() {
            const sup = this._super(...arguments);
            const acl = session.user_has_group('base.group_allow_export').then(() => {
                this.isExportEnable = false;
            });
            return Promise.all([sup, acl]);
        },

        renderButtons: function () {
            this._super.apply(this, arguments);
            // 年份下拉框选项随当前年动态生成：前两年-前一年、前一年-当前年（默认）
            let year = new Date().getFullYear();
            let ranges = [(year - 2) + '-' + (year - 1), (year - 1) + '-' + year];
            let $yearSelect = this.$buttons.find(".rolling_year_range_select");
            $yearSelect.empty();
            for (const range of ranges) {
                $yearSelect.append($('<option>', {value: range, text: range}));
            }
            $yearSelect.val(defaultYearRange());
            this.$buttons.find(".rolling_defect_rate_export").on('click', this.proxy('rolling_export_func'));
            this.$buttons.find(".rolling_defect_rate_refresh").on('click', this.proxy('rolling_refresh_func'));
            this.$buttons.find(".rolling_year_range_select").on('change', this.proxy('rolling_select_func'));
            this.$buttons.find(".rolling_category_mode_select").on('change', this.proxy('rolling_select_func'));
        },

        updateButtons: function () {
            this._super.apply(this, arguments);
            $('.o_list_button_add').addClass('o_hidden');
        },

        // 下拉框切换：结果已在刷新时预计算入库，切换时直接重新加载查询
        // 切换时重置分页到第一页，避免上一组合的offset超出新组合数据量导致查询结果为空
        rolling_select_func: function () {
            let self = this;
            self.reload({offset: 0});
        },

        // 刷新：更新中间表并预计算全部12种组合
        rolling_refresh_func: function () {
            let self = this;
            framework.blockUI();
            self._rpc({
                route: '/rolling_defect_rate/refresh_data',
                params: {}
            }).then(function (res) {
                framework.unblockUI();
                if (res.code == 200) {
                    self.displayNotification({
                        title: "系统提示",
                        message: res.msg,
                        type: 'success',
                        sticky: false
                    });
                    // 刷新后数据量可能变化，重置分页到第一页避免offset越界
                    self.reload({offset: 0});
                } else {
                    self.displayNotification({
                        title: "系统提示",
                        message: res.msg,
                        type: 'danger',
                        sticky: false
                    });
                }
            }).catch(function () {
                framework.unblockUI();
                self.displayNotification({
                    title: "系统提示",
                    message: '刷新失败',
                    type: 'danger',
                    sticky: false
                });
            });
        },

        // 导出
        rolling_export_func: function () {
            let self = this;
            let state = self.model.get(self.handle, {raw: true});
            let ids = self.getSelectedIds();
            if (self.isDomainSelected) {
                ids = [];
            }
            let domain = JSON.stringify(state.getDomain());
            let year_range = $('.rolling_year_range_select').val() || defaultYearRange();
            let category_mode = $('.rolling_category_mode_select').val() || 'material';
            framework.blockUI();
            session.get_file({
                url: '/rolling_defect_rate/export',
                data: {
                    domain: domain,
                    ids: ids,
                    year_range: year_range,
                    category_mode: category_mode
                },
                complete: framework.unblockUI,
                error: (error) => {
                    if (error.code === 500) {
                        self.displayNotification({
                            title: "系统提示",
                            message: error.msg,
                            type: 'danger',
                            sticky: false
                        });
                    }
                }
            });
        },
    });

    const RollingListModel = BasicModel.extend({
        _searchReadUngroupedList: function (list) {
            var self = this;
            var fieldNames = list.getFieldNames();
            if ($('.rolling_year_range_select').length > 0) {
                list.context['year_range'] = $('.rolling_year_range_select').val();
                list.context['category_mode'] = $('.rolling_category_mode_select').val();
            } else {
                list.context['year_range'] = defaultYearRange();
                list.context['category_mode'] = 'material';
            }
            var prom;
            if (list.__data) {
                prom = Promise.resolve(list.__data);
            } else {
                prom = this._rpc({
                    route: '/web/dataset/search_read',
                    model: list.model,
                    fields: fieldNames,
                    context: _.extend({}, list.getContext(), {bin_size: true}),
                    domain: list.domain || [],
                    limit: list.limit,
                    offset: list.loadMoreOffset + list.offset,
                    orderBy: list.orderedBy,
                });
            }
            return prom.then(function (result) {
                delete list.__data;
                list.count = result.length;
                var ids = _.pluck(result.records, 'id');
                var data = _.map(result.records, function (record) {
                    var dataPoint = self._makeDataPoint({
                        context: list.context,
                        data: record,
                        fields: list.fields,
                        fieldsInfo: list.fieldsInfo,
                        modelName: list.model,
                        parentID: list.id,
                        viewType: list.viewType,
                    });
                    self._parseServerValue(fieldNames, dataPoint, dataPoint.data);
                    return dataPoint.id;
                });
                if (list.loadMoreOffset) {
                    list.data = list.data.concat(data);
                    list.res_ids = list.res_ids.concat(ids);
                } else {
                    list.data = data;
                    list.res_ids = ids;
                }
                self._updateParentResIDs(list);
                return list;
            });
        },
    });

    const RollingRenderer = ListRenderer.extend({
        _renderHeader: function () {
            let tempColumns = [];
            let hiddenFields = ['year_range', 'category_mode'];
            for (const columnItem of this.arch.children) {
                if (!hiddenFields.includes(columnItem.attrs.name)) {
                    tempColumns.push(columnItem);
                }
            }
            this.columns = tempColumns;
            var $tr = $('<tr>')
                .append(_.map(this.columns, this._renderHeaderCell.bind(this)));
            if (this.hasSelectors) {
                $tr.prepend(this._renderSelector('th'));
            }
            return $('<thead>').append($tr);
        },

        _renderHeaderCell: function (node) {
            var $th = this._super.apply(this, arguments);
            var fieldName = node.attrs.name;
            // Odoo 14原生表头通过$th.text()直接设置文本（无.o_column_title子元素），故这里直接替换th文本
            if (fieldName === 'category') {
                // 动态修改"维度"列头为当前选择的维度名称
                var category_mode = this.state.context.category_mode || 'material';
                $th.text(ROLLING_CATEGORY_LABELS[category_mode] || '维度');
            } else if (/^month_\d{2}$/.test(fieldName)) {
                // 滚动窗口列头按选中的年份范围动态计算，如 '2024/01-2024/12'
                var year_range = this.state.context.year_range || defaultYearRange();
                var index = parseInt(fieldName.split('_')[1], 10);
                $th.text(getWindowLabel(year_range, index));
            }
            return $th;
        },
    });

    var RollingListView = ListView.extend({
        config: _.extend({}, ListView.prototype.config, {
            Controller: RollingListController,
            Model: RollingListModel,
            Renderer: RollingRenderer
        }),
        _extractParamsFromAction: function (action) {
            const params = this._super.apply(this, arguments);
            params.searchMenuTypes = ['filter', 'favorite'];
            params.hasActionMenus = false;
            return params;
        },
    });

    viewRegistry.add('rolling_defect_rate', RollingListView);
    return RollingListView;
});
