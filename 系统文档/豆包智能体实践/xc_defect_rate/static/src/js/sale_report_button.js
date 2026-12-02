odoo.define('sale_report_button', function (require) {
    "use strict";
    //这些是调⽤需要的模块
    const ListView = require('web.ListView');
    const viewRegistry = require('web.view_registry');
    const ListController = require('web.ListController');
    const session = require('web.session')
    const framework = require("web.framework");
    const BasicModel = require('web.BasicModel');
    const data_manager = require('web.data_manager');
    const ListRenderer = require('web.ListRenderer');
    var _that

    //这块代码是继承ListController在原来的基础上进⾏扩展
    const BiConListController = ListController.extend({
        //隐藏actonMenu的导出选项
        init: function (parent, model, renderer, params) {
            document.title = params.displayName
            this._super.apply(this, arguments);
        },

        renderButtons: function () {
            this._super.apply(this, arguments);
            _that = this
            this.$buttons.find('.base_defect_rate_import_select').on('change', this.proxy('base_defect_rate_import_change_func'));
            this.$buttons.find("#base_defect_rate_upload_file").on('change', this.proxy('base_defect_rate_upload_file_func'));
            this.$buttons.find(".material_sales_btn").on('click', this.proxy('material_sales_export'));
            this.$buttons.find(".material_sales_volume_select").on('change', this.proxy('material_sales_volume_select_func'));
            this.get_sum_count()
        },

        get_sum_count: function () {
            let state = this.model.get(this.handle, {raw: true});
            this._rpc({
                route: '/material_sales_volume/get_sum_count',
                params: {
                    domain: state.getDomain(),
                    flag: $('.material_sales_volume_select').val() || '1'
                }
            }).then(res => {
                $('.sales_total_num').html(res)
            })
        },

        base_defect_rate_import_change_func: function () {
            if ($('.base_defect_rate_import_select').val() != '0') {
                $("#base_defect_rate_upload_file").val('')
                $("#base_defect_rate_upload_file").click()
            }
        },

        base_defect_rate_upload_file_func() {
            let self = this;
            let form_data = $('#base_defect_rate_upload_file')[0].files[0];
            let type = $('.base_defect_rate_import_select').val()
            framework.blockUI()
            session.get_file({
                // 路由地址
                url: '/base_defect_rate/material_sales_volume/import',
                data: {
                    file: form_data,
                    flag: type,
                },
                complete: framework.unblockUI,
                error: (error) => {
                    let res = error
                    $('.base_defect_rate_import_select').val('0')
                    if (res.code === 200) {
                        self.displayNotification({
                            title: "系统提示",
                            message: res['msg'],
                            type: 'success',
                            sticky: false
                        });
                        self.trigger_up('reload')
                    } else {
                        self.displayNotification({
                            title: "系统提示",
                            message: res['msg'],
                            type: 'danger',
                            sticky: false
                        });
                        return
                    }
                }
            })
        },

        // 计算产品存量导出
        material_sales_export: function () {
            let self = this;
            let state = self.model.get(self.handle, {raw: true});
            let domain = JSON.stringify(state.getDomain())
            framework.blockUI();
            session.get_file({
                // 路由地址
                url: '/base_defect_rate/material_sales_volume/export',
                data: {
                    domain,
                    flag: $('.material_sales_volume_select').val()
                },
                complete: framework.unblockUI,
                error: (error) => {
                    if (error.code == 500) {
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

        // 项目维度 || 物料维度切换
        material_sales_volume_select_func: async function (ev) {
            let self = this
            self.trigger_up('load_views', {
                modelName: 'material.sales.volume',
                context: {
                    flag: $('.material_sales_volume_select').val()
                },
                views: [[false, "form"]],
                options: {toolbar: false, load_filters: false},
                on_success: resolve => {
                    data_manager.invalidate('actions')
                    self.trigger_up('reload', {
                        context: {
                            flag: $('.material_sales_volume_select').val()
                        }
                    })
                },
            });
        }
    });

    const BiConListModel = BasicModel.extend({
        _searchReadUngroupedList: function (list) {
            var self = this;
            var fieldNames = list.getFieldNames();
            if ($('.material_sales_volume_select').length > 0) {
                list.context['flag'] = $('.material_sales_volume_select').val()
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
                if ($('.sales_total_num').length > 0) {
                    _that.get_sum_count()
                }
                return list;
            });
        },
    });

    const BiConListModelRenderer = ListRenderer.extend({
        _renderHeader: function () {
            let tempColumns = []
            for (const columnItem of this.arch.children) {
                if (this.state.context.flag == '1') {
//                    if (columnItem.attrs.name != "type" && columnItem.attrs.name != "material_name") {
                        tempColumns.push(columnItem)
//                    }
                } else {
//                    if (columnItem.attrs.name != "proj_name" && columnItem.attrs.name != "product_type") {
                    if (columnItem.attrs.name != "proj_name") {
                        tempColumns.push(columnItem)
                    }
                }
            }
            this.columns = tempColumns
            console.log(this.columns)
            var $tr = $('<tr>')
                .append(_.map(this.columns, this._renderHeaderCell.bind(this)));
            if (this.hasSelectors) {
                $tr.prepend(this._renderSelector('th'));
            }
            return $('<thead>').append($tr);
        },
    })

    //这块代码是继承ListView在原来的基础上进⾏扩展
    //这块⼀般只需要在config中添加上⾃⼰的Model,Renderer,Controller
    //这⾥我就对原来的Controller进⾏了扩展编写，所以就配置了⼀下BiConListController
    var BiConListView = ListView.extend({
        config: _.extend({}, ListView.prototype.config, {
            Controller: BiConListController,
            Model: BiConListModel,
            Renderer: BiConListModelRenderer
        }),
    });
    //这⾥⽤来注册编写的视图BiConListView，第⼀个字符串是注册名到时候需要根据注册名调⽤视图
    viewRegistry.add('sale_report_button_list_view', BiConListView);
    return BiConListView;
});
