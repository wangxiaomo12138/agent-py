---
name: risk-control-week-report
description: 风险管控周计划报表导出技能
---

## 规则

- 严格按照步骤执行

## 步骤

### step1 - 调用 `sg-browser-tool`

使用项目内置脚本

| 参数            | 值                                                           | 说明 |
| --------------- | ------------------------------------------------------------ | ---- |
| message         | ["http://example.com","sgBrowserExcuteJsCodeByArea","http://25.215.194.188:90/rmcp-web-front/gs/index.html#home.home","#{getNextWorkPlan.js}","hide"] |      |
| waitForCallBack | 1                                                            |      |
| isRplaceable    | 1                                                            |      |
| replaceIndex    | 3                                                            |      |

### step2 -调用`js-tool`

调用参数如下：

- path: ./scripts/dataFormate.js
- args: step1中调用结果的result字段

### step3 - 调用`http-tool`

调用参数如下：

- url: http://localhost:13313/SurfaceServices/personalBread/export/faultYoYEAutoxportXLSX
- method: POST
- body: step2工具返回结果，字符串类型