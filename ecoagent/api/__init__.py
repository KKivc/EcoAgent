"""FastAPI 后端 — REST API。

包含以下模块：

- ``main`` — FastAPI 应用入口 + 生命周期 + CORS + 健康检查
- ``deps`` — FastAPI Depends 依赖注入函数集
- ``routes`` — API 路由模块聚合（/chat, /trace, /metrics, /kb, /settings）
- ``schemas`` — Pydantic v2 请求/响应模型
"""
