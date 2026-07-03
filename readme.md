# Mem0 MCP Server — TRAE 接入指南（stdio 模式）

## 架构概览

```
TRAE IDE
  ├── Skill (mem0-mcp.skill)    → 告诉 AI 何时存/查记忆
  └── MCP 配置 (stdio)          → TRAE 自动启动/停止 Docker 容器
        │
        ▼ stdin/stdout (MCP 协议)
  ┌─────────────────────────┐
  │  Docker 容器: mem0-mcp   │
  │  ├── Mem0 SDK            │
  │  ├── ChromaDB (向量存储)  │
  │  └── LLM (记忆提取/去重)  │
  └─────────────────────────┘
```

## 第一步：构建镜像（已完成）

```bash
cd mem0-mcp
docker build -t mem0-mcp .
```

## 第二步：在 TRAE 中配置 MCP

在 TRAE 的 MCP 设置中添加以下配置：

```json
{
  "mcpServers": {
    "mem0": {
      "command": "docker",
      "args": [
        "run", "--rm", "-i",
        "-v", "mem0-mcp_mem0_data:/app/data",
        "--env-file", "/Users/pupu/Documents/trae_projects/production/mem0-mcp/.env",
        "mem0-mcp"
      ]
    }
  }
}
```

**关键说明**：
- `--rm -i`：容器用完自动清理，stdin 保持连接
- `-v mem0-mcp_mem0_data:/app/data`：ChromaDB 数据持久化到 Docker volume，容器销毁后记忆不丢失
- `--env-file`：直接读取 `.env` 中的所有配置，无需手动填 env 字段

## 第三步：安装 Skill

在 TRAE 的 Skills 管理界面中，上传 `mem0-mcp.skill` 文件。

## 当前 LLM 配置

| 组件 | 提供商 | 模型 | 端点 |
|------|--------|------|------|
| LLM | openai | deepseek-v4-pro | im.rainplay.cn:25771 |
| Embedding | openai | BAAI/bge-m3 | api.siliconflow.cn |

修改 LLM 配置：编辑 `.env` 文件即可，无需重启任何服务。

## 验证是否正常工作

在 TRAE 中测试：
1. 说"我叫张三，我喜欢用 React 和 TypeScript"
2. 问"我叫什么名字？" → TRAE 应该通过 MCP 搜索记忆并回答"张三"
3. 说"记住：这个项目的 API 端口是 3000"
4. 新开一个对话，问"这个项目的 API 端口是多少？" → 应该能跨会话记住

## 故障排查

```bash
# 查看容器日志
docker logs mem0-mcp

# 手动测试 stdio 模式
docker run --rm -i -v mem0-mcp_mem0_data:/app/data --env-file .env mem0-mcp

# 查看镜像
docker images | grep mem0-mcp

# 查看持久化数据
docker volume inspect mem0-mcp_mem0_data
```
