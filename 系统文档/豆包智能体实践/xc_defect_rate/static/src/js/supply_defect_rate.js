odoo.define('supply_defect_rate', function (require) {
    "use strict";
    //这些是调⽤需要的模块
    const ListView = require('web.ListView');
    const viewRegistry = require('web.view_registry');
    const ListController = require('web.ListController');
    const session = require('web.session')
    const framework = require("web.framework");
    const BasicModel = require('web.BasicModel');
    const ListRenderer = require('web.ListRenderer');

    //这块代码是继承ListController在原来的基础上进⾏扩展
    const BiConListController = ListController.extend({
        //隐藏actonMenu的导出选项
        init: function (parent, model, renderer, params) {
            document.title = params.displayName
            this._super.apply(this, arguments);
        },

        willStart() {
            const sup = this._super(...arguments);
            const acl = session.user_has_group('base.group_allow_export').then(hasGroup => {
                this.isExportEnable = false;
            });
            return Promise.all([sup, acl]);
        },

        renderButtons: function () {
            this._super.apply(this, arguments);
            this.$buttons.find(".supply_defect_rate_export").on('click', this.proxy('supply_defect_rate_export'));
            this.$buttons.find(".supply_defect_rate_export_report").on('click', this.proxy('supply_defect_rate_export_report'));
            this.$buttons.find(".supply_defect_select").on('change', this.proxy('supply_defect_select_func'));
            this.$buttons.find(".supply_defect_rate_refresh").on('click', this.proxy('supply_defect_rate_refresh_func'));
        },

        supply_defect_rate_export() {
            let self = this;
            let state = self.model.get(self.handle, {raw: true});
            let ids = self.getSelectedIds()
            if (self.isDomainSelected) {
                ids = []
            }
            let domain = JSON.stringify(state.getDomain())
            let order = JSON.stringify(state.orderedBy)
            let context = JSON.stringify(state.context)
            let {fields, offset, limit} = state
            let flag = $('.supply_defect_select').val()
            framework.blockUI();
            session.get_file({
                // 路由地址
                url: '/spare_parts/supply_defect_rate_export',
                data: {
                    domain, context, order, fields, offset, limit, ids,
                    flag:flag
                },
                complete: framework.unblockUI,
                error: (error) => {
                    if (error.code === 500) {
                        this.displayNotification({
                            title: "系统提示",
                            message: error.msg,
                            type: 'danger',
                            sticky: false
                        })
                    }
                }
            });
        },

        supply_defect_rate_export_report() {
            let self = this;
            let state = self.model.get(self.handle, {raw: true});
            let ids = self.getSelectedIds()
            if (self.isDomainSelected) {
                ids = []
            }
            let domain = JSON.stringify(state.getDomain())
            let order = JSON.stringify(state.orderedBy)
            let context = JSON.stringify(state.context)
            let {fields, offset, limit} = state
            let flag = $('.supply_defect_select').val()
            framework.blockUI();
            session.get_file({
                // 路由地址
                url: '/spare_parts/supply_defect_rate_export_report',
                data: {
                    domain, context, order, fields, offset, limit, ids,
                    flag:flag
                },
                complete: framework.unblockUI,
                error: (error) => {
                    if (error.code === 500) {
                        this.displayNotification({
                            title: "系统提示",
                            message: error.msg,
                            type: 'danger',
                            sticky: false
                        })
                    }
                }
            });
        },

        supply_defect_select_func: function () {
            this.trigger_up('reload')
        },

        supply_defect_rate_refresh_func: function () {
            let self = this;
            let flag = $('.supply_defect_select').val() || '1';
            framework.blockUI();
            self._rpc({
                route: '/supply_defect_rate/refresh_data',
                params: {
                    flag: flag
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
                    self.trigger_up('reload');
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
    });

    const BiConListModel = BasicModel.extend({
        _searchReadUngroupedList: function (list) {
            var self = this;
            var fieldNames = list.getFieldNames();
            if ($('.supply_defect_select').length > 0) {
                list.context['flag'] = $('.supply_defect_select').val()
            } else {
                list.context['flag'] = '1'
            }
            var prom;
            if (list.__data) {
                // the data have already been fetched (alonside the groups by the
                // call to 'web_read_group'), so we can bypass the search_read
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

                    // add many2one records
                    self._parseServerData(fieldNames, dataPoint, dataPoint.data);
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

    var supplyRateRenderer = ListRenderer.extend({
        _renderHeader: function () {
            if (this.state.context.flag == '0') {
                let tempColumns = []
                for (const columnItem of this.arch.children) {
                    if (columnItem.attrs.name != "flag" && columnItem.attrs.name != "proj_name_sn"  && columnItem.attrs.name != "crm_no_sn") {
                        tempColumns.push(columnItem)
                    }
                }
                this.columns = tempColumns
            }
            var $tr = $('<tr>')
                .append(_.map(this.columns, this._renderHeaderCell.bind(this)));
            if (this.hasSelectors) {
                $tr.prepend(this._renderSelector('th'));
            }
            return $('<thead>').append($tr);
        },
        _renderRow: function (record) {
            var self = this;
            var $cells = this.columns.map(function (node, index) {
                return self._renderBodyCell(record, node, index, {mode: 'readonly'});
            });
            var $tr = $('<tr/>', {class: 'o_data_row'})
                .attr('data-id', record.id)
                .append($cells);
            if (this.hasSelectors) {
                $tr.prepend(this._renderSelector('td', !record.res_id));
            }
            this._setDecorationClasses($tr, this.rowDecorations, record);
            if (record.data.blbd == "高") {
                $tr.css({
                    'color': 'red',
                })
            }
            return $tr;
        },
    })

    //这块代码是继承ListView在原来的基础上进⾏扩展
    //这块⼀般只需要在config中添加上⾃⼰的Model,Renderer,Controller
    //这⾥我就对原来的Controller进⾏了扩展编写，所以就配置了⼀下BiConListController
    var BiConListView = ListView.extend({
        config: _.extend({}, ListView.prototype.config, {
            Controller: BiConListController,
            Model: BiConListModel,
            Renderer: supplyRateRenderer
        }),
        _extractParamsFromAction: function (action) {
            const params = this._super.apply(this, arguments);
            params.searchMenuTypes = ['filter', 'favorite'];
            params.hasActionMenus = false
            return params;
        },
    });
    //这⾥⽤来注册编写的视图BiConListView，第⼀个字符串是注册名到时候需要根据注册名调⽤视图
    viewRegistry.add('supply_defect_rate', BiConListView);
    return BiConListView;
});
