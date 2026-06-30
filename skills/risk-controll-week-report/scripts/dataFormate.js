'use strict';

const _this = {
    dataList: [],
    totalList: [],
    biandian: [], //12
    shudian: [], //12
    peidian: [], //13
    fadian: [],
    peinongwangSb: [],
    otherSb: [],
    jidianbaohu: [],
    zhiliuyunjian: [],

    xianligongcheng: [],
    biandiangongcheng: [],
    peinongwanggongchengJJ: [],
    fadianjijiangongcheng: [],
    otherJJ: [],

    zonghenengyuan: [],
    chongdianhuandian: [],
    fenbushidianyuanbingwang: [],
    jiliang: [],
    baozhuang: [],
    yongdianjiancha: [],
    yongdianxinxicaiji: [],
    otherYX: [],

    xinxiXX: [],
    tongxinXX: [],
    otherXX: [],

    zidonghua: [],
    xinxiDT: [],
    tongxinDT: [],
    huiyi: [],
    otherDT: [],

    zongfu: [],
    otherHQ: [],

    chanyejijian: [],
    chanyeshebei: [],
    chanyexinxi: [],
    chanyediaotong: [],
    chanyehouqin: [],
    startYoy: undefined
}


function formatDate(date, fmt = 'YYYY-MM-DD') {
    const year = date.getFullYear();
    // 月份从0开始，要+1
    const month = String(date.getMonth() + 1).padStart(2, '0');
    const day = String(date.getDate()).padStart(2, '0');
    const hours = String(date.getHours()).padStart(2, '0');
    const minutes = String(date.getMinutes()).padStart(2, '0');
    const seconds = String(date.getSeconds()).padStart(2, '0');

    return fmt
        .replace('YYYY', year)
        .replace('MM', month)
        .replace('DD', day)
        .replace('HH', hours)
        .replace('mm', minutes)
        .replace('ss', seconds);
}

const date = [
    formatDate(new Date(new Date().setDate(new Date().getDate() - 7))),
    formatDate(new Date(new Date().setDate(new Date().getDate() - 1)))
]

let totalInfo = undefined

function mkNykzqExcel() {
    let city = ''
    var today = new Date(date[0]);
    var next = new Date(date[1]);
    var month1 = today.getMonth() + 1;
    var day1 = today.getDate();
    var month2 = next.getMonth() + 1;
    var day2 = next.getDate();
    var nextDay = month2 + '月' + day2 + '日';
    var qxzndbObj = {
        sheet: `${city}${nextDay}周管控计划表`,
        cols: [],
        mergesArr: ['A1:O1', 'A2:O2'],
        columnsWidth: [10, 30, 30, 10, 10, 10, 20, 20, 20, 20, 20, 20, 10, 10, 10, 10, 10, 10]
    };
    let CHNUM = ['一', '二', '三', '四', '五', '六', '七'];
    _this.dataList.forEach(item => {
        item.dwyxRisk = item.dwyxRisk != '0' ? CHNUM[item.dwyxRisk - 1] + '级' : '无';
        item.sgRisk = item.sgRisk != '0' ? CHNUM[item.sgRisk - 1] + '级' : '无';
        item.zyaqRisk = item.zyaqRisk != '0' ? CHNUM[item.zyaqRisk - 1] + '级' : '无';
        item.xxtxRisk = item.xxtxRisk && item.xxtxRisk != '0' && item.xxtxRisk != '1' ? CHNUM[item.xxtxRisk - 1] + '级' : '无';
    });
    qxzndbObj.cols.push(['index', `${city}${nextDay}周管控计划`, totalInfo, '序号']);
    qxzndbObj.cols.push(['workPlanName', '', '', '计划名称']);
    qxzndbObj.cols.push(['workContent', '', '', '工作内容']);
    qxzndbObj.cols.push(['leibie', '', '', '专业类别']);
    qxzndbObj.cols.push(['isPowerCut', '', '', '是否停电']);
    qxzndbObj.cols.push(['workNum', '', '', '作业人数']);
    qxzndbObj.cols.push(['ssUnit', '', '', '实施(施工)单位']);
    qxzndbObj.cols.push(['workManage', '', '', '工作负责人和联系方式']);
    qxzndbObj.cols.push(['sjDgr', '', '', '省级到岗到位人员和联系方式']);
    qxzndbObj.cols.push(['dsDgr', '', '', '市级到岗到位人员和联系方式']);
    qxzndbObj.cols.push(['xjDgr', '', '', '县级到岗到位人员和联系方式']);
    qxzndbObj.cols.push(['jlDgr', '', '', '监理人员到位人员和联系方式']);
    qxzndbObj.cols.push(['dwyxRisk', '', '', '电网运行风险']);
    qxzndbObj.cols.push(['sgRisk', '', '', '施工作业风险']);
    qxzndbObj.cols.push(['xxtxRisk', '', '', '信息通信风险']);
    qxzndbObj.cols.push(['zyaqRisk', '', '', '生产作业风险']);
    qxzndbObj.cols.push(['beginTime', '', '', '计划开工时间']);
    qxzndbObj.cols.push(['endTime', '', '', '计划结束时间']);

    var index = 4;
    var sections = [
        {name: '变电运检', data: _this.biandian},
        {name: '输电运检', data: _this.shudian},
        {name: '配电运检', data: _this.peidian},
        {name: '发电运检', data: _this.fadian},
        {name: '配农网工程（设备）', data: _this.peinongwangSb},
        {name: '继电保护', data: _this.jidianbaohu},
        {name: '业扩工程', data: _this.yekuo},
        {name: '直流运检', data: _this.zhiliuyunjian},
        {name: '其他类别（设备）', data: _this.otherSb},
        {name: '线路工程', data: _this.xianlugongcheng},
        {name: '变电工程', data: _this.biandiangongcheng},
        {name: '配农网工程（基建）', data: _this.peinongwanggongchengJJ},
        {name: '发电基建工程', data: _this.fadianjijiangongcheng},
        {name: '其他类别（基建）', data: _this.otherJJ},
        {name: '综合能源服务项目', data: _this.zonghenengyuan},
        {name: '充换电服务', data: _this.chongdianhuandian},
        {name: '分布式电源并网现场服务', data: _this.fenbushidianyuanbingwang},
        {name: '计量', data: _this.jiliang},
        {name: '报装', data: _this.baozhuang},
        {name: '用电检查', data: _this.yongdianjiancha},
        {name: '用电信息采集', data: _this.yongdianxinxicaiji},
        {name: '其他类别（营销）', data: _this.otherYX},
        {name: '信息（信息）', data: _this.xinxiXX},
        {name: '通信（信息）', data: _this.tongxinXX},
        {name: '其他类别（信息）', data: _this.otherXX},
        {name: '自动化', data: _this.zidonghua},
        {name: '信息（调通）', data: _this.xinxiDT},
        {name: '通信（调通）', data: _this.tongxinDT},
        {name: '会议', data: _this.huiyi},
        {name: '其他类别（调通）', data: _this.otherDT},
        {name: '综服', data: _this.zongfu},
        {name: '其他类别（后勤）', data: _this.otherHQ},
        {name: '产业基建', data: _this.chanyejijian},
        {name: '产业设备', data: _this.chanyeshebei},
        {name: '产业信息', data: _this.chanyexinxi},
        {name: '产业调通', data: _this.chanyediaotong},
        {name: '产业后勤', data: _this.chanyehouqin},
    ];
    sections.forEach(section => {
        if (section.data.length > 0) {
            _this.totalList.push({
                index: section.name + '（' + section.data.length + '）'
            });
            qxzndbObj.mergesArr.push('A' + index + ':R' + index);
            var subIndex = 0;

            let list = _this.sortedArr(section.data)
            for (var item of list) {
                ++subIndex;
                item.index = subIndex;
                item.leibie = section.name;
                _this.totalList.push(item);
            }
            index += subIndex + 1;
        }
    });
    return qxzndbObj;
}

function excelExport() {
    let city = ''
    _this.jiliang = _this.dataList.filter(item => item.zylbType === '31');
    // 设备
    _this.shudian = _this.dataList.filter(item => item.zylbType === '11');
    _this.biandian = _this.dataList.filter(item => item.zylbType === '12');
    _this.peidian = _this.dataList.filter(item => item.zylbType === '13');
    _this.fadian = _this.dataList.filter(item => item.zylbType === '14');
    _this.peinongwangSb = _this.dataList.filter(item => item.zylbType === '15');
    _this.otherSb = _this.dataList.filter(item => item.zylbType === '16');
    _this.jidianbaohu = _this.dataList.filter(item => item.zylbType === '17');
    _this.yekuo = _this.dataList.filter(item => item.zylbType === '18');
    _this.zhiliuyunjian = _this.dataList.filter(item => item.zylbType === '19');

    // 基建
    _this.xianlugongcheng = _this.dataList.filter(item => item.zylbType === '21');
    _this.biandiangongcheng = _this.dataList.filter(item => item.zylbType === '22');
    _this.peinongwanggongchengJJ = _this.dataList.filter(item => item.zylbType === '23');
    _this.fadianjijiangongcheng = _this.dataList.filter(item => item.zylbType === '24');
    _this.otherJJ = _this.dataList.filter(item => item.zylbType === '25');


    _this.zonghenengyuan = _this.dataList.filter(item => item.zylbType === '38');
    _this.chongdianhuandian = _this.dataList.filter(item => item.zylbType === '37');
    _this.fenbushidianyuanbingwang = _this.dataList.filter(item => item.zylbType === '36');
    _this.jiliang = _this.dataList.filter(item => item.zylbType === '31');
    _this.baozhuang = _this.dataList.filter(item => item.zylbType === '32');
    _this.yongdianjiancha = _this.dataList.filter(item => item.zylbType === '33');
    _this.yongdianxinxicaiji = _this.dataList.filter(item => item.zylbType === '34');
    _this.otherYX = _this.dataList.filter(item => item.zylbType === '35');

    _this.xinxiXX = _this.dataList.filter(item => item.zylbType === '41');
    _this.tongxinXX = _this.dataList.filter(item => item.zylbType === '42');
    _this.otherXX = _this.dataList.filter(item => item.zylbType === '43');

    _this.zidonghua = _this.dataList.filter(item => item.zylbType === '51');
    _this.xinxiDT = _this.dataList.filter(item => item.zylbType === '53');
    _this.tongxinDT = _this.dataList.filter(item => item.zylbType === '54');
    _this.huiyi = _this.dataList.filter(item => item.zylbType === '55');
    _this.otherDT = _this.dataList.filter(item => item.zylbType === '52');

    _this.zongfu = _this.dataList.filter(item => item.zylbType === '61');
    _this.otherHQ = _this.dataList.filter(item => item.zylbType === '62');

    _this.chanyejijian = _this.dataList.filter(item => item.zylbType === '7a');
    _this.chanyeshebei = _this.dataList.filter(item => item.zylbType === '7b');
    _this.chanyexinxi = _this.dataList.filter(item => item.zylbType === '7c');
    _this.chanyediaotong = _this.dataList.filter(item => item.zylbType === '7d');
    _this.chanyehouqin = _this.dataList.filter(item => item.zylbType === '7e');

    // 生产作业风险
    let level1_sc_count = _this.dataList.filter(item => item.zyaqRisk === '1').length;
    let level2_sc_count = _this.dataList.filter(item => item.zyaqRisk === '2').length;
    let level3_sc_count = _this.dataList.filter(item => item.zyaqRisk === '3').length;
    let level4_sc_count = _this.dataList.filter(item => item.zyaqRisk === '4').length;
    let level5_sc_count = _this.dataList.filter(item => item.zyaqRisk === '5').length;
    // 施工作业风险
    let level2_sg_count = _this.dataList.filter(item => item.sgRisk === '2').length;
    let level3_sg_count = _this.dataList.filter(item => item.sgRisk === '3').length;
    let level4_sg_count = _this.dataList.filter(item => item.sgRisk === '4').length;
    let level5_sg_count = _this.dataList.filter(item => item.sgRisk === '5').length;
    // 电网风险
    let level1_dw_count = _this.dataList.filter(item => item.dwyxRisk === '1').length;
    let level2_dw_count = _this.dataList.filter(item => item.dwyxRisk === '2').length;
    let level3_dw_count = _this.dataList.filter(item => item.dwyxRisk === '3').length;
    let level4_dw_count = _this.dataList.filter(item => item.dwyxRisk === '4').length;
    let level5_dw_count = _this.dataList.filter(item => item.dwyxRisk === '5').length;
    let level6_dw_count = _this.dataList.filter(item => item.dwyxRisk === '6').length;
    let level7_dw_count = _this.dataList.filter(item => item.dwyxRisk === '7').length;

    // 六级电网风险
    let zy3_dw6 = _this.dataList.filter(item => (item.dwyxRisk === '6' && item.sgRisk === '3') || (item.dwyxRisk === '6' && item.zyaqRisk === '3')).length;
    let zy4_dw6 = _this.dataList.filter(item => (item.dwyxRisk === '6' && item.sgRisk === '4') || (item.dwyxRisk === '6' && item.zyaqRisk === '4')).length;
    let zy5_dw6 = _this.dataList.filter(item => (item.dwyxRisk === '6' && item.sgRisk === '5') || (item.dwyxRisk === '6' && item.zyaqRisk === '5')).length;
    let zy2_dw6 = _this.dataList.filter(item => (item.dwyxRisk === '6' && item.sgRisk === '2') || (item.dwyxRisk === '6' && item.zyaqRisk === '2')).length;

    // 七级电网风险
    let zy3_dw7 = _this.dataList.filter(item => (item.dwyxRisk === '7' && item.sgRisk === '3') || (item.dwyxRisk === '7' && item.zyaqRisk === '3')).length;
    let zy4_dw7 = _this.dataList.filter(item => (item.dwyxRisk === '7' && item.sgRisk === '4') || (item.dwyxRisk === '7' && item.zyaqRisk === '4')).length;
    let zy5_dw7 = _this.dataList.filter(item => (item.dwyxRisk === '7' && item.sgRisk === '5') || (item.dwyxRisk === '7' && item.zyaqRisk === '5')).length;
    let zy2_dw7 = _this.dataList.filter(item => (item.dwyxRisk === '7' && item.sgRisk === '2') || (item.dwyxRisk === '7' && item.zyaqRisk === '2')).length;

    // '四级作业风险3项（生产3项）；五级作业风险30项（生产30项）；共计33项作业，作业人数85人（主业33项，作业人数85人；停电19项，不停电14项）'
    let zyfx2 = level2_sc_count + level2_sg_count === 0 ? '' : `二级作业风险${level2_sc_count + level2_sg_count}项（生产${level2_sc_count}项，施工${level2_sg_count}项，涉及五级电网风险${level5_dw_count}项、六级电网风险${zy2_dw6}项、七级电网风险${zy2_dw7}项）；`
    let zyfx3 = level3_sc_count + level3_sg_count === 0 ? '' : `三级作业风险${level3_sc_count + level3_sg_count}项（生产${level3_sc_count}项，施工${level3_sg_count}项，涉及五级电网风险${level5_dw_count}项、六级电网风险${zy3_dw6}项、七级电网风险${zy3_dw7}项)；`
    let zyfx4 = level4_sc_count + level4_sg_count === 0 ? '' : `四级作业风险${level4_sc_count + level4_sg_count}项（生产${level4_sc_count}项，施工${level4_sg_count}项，涉及五级电网风险${level5_dw_count}项、六级电网风险${zy4_dw6}项、七级电网风险${zy4_dw7}项）；`
    let zyfx5 = level5_sc_count + level5_sg_count === 0 ? '' : `五级作业风险${level5_sc_count + level5_sg_count}项（生产${level5_sc_count}项，施工${level5_sg_count}项，涉及五级电网风险${level5_dw_count}项、六级电网风险${zy5_dw6}项、七级电网风险${zy5_dw7}项）；`

    let tit1 = zyfx2 + '\n' + zyfx3 + '\n' + zyfx4 + '\n' + zyfx5 + '\n';

    let zy_list = _this.dataList.filter(item => item.ssUnitType == '1'); // 主业
    let cy_list = _this.dataList.filter(item => item.ssUnitType != '1'); // 产业
    let zyry = zy_list.reduce((sum, item) => sum + item.workNum, 0); // 主业人数
    let cyry = cy_list.reduce((sum, item) => sum + item.workNum, 0); // 产业人数
    let zyrs = _this.dataList.reduce((sum, item) => sum + item.workNum, 0);

    let power_num = _this.dataList.filter(item => item.isPowerCut == '是').length; // 停电项
    let no_power_num = _this.dataList.filter(item => item.isPowerCut == '否').length; // 不停电项

    let tit2 = `共计${_this.dataList.length}项作业，作业人数${zyrs}人（主业${zy_list.length}项，作业人数${zyry}人；产业${cy_list.length}项，作业人数${cyry}人；停电${power_num}项，不停电${no_power_num}项）。`

    // 二级作业风险0项（生产0项，施工0项，涉及五级电网风险0项、六级电网风险0项、七级电网风险0项）。
    // 三级作业风险0项（生产0项，施工0项，涉及五级电网风险0项、六级电网风险0项、七级电网风险0项）。
    // 四级作业风险0项（生产0项，施工0项，涉及五级电网风险0项、六级电网风险0项、七级电网风险0项）。
    // 五级作业风险0项（生产0项，施工0项，涉及五级电网风险0项、六级电网风险0项、七级电网风险0项）。
    // 共计0项作业，作业人数0人（主业0项，作业人数0人；产业0项，作业人数0人；停电0项，不停电0项）。

    _this.totalInfo = tit1 + tit2;
    var excleInI = [];
    var excelDatas = [];
    excleInI.push(mkNykzqExcel());
    excelDatas.push(_this.totalList)
    _this.startYoy = 100;
    let params = {
        titles: excleInI,
        date: `周管控计划表（ ${formatDate(new Date())}）`,
        datas: excelDatas,
    }
    return JSON.stringify(params)
}

module.exports = function (args) {
    if (args[0]) {
         _this.dataList = JSON.parse(args[0])
    }
    _this.dataList.forEach(item => {
        const match = item.workPlanName.match(/\d+(?:kV|千伏)/)
        item.kvvalue = match ? parseInt(match[0].replace(/kV|千伏/g, ''), 10) : 0
        item.isPowerCut = item.powerCut == '1' ? '是' : '否'
    })
    return excelExport()
};