FROM python:3.12-slim

WORKDIR /app

# 安装系统依赖
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    && rm -rf /var/lib/apt/lists/*

# 安装 Python 依赖
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 复制源码
COPY mcp_server.py .

# 创建数据目录（ChromaDB 持久化）
RUN mkdir -p /app/data/chroma_db

# 默认 stdio 模式
ENTRYPOINT ["python", "mcp_server.py"]