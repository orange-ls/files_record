odoo.define('network_bad_report_list', function (require) {
    "use strict";
    //这些是调⽤需要的模块
    var ListView = require('web.ListView');
    var FieldFloat = require('web.basic_fields').FieldFloat;
    var FieldMonetary = require('web.basic_fields').FieldMonetary;
    var viewRegistry = require('web.view_registry');
    var ListController = require('web.ListController');
    var ListRenderer = require('web.ListRenderer');
    var session = require('web.session');
    var fieldRegistry = require('web.field_registry');
    var framework = require("web.framework");
    var BasicModel = require('web.BasicModel');

    let filedPercentWidget = FieldFloat.extend({
        _render: function () {
            this._super.apply(this, arguments);
            if (typeof this.value == 'number') {
                this.$el.html((this.value * 100).toFixed(2) + '%').attr('title', this.value + '%');

            }
        }
    });

    let render_bad_rate_compared_widget = FieldMonetary.extend({
        _render: function () {
            this._super.apply(this, arguments);
            if (this.record.context.type == 1 && this.value == '高') {
                this.$el.data('value', this.value).css('color', 'red').attr('title', this.value);
            }
        }
    });

    var BiConListController = ListController.extend({
        //template: 'import_data_button',
        init: function (parent, model, renderer, params) {
            document.title = params.displayName
            this._super.apply(this, arguments);
        },
        renderButtons: function () {
            this._super.apply(this, arguments);
            let self = this
            this.$buttons.find(".network_bad_report_import").on('click', this.proxy('network_bad_report_import_func'));
            this.$buttons.find(".network_bad_report_export").on('click', this.proxy('network_bad_report_export_func'));
            this.$buttons.find("#network_bad_report_upload").on('change', this.proxy('network_bad_report_upload'));
            this.$buttons.find(".base_defect_rate_import").on('click', this.proxy('base_defect_rate_import'));
            this.$buttons.find(".base_defect_rate_export").on('click', this.proxy('base_defect_rate_export'));
            this.$buttons.find("#base_defect_rate_upload").on('change', this.proxy('base_defect_rate_upload'));
            this.$buttons.find("input[type=date]").on('change', this.proxy('change_date_func'));
            this.$buttons.find(".service_defect_rate_select").on('change', this.proxy('service_defect_rate_select_func'));

            // 整机故障返还率导出
            this.$buttons.find(".export_complete_defect_data").on('click', this.proxy('export_complete_defect_data_func'));


            this.$buttons.find(".rate_time_select").on('change', this.proxy('rate_time_change'));
        },

        updateButtons: function (){
            this._super.apply(this, arguments);
            let self = this
            $(document).ready(function () {
                $('.o_cp_bottom_left').css({"position": "relative"});
                $(".o_list_button_add").addClass('o_hidden')
                let date = new Date()
                let currentDate = date.getFullYear() + "-" + ((date.getMonth() + 1).toString().padStart(2, '0')) + "-" + (date.getDate()).toString().padStart(2, '0');
                let startDate = date.getFullYear() -2 + "-" + ((date.getMonth() + 1).toString().padStart(2, '0')) + "-" + (date.getDate()).toString().padStart(2, '0');
                if (self.modelName == 'base.defect.rate') {
                    let searchParams = JSON.parse(sessionStorage.getItem(`${self.modelName}_${self.renderer.state.context.type}_search_params`))
                    if(searchParams){
                        $('.end_time').val(searchParams.end_time)
                        $('.start_time').val(searchParams.start_time)
                    }else{
                        $('.start_time').val(startDate)
                        $('.end_time').val(currentDate)
                        searchParams = {
                            start_time: startDate,
                            end_time: currentDate,
                        }
                        sessionStorage.setItem(`${self.modelName}_${self.renderer.state.context.type}_search_params`, JSON.stringify(searchParams))
                    }
                } else if(self.modelName == 'complete.defect.rate'){
                    // let searchParams = JSON.parse(sessionStorage.getItem(`${self.modelName}_search_params`))
                    //  if(searchParams){
                    //     $('.start_time').val(searchParams.start_time)
                    //  }else{
                    //     $('.start_time').val(currentDate)
                    //  }
                    // sessionStorage.removeItem(`${self.modelName}_search_params`)
                    if (!$('.complete_defect_rate_start_time').val()){
                        $('.complete_defect_rate_start_time').val(currentDate)
                    }
                }
                else{
                    let searchParams = JSON.parse(sessionStorage.getItem(`${self.modelName}_search_params`))
                    if(searchParams){
                        $('.end_time').val(searchParams.end_time)
                        $('.start_time').val(searchParams.start_time)
                    }else{
                        $('.start_time').val(startDate)
                        $('.end_time').val(currentDate)
                        searchParams = {
                            start_time: startDate,
                            end_time: currentDate,
                        }
                        sessionStorage.setItem(`${self.modelName}_search_params`, JSON.stringify(searchParams))
                    }
                }
            })
        },

        change_date_func: function (e){
            let modelName = this.modelName
            let type = this.renderer.state.context.type
            if (modelName == 'base.defect.rate') {
                let searchParams = JSON.parse(sessionStorage.getItem(`${modelName}_${type}_search_params`))
                searchParams[e.target.className] = e.target.value
                sessionStorage.setItem(`${modelName}_${type}_search_params`, JSON.stringify(searchParams))
            } else if(modelName == 'complete.defect.rate'){
                let searchParams = {
                    start_time: e.target.value,
                }
                // sessionStorage.setItem(`${modelName}_search_params`, JSON.stringify(searchParams))
            }else{
                let searchParams = JSON.parse(sessionStorage.getItem(`${modelName}_search_params`))
                searchParams[e.target.className] = e.target.value
                sessionStorage.setItem(`${modelName}_search_params`, JSON.stringify(searchParams))
            }
            this.refresh_table_data_func()
        },
        upload(url,id) {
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
                    if (res.code === 200) {
                        self.displayNotification({
                            title: "系统提示",
                            message: res['msg'],
                            type: 'success',
                            sticky: false
                        });
                        self.trigger_up('reload')
                    }else{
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
        export(url) {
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
                url: url,
                data: {
                    domain, context, order, fields, offset, limit, ids,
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
        get_type() {
            const type = this.model.get(this.handle, { raw: true }).getContext()?.type;
            const importTypeMap = {
                0: "2",
                1: "3",
                2: "4"
            };
            return importTypeMap[type] || "1";
        },
        base_defect_rate_import:function () {
           $("#base_defect_rate_upload").val('')
           $("#base_defect_rate_upload").click()
        },
        base_defect_rate_upload:function () {
            this.upload('/base_defect_rate/material_sales_volume/import', '#base_defect_rate_upload')
        },
        base_defect_rate_export() {
            if (this.modelName == 'hw.defect.repair.rate') {
                this.export('/hw_defect_rate/export')
            } else {
                this.export('/base_defect_rate/export')
            }
        },
        network_bad_report_import_func: function () {
           $("#network_bad_report_upload").val('')
           $("#network_bad_report_upload").click()

        },
        network_bad_report_upload:function () {
            this.upload('/base_defect_rate/material_sales_volume/import', '#network_bad_report_upload')
        },
        network_bad_report_export_func: function () {
            let self = this;
            let state = self.model.get(self.handle, {raw: true});
            let domain = JSON.stringify(state.getDomain())
            let context = JSON.stringify(state.context)

            session.get_file({
                // 路由地址
                url: '/spare_parts/network_bad_report/export',
                data: {domain, context},
                complete: framework.unblockUI,
                success: (res) => {
                    if (res && res.code && res.code === '500') {
                        self.displayNotification({
                            title: "系统提示",
                            message: res.msg,
                            type: 'danger',
                            sticky: false
                        })
                    } else {
                        self.displayNotification({
                            title: "系统提示",
                            message: "导出成功",
                            type: 'success',
                            sticky: false
                        })
                    }
                },
                error: (error) => {
                    self.displayNotification({
                        title: "系统提示",
                        message: '导出失败',
                        type: 'danger',
                        sticky: false
                    })
                }
            });
        },

        refresh_table_data_func: function (){
            let self = this
            let state = self.model.get(self.handle, {raw: true});
            let domain = state.getDomain()
            self.get_search_data()
            self.model.localData[self.handle].offset = 0
            self.trigger_up('reload')
        },

        get_search_data: function (){
            let date = new Date()
            let currentDate = date.getFullYear() + "-" + ((date.getMonth() + 1).toString().padStart(2, '0')) + "-" + (date.getDate()).toString().padStart(2, '0');
            let startDate = date.getFullYear() -2 + "-" + ((date.getMonth() + 1).toString().padStart(2, '0')) + "-" + (date.getDate()).toString().padStart(2, '0');
            let start_time = $('.start_time').val()
            let end_time = $('.end_time').val()
            if(start_time == ''){
                $('.start_time').val(startDate)
                start_time = startDate
            }
            if(end_time == ''){
                $('.end_time').val(currentDate)
                end_time = currentDate
            }
            let modelName = this.modelName
            let search_params = {
                start_time,
                end_time,
            }
            if (modelName == 'base.defect.rate') {
                let type = this.renderer.state.context.type
                sessionStorage.setItem(`${modelName}_${type}_search_params`, JSON.stringify(search_params))
            } else if(modelName != 'complete.defect.rate'){
                sessionStorage.setItem(`${modelName}_search_params`, JSON.stringify(search_params))
            }
        },

        // 产品维度 || 物料维度切换
        service_defect_rate_select_func: async function (ev) {
            this.trigger_up('reload')
        },

        export_complete_defect_data_func: function (){
            let self = this
            let ids = self.getSelectedIds()
            let table_data = this.renderer.state.data
            let select_data = []
            $('.export_complete_defect_data').html('<i class="fa fa-refresh"></i>正在导出').attr('disabled','disabled').css({cursor: 'not-allowed'})
            $('.fa-refresh').addClass('fa-spin')
            for(let i of ids){
                for(let data_item of table_data){
                    if(data_item.res_id == i){
                        select_data.push(data_item.data.model)
                    }
                }
            }

            session.get_file({
                // 路由地址
                url: '/complete_defect_rate/export',
                data: {
                    model: JSON.stringify(select_data),
                    start_time: $('.complete_defect_rate_start_time').val()
                },
                complete: framework.unblockUI,
                success: (res) => {
                    if (res && res.code && res.code === '500') {
                        self.displayNotification({
                            title: "系统提示",
                            message: res.msg,
                            type: 'danger',
                            sticky: false
                        })
                    } else {
                        self.displayNotification({
                            title: "系统提示",
                            message: "导出成功",
                            type: 'success',
                            sticky: false
                        })
                    }
                    $('.export_complete_defect_data').html('<i class="fa fa-cloud-upload"></i>导出').removeAttr('disabled').css({cursor: 'pointer'})
                },
                error: (error) => {
                    $('.export_complete_defect_data').html('<i class="fa fa-cloud-upload"></i>导出').removeAttr('disabled').css({cursor: 'pointer'})
                    self.displayNotification({
                        title: "系统提示",
                        message: '导出失败',
                        type: 'danger',
                        sticky: false
                    })
                }
            });
        },

        rate_time_change: function (ev){
            let self = this
            let ids = self.getSelectedIds()
            let state = self.model.get(self.handle, {raw: true});
            let domain = JSON.stringify(state.getDomain())
            let context = JSON.stringify(state.context)
            if(ids.length == 0){
                self.displayNotification({
                    title: "系统提示",
                    message: '最少选择一条数据',
                    type: 'danger',
                    sticky: false
                })
                $('.rate_time_select').val('')
                return
            }
            if(ev.target.value == ''){
                return
            }
            session.get_file({
                // 路由地址
                url: '/hw_defect_rate/select_export',
                data: {
                    ids: JSON.stringify(ids),
                    select_flag: ev.target.value,
                    domain,
                    context
                },
                complete: framework.unblockUI,
                error: (error) => {
                    if (error.code == 500) {
                        self.displayNotification({
                            title: "系统提示",
                            message: '导出失败',
                            type: 'danger',
                            sticky: false
                        })
                    }
                }
            });
        }
    });
    var BiConListModel = BasicModel.extend({
        _searchReadUngroupedList: function (list) {
            var self = this;
            let date = new Date()
            let currentDate = date.getFullYear() + "-" + ((date.getMonth() + 1).toString().padStart(2, '0')) + "-" + (date.getDate()).toString().padStart(2, '0');
            let startDate = date.getFullYear() -2 + "-" + ((date.getMonth() + 1).toString().padStart(2, '0')) + "-" + (date.getDate()).toString().padStart(2, '0');
            let start_time = $('.start_time').val()
            let end_time = $('.end_time').val()
            if (list.model == 'base.defect.rate') {
                let searchParams = JSON.parse(sessionStorage.getItem(`${list.model}_${list.context.type}_search_params`))
                if(searchParams){
                    if(start_time == ''){
                        $('.start_time').val(startDate)
                        searchParams.start_time = startDate
                    }
                    if(end_time == ''){
                        $('.end_time').val(currentDate)
                        searchParams.end_time = currentDate
                    }
                    list.context.searchParams = searchParams
                    sessionStorage.setItem(`${list.model}_${list.context.type}_search_params`, JSON.stringify(searchParams))
                }else{
                    if(start_time == ''){
                        $('.start_time').val(startDate)
                    }
                    if (end_time == '') {
                        $('.end_time').val(currentDate)
                    }
                    list.context.searchParams = {
                        start_time: startDate,
                        end_time: currentDate,
                    }
                    sessionStorage.setItem(`${list.model}_${list.context.type}_search_params`, JSON.stringify(list.context.searchParams))
                }
                if (list.context.type == 1) {
                    if ($('.service_defect_rate_select').length > 0) {
                        list.context['flag'] = $('.service_defect_rate_select').val()
                    } else {
                        list.context['flag'] = 1
                    }
                }
            }else{
                let searchParams = JSON.parse(sessionStorage.getItem(`${list.model}_search_params`))
                if(searchParams){
                    if(start_time == ''){
                        $('.start_time').val(startDate)
                        searchParams.start_time = startDate
                    }
                    if(end_time == ''){
                        $('.end_time').val(currentDate)
                        searchParams.end_time = currentDate
                    }
                    list.context.searchParams = searchParams
                    sessionStorage.setItem(`${list.model}_search_params`, JSON.stringify(searchParams))
                }else{
                    if(list.model == 'complete.defect.rate'){
                        start_time = $('.complete_defect_rate_start_time').val()
                        if(!start_time){
                            $('.complete_defect_rate_start_time').val(currentDate)
                            list.context.searchParams = {
                                start_time: currentDate,
                            }
                        }else{
                            list.context.searchParams = {
                                start_time: start_time,
                            }
                        }
                    }else{
                        if(start_time == ''){
                            $('.start_time').val(startDate)
                        }
                        if (end_time == '') {
                            $('.end_time').val(currentDate)
                        }
                        list.context.searchParams = {
                            start_time: startDate,
                            end_time: currentDate,
                        }
                    }
                    // sessionStorage.setItem(`${list.model}_search_params`, JSON.stringify(list.context.searchParams))
                }
                if (list.model == 'hw.defect.repair.rate') {
                    list.context.flag = '2'
                }
            }
            var fieldNames = list.getFieldNames();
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
    })
    var badRateRenderer = ListRenderer.extend({
        _renderHeader: function () {
            if (this.state.model != 'hw.defect.repair.rate') {
                let tempColumns = []
                for (const columnItem of this.arch.children) {
                    if (this.state.model == 'base.defect.rate' && this.state.context.type == '1') {
                        if (this.state.context.flag == '2' && (columnItem.attrs.name != "material_code" && columnItem.attrs.name != "original_factory")) {
                            tempColumns.push(columnItem)
                        } else if (this.state.context.flag == '1' && (columnItem.attrs.name != "one_year_pjgd" && columnItem.attrs.name != "one_year_pjwghjs"  && columnItem.attrs.name != "gzjwfxjs"
                            && columnItem.attrs.name != "two_year_pjgd" && columnItem.attrs.name != "three_year_pjgd"  && columnItem.attrs.name != "four_year_pjgd"&& columnItem.attrs.name != "five_year_pjgd"
                            && columnItem.attrs.name != "two_year_pjwghjs" && columnItem.attrs.name != "three_year_pjwghjs"  && columnItem.attrs.name != "four_year_pjwghjs"&& columnItem.attrs.name != "five_year_pjwghjs"
                            && columnItem.attrs.name != "two_gzjwfxjs" && columnItem.attrs.name != "three_gzjwfxjs"  && columnItem.attrs.name != "four_gzjwfxjs"&& columnItem.attrs.name != "five_gzjwfxjs"
                            )) {
                            tempColumns.push(columnItem)
                        }
                    } else {
                        if (columnItem.attrs.name != "one_year_pjgd" && columnItem.attrs.name != "one_year_pjwghjs" && columnItem.attrs.name != "gzjwfxjs"
                            ) {
                            tempColumns.push(columnItem)
                        }
                    }
                }
                this.columns = tempColumns
            }
            console.log(this.columns)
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
            if (record.data.bad_rate_compared == "高" && this.state.model != 'hw.defect.repair.rate') {
                $tr.css({
                    'color': 'red',
                })
            }
            return $tr;
        },
        _renderHeaderCell: function(node) {
            var $th = this._super.apply(this, arguments);
            if (node.attrs.class && node.attrs.class.includes('has-custom-tooltip')) {
                if(node.attrs.name == 'sales_num'){
                    $th.attr('title', '近12个月当月在保数量和新增释义：取值溯源系统下计算产品-服务器整机存量信息，以计算截止时间为2024.7.12为例，逻辑如下--"产品交付时间"截止至2023.8.12在保期内的整机数量(即产品交付时间早于或等于2023.8.12，且维保服务结束时间晚于2023.8.12)+截止至2023.9.12在保期内的整机数量(即产品交付时间早于或等于2023.9.12，且维保服务结束时间晚于2023.9.12)+截止至2023.10.12在保期内的整机数量(即产品交付时间早于或等于2023.10.12，且产品交付时间时间晚于2023.10.12)+…...+截止至2024.7.12在保期内的整机数量(即产品交付时间早于或等于2024.7.12，且维保服务结束时间晚于2024.7.12)');
                }else if(node.attrs.name == 'repair_num'){
                    $th.attr('title', '近12个月报修确认故障整机量新增释义：取值逻辑--参考BCM报表下服务中心子菜单计算产品收发货表，①匹配“近12个月销量”(即近12个月销量)里的整机SN与“计算产品收发货表”里的整机SN项；②筛选计算产品收发货表报修时间为近1年数据（即2023.7.13-2024.7.12) ③ 类别筛选鲲泰服务器产品，且备件名称剔除SSD与HDD等两种条目④取值“测试结论”列锁定“故障件确认故障”。⑤供应商项抓取“华为"；⑥报修时间＜服务结束时间，需同时满足以上6点');
                }
            }
            return $th;
        },
    })
    // 这块代码是继承ListView在原来的基础上进⾏扩展
    // 这块⼀般只需要在config中添加上⾃⼰的Model,Renderer,Controller
    // 这⾥我就对原来的Controller进⾏了扩展编写，所以就配置了⼀下BiConListController
    var BiConListView = ListView.extend({
        config: _.extend({}, ListView.prototype.config, {
            Renderer: badRateRenderer,
            Controller: BiConListController,
            Model: BiConListModel
        }),
        _extractParamsFromAction: function (action) {
            var params = this._super.apply(this, arguments);
            params.hasActionMenus = false;
            params.searchMenuTypes = ['filter', 'favorite'];
            return params;
        },
    });
    //这⾥⽤来注册编写的视图BiConListView，第⼀个字符串是注册名到时候需要根据注册名调⽤视图
    viewRegistry.add('network_bad_report_list_view', BiConListView);
    fieldRegistry.add('filedPercentWidget', filedPercentWidget);
    fieldRegistry.add('render_bad_rate_compared_widget', render_bad_rate_compared_widget);
    return BiConListView;
});
