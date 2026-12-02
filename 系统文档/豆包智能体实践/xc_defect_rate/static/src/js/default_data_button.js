odoo.define('default_data_button', function (require) {
    "use strict";
    //这些是调⽤需要的模块
    const ListView = require('web.ListView');
    const viewRegistry = require('web.view_registry');
    const ListController = require('web.ListController');
    const session = require('web.session')
    const framework = require("web.framework");
    const BasicModel = require('web.BasicModel');

    //这块代码是继承ListController在原来的基础上进⾏扩展
    const BiConListController = ListController.extend({
        //隐藏actonMenu的导出选项
        init: function (parent, model, renderer, params) {
            document.title = params.displayName
            this._super.apply(this, arguments);
        },

        renderButtons: function () {
            this._super.apply(this, arguments);
            let self = this
            this.$buttons.find(".default_data_btn").on('click', this.proxy('default_data_click_func'));
            this.$buttons.find("#default_data_import").on('change', this.proxy('default_data_import_func'));
            this.$buttons.find(".import_default_rate_data").on('click', this.proxy('import_default_rate_data_func'));
            this.$buttons.find("#upload_default_rate_data").on('change', this.proxy('upload_default_rate_data_func'));
            // 城市售后页面导入
            this.$buttons.find(".city_sales_import").on('click', this.proxy('city_sales_import_func'));
            this.$buttons.find("#upload_city_sales").on('change', this.proxy('upload_city_sales_func'));

            this.$buttons.find(".material_find_manage_import").on('click', this.proxy('material_find_manage_import_func'));
            this.$buttons.find("#upload_material_find_manage").on('change', this.proxy('upload_material_find_manage_func'));
            this.$buttons.find(".material_find_manage_export").on('click', this.proxy('material_find_manage_export_func'));

            //BOM组件部件名称与供应商名录页面导出
            this.$buttons.find(".default_type_data_export").on('click', this.proxy('default_type_data_export_func'));

            // 服务器备件服务导出
            this.$buttons.find(".service_cost_export_btn").on('click', this.proxy('service_cost_export_func'));
            this.$buttons.find(".service_cost_type_flag_select").on('change', this.proxy('service_cost_type_flag_select_func'));
            this.$buttons.find(".service_cost_refresh_btn").on('click', this.proxy('service_cost_refresh_func'));

            // 移交价清单导入
            this.$buttons.find(".import_average_transfer_price_btn").on('click', this.proxy('import_average_transfer_price_func'));
            this.$buttons.find("#upload_average_transfer_price_data").on('change', this.proxy('upload_average_transfer_price_data_func'));

            // 69对应302物料管理导入
            this.$buttons.find(".import_material_manage_btn").on('click', this.proxy('import_material_manage_func'));
            this.$buttons.find("#upload_import_material_manage_data").on('change', this.proxy('upload_import_material_manage_data_func'));

            this.$buttons.find("input[type=date]").on('change', this.proxy('change_kuntai_time_func'));
            $(document).ready(function () {
                $('.o_cp_bottom_left').css({"position": "relative"});
                let type_flag = localStorage.getItem('service_cost_type_flag')
                if (self.modelName == 'service.cost' && type_flag) {
                    $('.service_cost_type_flag_select').val(type_flag)
                }
                let kuntai_time = JSON.parse(localStorage.getItem('service_cost_kuntai_time'))
                if(kuntai_time){
                    $('.kuntai_start_time').val(kuntai_time.kuntai_start_time)
                    $('.kuntai_end_time').val(kuntai_time.kuntai_end_time)
                }else{
                    $('.kuntai_start_time').val('')
                    $('.kuntai_end_time').val('')
                }
            })
        },

        default_data_click_func(e) {
            $("#default_data_import").val('')
            $("#default_data_import").click()
        },

        default_data_import_func() {
            let self = this;
            let form_data = $('#default_data_import')[0].files[0];
            let url = 'default_data/import'
            if (self.modelName == 'default.type.data') {
                url = '/default_type_data/import'
            }
            framework.blockUI()
            session.get_file({
                // 路由地址
                url: url,
                data: {
                    file: form_data,
                },
                complete: framework.unblockUI,
                error: (error) => {
                    let res = error
                    if (res.code == 500) {
                        self.displayNotification({
                            title: "系统提示",
                            message: res['msg'],
                            type: 'danger',
                            sticky: false
                        });
                        return
                    }
                    if (res.code == 200) {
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

        import_default_rate_data_func: function () {
            $("#upload_default_rate_data").val('')
            $("#upload_default_rate_data").click()
        },
        upload_default_rate_data_func() {
            let self = this;
            let form_data = $('#upload_default_rate_data')[0].files[0];
            framework.blockUI()
            session.get_file({
                // 路由地址
                url: '/default_rate_data/import',
                data: {
                    file: form_data,
                },
                complete: framework.unblockUI,
                error: (error) => {
                    let res = error
                    if (res.code == 500) {
                        self.displayNotification({
                            title: "系统提示",
                            message: res['msg'],
                            type: 'danger',
                            sticky: false
                        });
                        return
                    }
                    if (res.code == 200) {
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

        city_sales_import_func: function () {
            $("#upload_city_sales").val('')
            $("#upload_city_sales").click()
        },
        upload_city_sales_func() {
            let self = this;
            let form_data = $('#upload_city_sales')[0].files[0];
            framework.blockUI()
            session.get_file({
                // 路由地址
                url: '/city_sales/import',
                data: {
                    file: form_data,
                },
                complete: framework.unblockUI,
                error: (error) => {
                    let res = error
                    if (res.code == 500) {
                        self.displayNotification({
                            title: "系统提示",
                            message: res['msg'],
                            type: 'danger',
                            sticky: false
                        });
                        return
                    }
                    if (res.code == 200) {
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


        material_find_manage_import_func: function () {
            $("#upload_material_find_manage").val('')
            $("#upload_material_find_manage").click()
        },
        upload_material_find_manage_func() {
            let self = this;
            let form_data = $('#upload_material_find_manage')[0].files[0];
            framework.blockUI()
            session.get_file({
                // 路由地址
                url: '/material_find_manage/import',
                data: {
                    file: form_data,
                },
                complete: framework.unblockUI,
                error: (error) => {
                    let res = error
                    if (res.code == 500) {
                        self.displayNotification({
                            title: "系统提示",
                            message: res['msg'],
                            type: 'danger',
                            sticky: false
                        });
                        return
                    }
                    if (res.code == 200) {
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
        material_find_manage_export_func:function () {
            let self = this;
            let state = self.model.get(self.handle, {raw: true});
            let domain = JSON.stringify(state.getDomain())
            framework.blockUI()
            session.get_file({
                // 路由地址
                url: '/material_find_manage/export',
                data: {
                    domain
                },
                complete: framework.unblockUI,
                error: (error) => {
                    let res = error
                    if (res.code == 500) {
                        self.displayNotification({
                            title: "系统提示",
                            message: res['msg'],
                            type: 'danger',
                            sticky: false
                        });
                        return
                    }
                    if (res.code == 200) {
                        self.displayNotification({
                            title: "系统提示",
                            message: res['msg'],
                            type: 'success',
                            sticky: false
                        });
                    }
                }
            })
        },

        // BOM组件部件名称与供应商名录页面导出
        default_type_data_export_func: function () {
            let self = this;
            let state = self.model.get(self.handle, {raw: true});
            let domain = JSON.stringify(state.getDomain())
            let selectedArr = self.getSelectedIds();
            if (self.isDomainSelected) {
                selectedArr = []
            }
            let url = '/default_type_data/export'
            if(self.modelName == 'default.data'){
                url = '/default_data/export'
            }
            framework.blockUI()
            session.get_file({
                // 路由地址
                url: url,
                data: {
                    domain,
                    ids: selectedArr
                },
                complete: framework.unblockUI,
                error: (error) => {
                    let res = error
                    if (res.code == 500) {
                        self.displayNotification({
                            title: "系统提示",
                            message: res['msg'],
                            type: 'danger',
                            sticky: false
                        });
                        return
                    }
                    if (res.code == 200) {
                        self.displayNotification({
                            title: "系统提示",
                            message: res['msg'],
                            type: 'success',
                            sticky: false
                        });
                    }
                }
            })
        },

        // 服务器备件服务导出
        service_cost_export_func: function () {
            let self = this;
            let state = self.model.get(self.handle, {raw: true});
            let domain = JSON.stringify(state.getDomain())
            framework.blockUI()
            session.get_file({
                // 路由地址
                url: 'service_cost/export',
                data: {
                    domain
                },
                complete: framework.unblockUI,
                error: (error) => {
                    let res = error
                    if (res.code == 500) {
                        self.displayNotification({
                            title: "系统提示",
                            message: res['msg'],
                            type: 'danger',
                            sticky: false
                        });
                        return
                    }
                    if (res.code == 200) {
                        self.displayNotification({
                            title: "系统提示",
                            message: res['msg'],
                            type: 'success',
                            sticky: false
                        });
                    }
                }
            })
        },
        service_cost_type_flag_select_func: function (ev) {
            let type_flag = $('.service_cost_type_flag_select').val()
            localStorage.setItem('service_cost_type_flag', type_flag)
            this.trigger_up('reload')
        },
        service_cost_refresh_func: function (){
            let self = this
            self._rpc({
                route: '/service_cost/refresh_data',
                params: {
                    searchParams: JSON.parse(localStorage.getItem('service_cost_kuntai_time')) || null
                }
            }).then(res=>{
                if(res.code == 200){
                    self.displayNotification({
                        title: "系统提示",
                        message: res.msg,
                        type: 'success',
                        sticky: false
                    })
                    self.trigger_up('reload')
                }else{
                    self.displayNotification({
                        title: "系统提示",
                        message: res.msg,
                        type: 'danger',
                        sticky: false
                    })
                }
            })
        },

        // 移交价清单导入
        import_average_transfer_price_func: function () {
            $("#upload_average_transfer_price_data").val('')
            $("#upload_average_transfer_price_data").click()
        },
        upload_average_transfer_price_data_func() {
            let self = this;
            let form_data = $('#upload_average_transfer_price_data')[0].files[0];
            framework.blockUI()
            session.get_file({
                // 路由地址
                url: '/average_transfer_price/import',
                data: {
                    file: form_data,
                },
                complete: framework.unblockUI,
                error: (error) => {
                    let res = error
                    if (res.code == 500) {
                        self.displayNotification({
                            title: "系统提示",
                            message: res['msg'],
                            type: 'danger',
                            sticky: false
                        });
                        return
                    }
                    if (res.code == 200) {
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

        // 69对应302物料管理导入
        import_material_manage_func: function () {
            $("#upload_import_material_manage_data").val('')
            $("#upload_import_material_manage_data").click()
        },
        upload_import_material_manage_data_func() {
            let self = this;
            let form_data = $('#upload_import_material_manage_data')[0].files[0];
            framework.blockUI()
            session.get_file({
                // 路由地址
                url: '/material_manage/import',
                data: {
                    file: form_data,
                },
                complete: framework.unblockUI,
                error: (error) => {
                    let res = error
                    if (res.code == 500) {
                        self.displayNotification({
                            title: "系统提示",
                            message: res['msg'],
                            type: 'danger',
                            sticky: false
                        });
                        return
                    }
                    if (res.code == 200) {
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

        change_kuntai_time_func: function (e){
            let searchParams = JSON.parse(localStorage.getItem(`service_cost_kuntai_time`)) || {
                kuntai_start_time: '',
                kuntai_end_time: '',
            }
            searchParams[e.target.className] = e.target.value
            localStorage.setItem(`service_cost_kuntai_time`, JSON.stringify(searchParams))
            this.refresh_table_data_func()
        },

        refresh_table_data_func: function (){
            let self = this
            self.model.localData[self.handle].offset = 0
            self.trigger_up('reload')
        },
    });

    const BiConListModel = BasicModel.extend({
        _searchReadUngroupedList: function (list) {
            var self = this;
            var fieldNames = list.getFieldNames();
            var prom;
            if (self.loadParams.modelName == 'service.cost') {
                if (localStorage.getItem('service_cost_type_flag')) {
                    list.context['type_flag'] = localStorage.getItem('service_cost_type_flag')
                } else {
                    list.context['type_flag'] = ''
                }
                let searchParams = JSON.parse(localStorage.getItem('service_cost_kuntai_time'))
                list.context.searchParams = searchParams
            }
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

    //这块代码是继承ListView在原来的基础上进⾏扩展
    //这块⼀般只需要在config中添加上⾃⼰的Model,Renderer,Controller
    //这⾥我就对原来的Controller进⾏了扩展编写，所以就配置了⼀下BiConListController
    var BiConListView = ListView.extend({
        config: _.extend({}, ListView.prototype.config, {
            Controller: BiConListController,
            Model: BiConListModel
        }),
    });
    //这⾥⽤来注册编写的视图BiConListView，第⼀个字符串是注册名到时候需要根据注册名调⽤视图
    viewRegistry.add('default_data_button_view', BiConListView);
    return BiConListView;
});
