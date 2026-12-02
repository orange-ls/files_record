odoo.define('network_product_detail_list', function (require) {
    "use strict";
    //这些是调⽤需要的模块
    var ListView = require('web.ListView');;
    var viewRegistry = require('web.view_registry');
    var ListController = require('web.ListController');
    var session = require('web.session');
    var framework = require("web.framework");
    var Dialog = require('web.Dialog');

    var BiConListController = ListController.extend({
        //template: 'import_data_button',
        init: function (parent, model, renderer, params) {
            document.title = params.displayName
            this._super.apply(this, arguments);
        },
        renderButtons: function () {
            this._super.apply(this, arguments);
            this.$buttons.find('.o_list_export_xlsx').addClass('o_hidden');
            this.$buttons.find('.repair_detail_delete').on('click', this.proxy('repair_detail_delete'));
            this.$buttons.find('.import_excel_data').on('click', this.proxy('excel_data_import'));
            this.$buttons.find("#upload_excel_data").on('change', this.proxy('excel_data_upload'));
            this.$buttons.find(".export_excel_data").on('click', this.proxy('excel_data_export'));
            this.getButtonAuth()
        },
        getButtonAuth() {
            let self = this
            self._rpc({
                route: '/network_product_repair_details/edit_auth'
            }).then((res) => {
                if (!res) {
                    // $('.o_list_buttons').addClass('o_hidden')
                    $('.o_list_button_add').addClass('o_hidden')
                    $('.repair_detail_delete').addClass('o_hidden')
                    $('.import_excel_data').addClass('o_hidden')
                } else {
                    // $('.o_list_buttons').removeClass('o_hidden')
                    $('.o_list_button_add').removeClass('o_hidden')
                    $('.repair_detail_delete').removeClass('o_hidden')
                    $('.import_excel_data').removeClass('o_hidden')
                }
            })
        },
        repair_detail_delete: async function () {
            let ids = this.getSelectedIds()
            if (ids.length === 0) {
                this.displayNotification({
                    title: "系统提示",
                    message: '至少需要选中一行！',
                    type: 'danger',
                    sticky: false
                });
                return;
            }
            var domain = this.model.get(this.handle, {raw: true}).getDomain()
            if (this.isDomainSelected) {
                ids = await this.getSelectedAllIds(domain)
            }
            this.unlink(ids)
        },
        excel_data_import: function () {
            $("#upload_excel_data").val('')
            $("#upload_excel_data").click()
        },
        excel_data_upload: function () {
            let self = this;
            let form_data = $('#upload_excel_data')[0].files[0];
            framework.blockUI()
            session.get_file({
                // 路由地址
                url: '/spare_parts/excel/import',
                data: {
                    upload_file: form_data,
                    model: self.actionViews[0].fieldsView.model,
                },
                complete: framework.unblockUI,
                error: (error) => {
                    let res = error
                    if (res.code === 500) {
                        self.displayNotification({
                            title: "系统提示",
                            message: res['msg'],
                            type: 'danger',
                            sticky: false
                        });
                        return
                    }
                    if (res.code === 200) {
                        self.displayNotification({
                            title: "系统提示",
                            message: res['msg'],
                            type: 'success',
                            sticky: false
                        });
                        self.trigger_up('reload')
                    }
                }
            })
        },
        excel_data_export: function () {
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
            framework.blockUI();
            session.get_file({
                // 路由地址
                url: '/spare_parts/excel/export',
                data: {
                    domain, context, order, fields, offset, limit, ids,
                    model: self.actionViews[0].fieldsView.model,
                },
                complete: framework.unblockUI,
                error: (error) => {
                    if (error.data.length === 0) {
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
        getSelectedAllIds: function (domain) {
            return this._rpc({
                model: 'network.product.repair.details',
                method: "search",
                args: [domain],
            })
        },
        unlink: function (res_id) {
            let self = this
            Dialog.confirm(this, '请确认是否删除', {
                $content: $('<main/>', {
                    role: 'alert',
                    html: '请确认是否删除',
                }),
                title: '提示',
                buttons: [
                    {
                        text: "确定",
                        classes: 'btn-danger',
                        close: true,
                        click: () => {
                            self._rpc({
                                model: 'network.product.repair.details',
                                method: "unlink",
                                args: [res_id],

                            }).then((res) => {
                                self.displayNotification({
                                    title: "系统提示",
                                    message: '删除成功',
                                    type: 'success',
                                    sticky: false
                                });
                                self.trigger_up('reload')
                            })
                        }
                    },
                    {
                        text: "取消",
                        close: true
                    }
                ]
            });

        },
    });
    // 这块代码是继承ListView在原来的基础上进⾏扩展
    // 这块⼀般只需要在config中添加上⾃⼰的Model,Renderer,Controller
    // 这⾥我就对原来的Controller进⾏了扩展编写，所以就配置了⼀下BiConListController
    var BiConListView = ListView.extend({
        config: _.extend({}, ListView.prototype.config, {
            Controller: BiConListController,
        }),
        _extractParamsFromAction: function (action) {
            var params = this._super.apply(this, arguments);
            params.hasActionMenus = false;
            params.searchMenuTypes = ['filter', 'favorite'];
            return params;
        },
    });
    //这⾥⽤来注册编写的视图BiConListView，第⼀个字符串是注册名到时候需要根据注册名调⽤视图
    viewRegistry.add('network_product_detail_list', BiConListView);
    return BiConListView;
});
