# Room AI Studio

Room AI 根据房间照片和设计需求生成室内改造方案、效果图、人民币购物清单和执行计划。工作台支持简体中文和英文，商品目录面向中国内地宜家，房间尺寸以公制显示。

Room AI is a bilingual room-makeover studio built with Next.js, FastAPI, and LangGraph. It turns room photos and a budget into design concepts, visual previews, a shopping list, and a practical checklist.

## 快速开始

默认使用 Mock 模式，可体验项目创建、照片上传、设计确认、效果图对比和任务勾选。Mock 使用示例商品和图片，运行无需 API 密钥。

### Docker Compose

```bash
docker compose -f deploy/compose.yaml up --build
```

打开[本地工作台](http://127.0.0.1:3000/)。

### 本地开发（Windows PowerShell）

在仓库根目录安装依赖。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
npm --prefix frontend ci
```

在两个终端分别启动后端和前端。

```powershell
.\.venv\Scripts\python.exe -m uvicorn room_ai.api:app_factory --factory --app-dir backend --host 127.0.0.1
```

```powershell
npm --prefix frontend run dev
```

本地启动后可访问[工作台](http://127.0.0.1:3000/)和 [FastAPI 文档](http://127.0.0.1:8000/docs)。

## 架构和实现

- **交互与进度** — Next.js / React / TypeScript 工作台通过 REST 读写项目，用 SSE 接收结构化运行事件。
- **Agent 编排** — Python / FastAPI / LangGraph 负责模型决策、工具调用、人工确认与目标检查。
- **选品和校验** — 商品数据来自中国内地宜家。后端校验商品 ID、预算、尺寸和搭配限制。
- **可选扩展** — pgvector 提供设计笔记检索，FastMCP 提供商品搜索入口，检索脚本报告 Recall@4、MRR@4 和平均耗时。
- **持久化** — 项目、消息、审批和图片保存在本地文件中，运行事件以 JSONL 格式保存。

查阅[架构](docs/architecture.md)和[真实模型、RAG、MCP、评测配置](docs/usage.md)。在本地启用真实模型时，将 [`.env.example`](.env.example) 复制为 `.env.local`，并填写模型配置。示例中的 API 密钥字段为空。

## 验证

```powershell
cd backend
..\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

端到端场景位于 [frontend/tests/studio.mjs](frontend/tests/studio.mjs)，可连接使用独立数据目录的 Mock 实例。运行前在 frontend 安装 Playwright 并准备 Chrome。

## 项目来源

[Roomie AI](https://github.com/viviannnl/roomie-ai) 为本项目的产品流程提供了参考。此仓库使用独立的 Next.js 工作台和 Python 实现。
