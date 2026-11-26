# 原版界面与 Python 后端

验收入口直接使用原始 `roomie-ai` 工作台的 HTML、React 组件和静态资源。Python 入口按路径分流。所有项目、照片、消息、回答、任务、SSE 事件和私有文件请求都由 FastAPI 执行。页面、框架资源与公开静态资源由原版 Next.js 渲染。双语文案和语言切换直接接在原版 Next.js 组件上。

## 本地启动

先确认原项目的 Next.js 服务在本机 3000。尚未运行时，在原项目目录运行 `npm run dev`。然后在 Python 项目根目录运行：

```powershell
.\compat\start.ps1
```

工作台入口为 http://127.0.0.1:3012/。项目使用 Python 后端自己的数据和匿名身份。真实模式请在本项目根目录的 .env.local 填写 OPENAI_API_KEY 和 ROOM_AI_MODE=live，然后重启 Python。无需在终端设置环境变量。原版 Next.js 保持运行。

Python 网关也转发原版 Next.js 开发服务器需要的热更新连接。首页和项目页右上角可切换简体中文和英文。浏览器记住选择，之后发给 Python Agent 的消息和回答也使用该语言。已有消息、方案和商品名保留原文。

## 运行原版浏览器测试

在原版 Next.js 已启动的情况下，用独立数据目录启动另一个 Python 测试实例。测试入口默认 3013：

```powershell
$env:ROOM_AI_DATA_DIR = Join-Path ([System.IO.Path]::GetTempPath()) ("room-ai-parity-" + [guid]::NewGuid())
$env:ROOM_AI_MOCK_STEP_SECONDS = "0.18"
.\compat\start.ps1 -Port 3013
```

在另一个终端的 room-ai 根目录执行：

```powershell
..\roomie-ai\node_modules\.bin\playwright.cmd test --config compat/playwright.config.cjs
```

该配置直接运行原仓库的浏览器测试文件。Mock 的外部模型和商品数据是测试数据。接入真实模式后，Python 调用实际模型与 IKEA 商品接口。

## 商品市场与尺寸

购物清单使用中国内地宜家的实际人民币价格及购买链接。系统打开旧项目时归档原市场的清单和关联商品效果图，保留房间、对话和灵感图。已有数额的预算需要重新确认人民币金额。房间尺寸按厘米存储，工作台选择米或厘米显示，并把旧项目中的英尺换算为公制。

原仓库的历史浏览器用例包含加拿大商品链接断言。该断言与当前内地市场不同，验收当前市场时使用内地链接和人民币预算。
