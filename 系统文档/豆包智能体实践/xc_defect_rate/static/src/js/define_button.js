odoo.define('base_defect_rate', function (require) {
    "use strict";
    //这些是调⽤需要的模块
    const ListView = require('web.ListView');
    const viewRegistry = require('web.view_registry');
    const ListController = require('web.ListController');
    const session = require('web.session')
    const framework = require("web.framework");
    const Dialog = require('web.Dialog');
    let _this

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
            _this = this
            this.$buttons.find('.repair_details_import').on('click', this.proxy('repair_details_import'));
            this.$buttons.find('.repair_details_delete').on('click', this.proxy('delete'));
            this.$buttons.find("#repair_details_upload").on('change', this.proxy('repair_details_upload'));
            this.$buttons.find(".repair_details_export").on('click', this.proxy('repair_details_export'));
            this.$buttons.find('.supplier_defect_rate_delete').on('click', this.proxy('delete'));
            this.$buttons.find(".supplier_defect_rate_export").on('click', this.proxy('supplier_defect_rate_export'));
            this.$buttons.find(".supplier_defect_rate_import").on('click', this.proxy('supplier_defect_rate_import'));
            this.$buttons.find("#supplier_defect_rate_upload").on('change', this.proxy('supplier_defect_rate_upload'));
        },

        updateButtons: function () {
            $('.o_list_button_add').addClass('o_hidden')
            this._super.apply(this, arguments);
//            this.getButtonAuth()
        },

        getButtonAuth() {
            let self = this
            let flag = self.get_type()
            let modelName = self.model.loadParams.modelName.replace(/\./g, "_")
            self._rpc(
                {route: 'get_button_auth',
                params: {'flag': flag}}
            ).then(res => {
                if (res[modelName]) {
                    $('.o_list_button_add').removeClass('o_hidden')
                    $('.' + modelName).removeClass('o_hidden')
                }else {
                    $('.o_list_button_add').addClass('o_hidden')
                    $('.' + modelName).addClass('o_hidden')
                }
            })
        },

        get_type() {
            return this.model.get(this.handle, {raw: true}).getDomain().filter(condition => condition[0] === 'type')[0][2]
        },

        export(url) {
            let self = this;
            let type = self.get_type()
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
                url: url,
                data: {
                    domain, context, order, fields, offset, limit, ids,
                    flag: type,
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

        upload(url, id) {
            let self = this;
            let type = self.get_type()
            let form_data = $(id)[0].files[0];
            framework.blockUI()
            session.get_file({
                // 路由地址
                url: url,
                data: {
                    file: form_data,
                    flag: type,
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

        repair_details_import() {
            $("#repair_details_upload").val('')
            $("#repair_details_upload").click()
        },

        supplier_defect_rate_import(e) {
            $("#supplier_defect_rate_upload").val('')
            $("#supplier_defect_rate_upload").click()
        },

        repair_details_upload() {
            this.upload('/base_repair_details/import', '#repair_details_upload')
        },

        supplier_defect_rate_upload() {
            this.upload('/supplier_defect_rate/import', '#supplier_defect_rate_upload')
        },

        repair_details_export() {
            this.export('/base_repair_details/export')
        },

        supplier_defect_rate_export() {
            this.export('/supplier_defect_rate/export')
        },

        async delete() {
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
            this.open_delete_dialog(ids)
        },

        getSelectedAllIds: function (domain) {
            let modelName = this.model.loadParams.modelName
            return this._rpc({
                model: modelName,
                method: "search",
                args: [domain],
            })
        },

        open_delete_dialog: function (res_id) {
            let self = this
            let modelName = self.model.loadParams.modelName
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
                                model: modelName,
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

    //这块代码是继承ListView在原来的基础上进⾏扩展
    //这块⼀般只需要在config中添加上⾃⼰的Model,Renderer,Controller
    //这⾥我就对原来的Controller进⾏了扩展编写，所以就配置了⼀下BiConListController
    var BiConListView = ListView.extend({
        config: _.extend({}, ListView.prototype.config, {
            Controller: BiConListController,
        }),
        _extractParamsFromAction: function (action) {
            const params = this._super.apply(this, arguments);
            params.searchMenuTypes = ['filter', 'favorite'];
            params.hasActionMenus = false
            return params;
        },
    });
    //这⾥⽤来注册编写的视图BiConListView，第⼀个字符串是注册名到时候需要根据注册名调⽤视图
    viewRegistry.add('base_defect_rate', BiConListView);
    return BiConListView;
});
