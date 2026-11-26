# 扩展配置

## 真实模型和商品目录

服务默认运行离线 Mock，产物使用原照片与固定测试商品。需要真实设计、评审和出图时，在启动 Python 服务的终端配置环境变量。

```powershell
$env:ROOM_AI_MODE = "live"
# 在终端环境或密钥管理器中设置 OPENAI_API_KEY
# 兼容 Responses 的网关可设置 OPENAI_BASE_URL，例如 https://api.openai.com/v1
```

模型可通过 ROOMIE_MODEL_ORCHESTRATOR、ROOMIE_MODEL_VISION、ROOMIE_MODEL_FAST、ROOMIE_MODEL_RENDER 和 ROOMIE_MODEL_RENDER_FALLBACK 覆盖。真实模式会将房间照片和设计需求交给所配置的模型服务。生成效果图和 embedding 可能产生费用。

## MCP 商品目录

安装 `backend/requirements-extras.txt`，设置 `ROOM_AI_CATALOG_TRANSPORT=mcp`，再启动真实模式。商品搜索会通过 MCP stdio 客户端调用 Python 目录服务器。预算和项目状态仍由应用处理。

在 backend 目录运行 `python -m room_ai.mcp_catalog` 可供其他 MCP 客户端连接。服务只暴露 `search_ikea`。

## 设计知识检索

知识库包含项目自编的六条中英文设计笔记。启用后，生成设计方向工具用房间摘要与改造需求做向量查询，并把有出处的建议存到设计方向。向量库未配置、查询超时或结果不足时，现有生成流程可继续运行。清单商品仍来自目录。

1. 准备带 pgvector 扩展的 PostgreSQL，安装 `backend/requirements-extras.txt`。
2. 设置 `ROOM_AI_KNOWLEDGE_DSN` 和 `OPENAI_API_KEY`。
3. 在 backend 目录运行 `python -m room_ai.knowledge`，首次执行会建立表并索引两种语言的资料。
4. 运行 `python -m room_ai.eval_knowledge` 得到逐条结果、Recall@4、MRR@4 和平均检索耗时。

## Docker Compose

在项目根目录运行 `docker compose -f deploy/compose.yaml up --build`。前端监听本机 3000，API 在容器网络内由前端转发，项目存储使用命名卷。可用 `--profile knowledge` 同时启动 pgvector。启用该 profile 后，设置 `ROOM_AI_KNOWLEDGE_DSN` 指向 Compose 服务 `knowledge`，然后通过 `docker compose -f deploy/compose.yaml exec api python -m room_ai.knowledge` 建库。默认开发数据库账号为 room_ai，密码可用 `ROOM_AI_POSTGRES_PASSWORD` 覆盖。

## 执行语义

应用在一个 Python 进程内运行。同一项目同时执行一个 run。用户回答会创建下一轮 run 并从持久化项目读取上下文。服务重启后，未完成的 run 标记为失败，已保存产物可继续复用。进程重启不会自动重放付费图像调用。

匿名会话用于本机开发。项目名称、方案、原照片、用户消息和审批由本地文件存储。项目的 UI 文案可切换语言，保存过的用户文本和设计产物保留原语言，商品名称和币种遵循 中国内地宜家 目录。
