odoo.define('warranty_defect_rate', function (require) {
    "use strict";
    const ListView = require('web.ListView');
    const viewRegistry = require('web.view_registry');
    const ListController = require('web.ListController');
    const session = require('web.session');
    const framework = require("web.framework");
    const BasicModel = require('web.BasicModel');
    const ListRenderer = require('web.ListRenderer');

    // 维度模式与列头标签的映射
    const CATEGORY_LABELS = {
        'material': '物料号',
        'bundling': '捆绑料号',
        'big_type': '备件大类',
        'big_type_1': '备件大类Ⅰ级',
        'pro_2': '产品Ⅱ级分类',
        'pro_3': '产品Ⅲ级分类'
    };

    // 物料号维度时显示的额外字段
    const MATERIAL_EXTRA_FIELDS = ['material_desc', 'big_type', 'big_type_1', 'pro_2', 'pro_3'];

    const WarrantyListController = ListController.extend({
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
            this.$buttons.find(".warranty_defect_rate_export").on('click', this.proxy('warranty_export_func'));
            this.$buttons.find(".warranty_defect_rate_refresh").on('click', this.proxy('warranty_refresh_func'));
            this.$buttons.find(".warranty_year_mode_select").on('change', this.proxy('warranty_select_func'));
            this.$buttons.find(".warranty_category_mode_select").on('change', this.proxy('warranty_select_func'));
        },

        updateButtons: function () {
            this._super.apply(this, arguments);
            $('.o_list_button_add').addClass('o_hidden');
        },

        // 下拉框切换：结果已在刷新时预计算入库，切换时直接重新加载查询
        // 切换年份模式/类别模式时重置分页到第一页，避免上一维度的offset超出新维度数据量导致查询结果为空
        warranty_select_func: function () {
            let self = this;
            self.reload({offset: 0});
        },

        // 刷新：更新两个中间表，然后重新计算当前选择的数据
        warranty_refresh_func: function () {
            let self = this;
            let year_mode = $('.warranty_year_mode_select').val() || 'natural';
            let category_mode = $('.warranty_category_mode_select').val() || 'material';
            framework.blockUI();
            self._rpc({
                route: '/warranty_defect_rate/refresh_data',
                params: {
                    year_mode: year_mode,
                    category_mode: category_mode
                }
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
        warranty_export_func: function () {
            let self = this;
            let state = self.model.get(self.handle, {raw: true});
            let ids = self.getSelectedIds();
            if (self.isDomainSelected) {
                ids = [];
            }
            let domain = JSON.stringify(state.getDomain());
            let year_mode = $('.warranty_year_mode_select').val() || 'natural';
            let category_mode = $('.warranty_category_mode_select').val() || 'material';
            framework.blockUI();
            session.get_file({
                url: '/warranty_defect_rate/export',
                data: {
                    domain: domain,
                    ids: ids,
                    year_mode: year_mode,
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

    const WarrantyListModel = BasicModel.extend({
        _searchReadUngroupedList: function (list) {
            var self = this;
            var fieldNames = list.getFieldNames();
            if ($('.warranty_year_mode_select').length > 0) {
                list.context['year_mode'] = $('.warranty_year_mode_select').val();
                list.context['category_mode'] = $('.warranty_category_mode_select').val();
            } else {
                list.context['year_mode'] = 'natural';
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

    const WarrantyRenderer = ListRenderer.extend({
        _renderHeader: function () {
            let year_mode = this.state.context.year_mode || 'natural';
            let category_mode = this.state.context.category_mode || 'material';
            let tempColumns = [];
            let hiddenFields = ['year_mode', 'category_mode'];
            if (year_mode === 'natural') {
                // 自然年模式：隐藏"汇总第几年"列
                hiddenFields.push('years');
            } else {
                // 汇总第几年模式：隐藏"销售年份"、"自然年份"、"销量"列
                hiddenFields.push('sales_year', 'natural_year', 'sales_num');
            }
            // 非物料号维度时隐藏额外字段
            if (category_mode !== 'material') {
                hiddenFields = hiddenFields.concat(MATERIAL_EXTRA_FIELDS);
            }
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
            // 动态修改"维度"列头为当前选择的维度名称
            if (node.attrs.name === 'category') {
                var category_mode = this.state.context.category_mode || 'material';
                var label = CATEGORY_LABELS[category_mode] || '维度';
                // Odoo 14原生表头通过$th.text()直接设置文本（无.o_column_title子元素），故这里直接替换th文本
                $th.text(label);
            }
            return $th;
        },
    });

    var WarrantyListView = ListView.extend({
        config: _.extend({}, ListView.prototype.config, {
            Controller: WarrantyListController,
            Model: WarrantyListModel,
            Renderer: WarrantyRenderer
        }),
        _extractParamsFromAction: function (action) {
            const params = this._super.apply(this, arguments);
            params.searchMenuTypes = ['filter', 'favorite'];
            params.hasActionMenus = false;
            return params;
        },
    });

    viewRegistry.add('warranty_defect_rate', WarrantyListView);

    // ==================== 今年内存不良率 ====================

    // 维度模式与列头标签的映射（内存不良率）
    const MEMORY_CATEGORY_LABELS = {
        'material': '物料号',
        'bundling': '捆绑料号'
    };

    // 搜索栏中category字段可能出现的原始/历史标签（含XML中固定的"维度"）
    const MEMORY_SEARCH_CATEGORY_OLD_LABELS = ['维度', '物料号', '捆绑料号'];

    // 年份下拉框：从2026（含）枚举至当前系统年份（含），默认选中当前年
    // 与后端 MEMORY_YEAR_START 常量保持一致
    function fillMemoryYearOptions($select) {
        let currentYear = new Date().getFullYear();
        $select.empty();
        for (let y = 2026; y <= currentYear; y++) {
            $select.append($('<option>', {value: String(y), text: String(y)}));
        }
        $select.val(String(currentYear));
    }

    /**
     * 同步指定范围内category字段的中文标签为当前维度名称
     * 覆盖搜索栏自动补全建议/facet、筛选与分组菜单（含自定义筛选的字段列表）等位置，
     * 仅替换显示文本，不影响搜索/筛选domain逻辑
     * @param {jQuery} $scope 范围容器（搜索栏.o_searchview与筛选选项区.o_search_options）
     * @param {string} label 目标标签（如 物料号/捆绑料号）
     */
    function syncMemorySearchCategoryLabel($scope, label) {
        $scope.each(function () {
            var walker = document.createTreeWalker(this, NodeFilter.SHOW_TEXT, null, false);
            var node;
            while ((node = walker.nextNode())) {
                var text = node.nodeValue;
                if (!text) {
                    continue;
                }
                var newText = text;
                _.each(MEMORY_SEARCH_CATEGORY_OLD_LABELS, function (oldLabel) {
                    if (oldLabel !== label && newText.indexOf(oldLabel) >= 0) {
                        newText = newText.split(oldLabel).join(label);
                    }
                });
                if (newText !== text) {
                    node.nodeValue = newText;
                }
            }
        });
    }

    const MemoryListController = ListController.extend({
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
            fillMemoryYearOptions(this.$buttons.find(".memory_year_select"));
            this.$buttons.find(".memory_defect_rate_export").on('click', this.proxy('memory_export_func'));
            this.$buttons.find(".memory_defect_rate_refresh").on('click', this.proxy('memory_refresh_func'));
            this.$buttons.find(".memory_type_select").on('change', this.proxy('memory_select_func'));
            this.$buttons.find(".memory_category_mode_select").on('change', this.proxy('memory_select_func'));
            this.$buttons.find(".memory_year_select").on('change', this.proxy('memory_select_func'));
        },

        updateButtons: function () {
            this._super.apply(this, arguments);
            $('.o_list_button_add').addClass('o_hidden');
        },

        start: function () {
            var self = this;
            return this._super.apply(this, arguments).then(function () {
                self._setupSearchLabelSync();
            });
        },

        destroy: function () {
            // 断开搜索栏标签同步的MutationObserver并停止重试，避免页面销毁后泄漏
            this.__searchLabelSyncDestroyed = true;
            if (this._searchLabelObserver) {
                this._searchLabelObserver.disconnect();
                this._searchLabelObserver = null;
            }
            this._super.apply(this, arguments);
        },

        // 定位当前列表所属的动作根节点（控制面板的搜索栏与筛选区域均在同一.o_action内，
        // 以此限定作用域，避免误改ActionManager缓存的其他页面）
        _getSearchLabelScope: function () {
            return this.$el.closest('.o_action').find('.o_searchview, .o_search_options');
        },

        // 初始化搜索栏/筛选区category标签同步：首次替换+监听新增节点
        // （自动补全菜单、筛选/分组菜单的下拉内容均为懒渲染，每次打开都会重新生成DOM）
        _setupSearchLabelSync: function () {
            var self = this;
            this._syncSearchCategoryLabel();
            var attempts = 0;
            var tryObserve = function () {
                if (self._searchLabelObserver || self.__searchLabelSyncDestroyed) {
                    return;
                }
                var $scope = self._getSearchLabelScope();
                if ($scope.length) {
                    self._searchLabelObserver = new MutationObserver(function () {
                        self._syncSearchCategoryLabel();
                    });
                    $scope.each(function () {
                        // 仅监听childList：本方法只修改文本节点内容（characterData），不会触发自身回调
                        self._searchLabelObserver.observe(this, {childList: true, subtree: true});
                    });
                    // 容器挂载后补一次替换，覆盖首次同步时DOM尚未就绪的情况
                    self._syncSearchCategoryLabel();
                } else if (attempts++ < 30) {
                    // 控制面板可能晚于列表控制器挂载，最多重试3秒
                    setTimeout(tryObserve, 100);
                }
            };
            tryObserve();
        },

        // 根据维度下拉框当前值同步搜索栏/筛选区category标签
        _syncSearchCategoryLabel: function () {
            var category_mode = $('.memory_category_mode_select').val() || 'material';
            var label = MEMORY_CATEGORY_LABELS[category_mode] || '维度';
            syncMemorySearchCategoryLabel(this._getSearchLabelScope(), label);
        },

        // 下拉框切换：结果已在刷新时预计算入库，切换时直接重新加载查询
        memory_select_func: function () {
            let self = this;
            // 切换维度后立即同步搜索栏与筛选区的category标签
            self._syncSearchCategoryLabel();
            self.reload({offset: 0});
        },

        // 刷新：更新中间表，然后重新计算当前选择的数据
        memory_refresh_func: function () {
            let self = this;
            let memory_type = $('.memory_type_select').val() || 'DDR4内存';
            let category_mode = $('.memory_category_mode_select').val() || 'material';
            framework.blockUI();
            self._rpc({
                route: '/memory_defect_rate/refresh_data',
                params: {
                    memory_type: memory_type,
                    category_mode: category_mode
                }
            }).then(function (res) {
                framework.unblockUI();
                if (res.code == 200) {
                    self.displayNotification({
                        title: "系统提示",
                        message: res.msg,
                        type: 'success',
                        sticky: false
                    });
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
        memory_export_func: function () {
            let self = this;
            let state = self.model.get(self.handle, {raw: true});
            let ids = self.getSelectedIds();
            if (self.isDomainSelected) {
                ids = [];
            }
            let domain = JSON.stringify(state.getDomain());
            let memory_type = $('.memory_type_select').val() || 'DDR4内存';
            let category_mode = $('.memory_category_mode_select').val() || 'material';
            let memory_year = $('.memory_year_select').val() || String(new Date().getFullYear());
            framework.blockUI();
            session.get_file({
                url: '/memory_defect_rate/export',
                data: {
                    domain: domain,
                    ids: ids,
                    memory_type: memory_type,
                    category_mode: category_mode,
                    memory_year: memory_year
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

    const MemoryListModel = BasicModel.extend({
        _searchReadUngroupedList: function (list) {
            var self = this;
            var fieldNames = list.getFieldNames();
            if ($('.memory_type_select').length > 0) {
                list.context['memory_type'] = $('.memory_type_select').val();
                list.context['category_mode'] = $('.memory_category_mode_select').val();
                list.context['memory_year'] = $('.memory_year_select').val();
            } else {
                list.context['memory_type'] = 'DDR4内存';
                list.context['category_mode'] = 'material';
                list.context['memory_year'] = String(new Date().getFullYear());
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

    const MemoryRenderer = ListRenderer.extend({
        _renderHeader: function () {
            let tempColumns = [];
            let hiddenFields = ['memory_type', 'category_mode'];
            // 销售月份维度：隐藏维度列（物料号/捆绑料号），切回其他维度时按arch重建表头即恢复
            if ((this.state.context.category_mode || 'material') === 'sales_month') {
                hiddenFields.push('category');
            }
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
            // 动态修改"维度"列头为当前选择的维度名称
            if (node.attrs.name === 'category') {
                var category_mode = this.state.context.category_mode || 'material';
                var label = MEMORY_CATEGORY_LABELS[category_mode] || '维度';
                // Odoo 14原生表头通过$th.text()直接设置文本（无.o_column_title子元素），故这里直接替换th文本
                $th.text(label);
            }
            return $th;
        },
    });

    var MemoryListView = ListView.extend({
        config: _.extend({}, ListView.prototype.config, {
            Controller: MemoryListController,
            Model: MemoryListModel,
            Renderer: MemoryRenderer
        }),
        _extractParamsFromAction: function (action) {
            const params = this._super.apply(this, arguments);
            params.searchMenuTypes = ['filter', 'favorite'];
            params.hasActionMenus = false;
            return params;
        },
    });

    viewRegistry.add('memory_defect_rate', MemoryListView);

    return WarrantyListView;
});
