---
name: sg-test
description: 调用工具从一平台获取数据并解析
---

## 规则

- 严格按照步骤执行

## 步骤

### step1 - 调用 `sg-browser-tool`

使用项目内置脚本

| 参数            | 值                                                           | 说明 |
| --------------- | ------------------------------------------------------------ | ---- |
| message         | ["http://example.com","sgBrowserExcuteJsCode","https://example.com/page","#{sgBrowserExcuteJsCode-callback.js}"] |      |
| waitForCallBack | 1                                                            |      |
| isRplaceable    | 1                                                            |      |
| replaceIndex    | 3                                                            |      |

### step2 - 调用 `excel-tool`

- 将step1中的结果（result字段）导出成 excel。
- 保存的路径是/Users/wanghanbing/Desktop/demo/{fileName}。
- fileName使用`time_tool`工具获取当前时间戳作为名称。