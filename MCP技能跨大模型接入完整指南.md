# MCP 技能跨大模型接入完整指南

> **版本**：v1.0.0  
> **更新日期**：2026-08-06  
> **适用对象**：已开发 MCP 技能、希望将技能接入多个大模型平台的开发者

---

## 目录

- [1. 概述](#1-概述)
- [2. 前置准备](#2-前置准备)
- [3. 通用基础改造：Stdio → SSE 模式](#3-通用基础改造stdio--sse-模式)
- [4. ChatGPT 接入教程](#4-chatgpt-接入教程)
- [5. 通义千问接入教程](#5-通义千问接入教程)
- [6. 豆包接入教程](#6-豆包接入教程)
- [7. 其他模型通用接入方案](#7-其他模型通用接入方案)
- [8. 完整实操示例](#8-完整实操示例)
- [9. 常见问题与故障排查](#9-常见问题与故障排查)
- [10. 最佳实践与安全建议](#10-最佳实践与安全建议)
- [附录 A：各平台支持状态汇总](#附录-a各平台支持状态汇总)
- [附录 B：MCP 协议快速参考](#附录-bmcp-协议快速参考)

---

## 1. 概述

### 1.1 什么是 MCP

**MCP（Model Context Protocol）** 是由 Anthropic 提出的开放协议，用于标准化大模型与外部工具/数据源之间的交互方式。它定义了一套统一的工具描述、调用和结果返回规范，使得开发者只需实现一次技能逻辑，即可在多个支持 MCP 的大模型平台上使用。

### 1.2 为什么需要跨模型接入

你基于 Claude Code 开发的 MCP 技能，本质上是一个**标准 MCP Server**。MCP 协议的设计目标就是「一次开发，处处接入」——技能的核心逻辑无需修改，只需调整传输方式和平台配置，即可在 ChatGPT、通义千问、豆包等主流大模型上使用。

### 1.3 核心原理

```
┌─────────────┐     HTTP/SSE      ┌─────────────┐     MCP 协议     ┌─────────────┐
│  大模型平台  │ ◄──────────────► │  MCP Server │ ◄──────────────► │  你的技能逻辑 │
│ (ChatGPT等) │                   │  (SSE模式)  │                   │  (业务代码)  │
└─────────────┘                   └─────────────┘                   └─────────────┘
```

- **Claude Code 场景**：使用 `stdio`（进程标准输入输出）通信，仅支持本地调用
- **云端大模型场景**：必须使用 `SSE（Server-Sent Events）` 基于 HTTP 长连接通信，支持公网访问

---

## 2. 前置准备

### 2.1 环境要求

| 项目 | 最低要求 | 推荐配置 |
|------|---------|---------|
| Python | 3.10+ | 3.12+ |
| Node.js | 18+ | 20 LTS+ |
| MCP SDK | 1.0.0+ | 最新稳定版 |
| 公网服务器 | 1核2G | 2核4G |
| HTTPS 证书 | 必须 | 自动续期 |

### 2.2 现有技能检查

在开始改造前，请确认你的技能满足以下条件：

```bash
# 1. 确认你的 MCP Server 可以正常启动（stdio 模式）
# 替换为你实际的启动命令
python your_skill.py

# 2. 确认工具列表可以正常输出
# 使用 MCP Inspector 工具验证
npx @modelcontextprotocol/inspector python your_skill.py
```

如果你的技能在 Claude Code 中可以正常使用，说明核心逻辑没有问题，只需进行传输层改造。

### 2.3 公网部署准备

云端大模型需要通过公网访问你的 MCP 服务，你需要准备：

- **公网服务器**（阿里云/腾讯云/AWS 等任意云服务商）
- **域名**（可选，IP 直连也可，但建议使用域名 + HTTPS）
- **HTTPS 证书**（大部分平台要求 HTTPS，不支持 HTTP）
- **开放端口**（如 9000 端口，需在防火墙/安全组中放行）

> **快速测试方案**：开发阶段可使用 `ngrok`、`cloudflared` 等工具将本地服务临时暴露到公网，无需购买服务器。

---

## 3. 通用基础改造：Stdio → SSE 模式

这是所有云端大模型接入的**通用前置步骤**。Claude Code 默认使用 `stdio` 模式，而云端大模型必须使用 `SSE` 模式。

### 3.1 为什么需要转换

| 特性 | Stdio 模式 | SSE 模式 |
|------|-----------|---------|
| 通信方式 | 进程标准输入输出 | HTTP 长连接 |
| 使用场景 | 本地 IDE（Claude Code） | 云端大模型平台 |
| 网络要求 | 无需网络 | 需要公网可访问 |
| 鉴权方式 | 进程隔离 | API Key / OAuth |
| 多用户 | 单用户 | 支持多用户并发 |

### 3.2 Python 版改造（FastMCP）

如果你的技能使用 Python + FastMCP 开发，改造非常简单，只需修改启动方式。

#### 步骤 1：确认依赖

创建或更新 `requirements.txt`：

```txt
mcp[fastmcp]>=1.0.0
uvicorn>=0.30.0
```

安装依赖：

```bash
pip install -r requirements.txt
```

#### 步骤 2：修改启动代码

找到你现有的 MCP Server 入口文件（通常是 `server.py` 或 `main.py`），将启动部分替换为 SSE 模式：

```python
from mcp.server.fastmcp import FastMCP

# 初始化 MCP 服务（你的原有代码，无需修改）
mcp = FastMCP("your-skill-name")

# ============================
# 你的工具逻辑（原有代码不变）
# ============================
@mcp.tool()
def your_tool_name(param1: str, param2: int = 0) -> dict:
    """
    工具的功能描述（会被模型读取，建议写清晰）
    
    Args:
        param1: 参数1的说明
        param2: 参数2的说明，默认值为0
    
    Returns:
        包含结果的字典
    """
    # 你的业务逻辑...
    return {"result": "success", "data": {...}}


# ============================
# SSE 模式启动（新增/替换）
# ============================
if __name__ == "__main__":
    mcp.run(
        transport="sse",    # 关键：使用 SSE 传输模式
        host="0.0.0.0",     # 监听所有网络接口
        port=9000,          # 监听端口，可自定义
        # 可选：开启 API Key 鉴权（生产环境强烈建议开启）
        # api_key="your-secret-api-key-here"
    )
```

> **注意**：如果你的原有代码使用的是 `mcp.run()` 或 `mcp.run(transport="stdio")`，只需将 `transport` 参数改为 `"sse"` 并添加 `host`、`port` 参数即可。

#### 步骤 3：启动服务

```bash
# 启动 SSE 模式 MCP 服务
python server.py
```

正常启动后，你会看到类似输出：

```
INFO:     Started server process [12345]
INFO:     Waiting for application startup.
INFO:     Application startup complete.
INFO:     Uvicorn running on http://0.0.0.0:9000 (Press CTRL+C to quit)
```

### 3.3 Node.js 版改造

如果你的技能使用 Node.js 开发，按以下步骤改造：

#### 步骤 1：确认依赖

```bash
npm install @modelcontextprotocol/sdk express
```

#### 步骤 2：修改启动代码

```javascript
import { Server } from '@modelcontextprotocol/sdk/server/index.js';
import { SSEServerTransport } from '@modelcontextprotocol/sdk/server/sse.js';
import express from 'express';

// 初始化 MCP 服务（你的原有代码）
const server = new Server(
  { name: "your-skill-name", version: "1.0.0" },
  { capabilities: { tools: {} } }
);

// ============================
// 你的工具逻辑（原有代码不变）
// ============================
server.setRequestHandler("tools/list", async () => ({
  tools: [{
    name: "your_tool_name",
    description: "工具的功能描述",
    inputSchema: {
      type: "object",
      properties: {
        param1: { type: "string", description: "参数1的说明" },
        param2: { type: "number", description: "参数2的说明", default: 0 }
      },
      required: ["param1"]
    }
  }]
}));

server.setRequestHandler("tools/call", async (request) => {
  if (request.name === "your_tool_name") {
    const { param1, param2 = 0 } = request.arguments;
    // 你的业务逻辑...
    return {
      content: [{ type: "text", text: JSON.stringify({ result: "success" }) }]
    };
  }
});

// ============================
// SSE 模式启动（新增/替换）
// ============================
async function startServer() {
  const app = express();
  
  // SSE 传输层
  const transport = new SSEServerTransport('/sse', app);
  
  // 连接 MCP 服务
  await server.connect(transport);
  
  // 启动 HTTP 服务
  app.listen(9000, "0.0.0.0", () => {
    console.log("MCP SSE server running on http://0.0.0.0:9000/sse");
  });
}

startServer().catch(console.error);
```

#### 步骤 3：启动服务

```bash
node index.js
```

### 3.4 本地验证

启动服务后，先在本地验证 SSE 服务是否正常工作：

```bash
# 测试 SSE 端点是否可访问
curl -N http://localhost:9000/sse
```

如果返回 SSE 数据流（以 `data:` 开头的行），说明服务正常。

也可以使用 MCP Inspector 进行可视化验证：

```bash
# 使用 MCP Inspector 连接 SSE 服务
npx @modelcontextprotocol/inspector http://localhost:9000/sse
```

### 3.5 公网暴露方案

#### 方案 A：ngrok（快速测试，推荐开发阶段使用）

```bash
# 安装 ngrok（如已安装可跳过）
# macOS: brew install ngrok
# Linux: 从 https://ngrok.com/download 下载

# 将本地 9000 端口暴露到公网
ngrok http 9000
```

执行后，你会得到一个公网 URL，例如：

```
Forwarding  https://abc123-def456.ngrok.io -> http://localhost:9000
```

对应的 MCP SSE 地址为：

```
https://abc123-def456.ngrok.io/sse
```

> **注意**：ngrok 免费版地址会变化，且有流量限制，仅适合开发测试。

#### 方案 B：cloudflared（免费，无需注册）

```bash
# 安装 cloudflared
# macOS: brew install cloudflared
# Linux: 从 https://github.com/cloudflare/cloudflared/releases 下载

# 快速隧道
cloudflared tunnel --url http://localhost:9000
```

#### 方案 C：云服务器 + Nginx（生产环境推荐）

1. 将代码部署到云服务器
2. 配置 Nginx 反向代理 + HTTPS

Nginx 配置示例：

```nginx
server {
    listen 443 ssl http2;
    server_name mcp.yourdomain.com;

    # SSL 证书路径
    ssl_certificate /path/to/cert.pem;
    ssl_certificate_key /path/to/key.pem;

    # SSE 相关配置
    location /sse {
        proxy_pass http://127.0.0.1:9000/sse;
        proxy_http_version 1.1;
        proxy_set_header Connection "";
        proxy_buffering off;
        proxy_cache off;
        chunked_transfer_encoding off;
        
        # 超时设置（SSE 长连接需要较长超时）
        proxy_read_timeout 86400s;
        proxy_send_timeout 86400s;
        
        # CORS 跨域（如需）
        add_header Access-Control-Allow-Origin * always;
        add_header Access-Control-Allow-Methods "GET, POST, OPTIONS" always;
        add_header Access-Control-Allow-Headers "Content-Type, x-api-key" always;
        
        if ($request_method = OPTIONS) {
            return 204;
        }
    }
}
```

---

## 4. ChatGPT 接入教程

### 4.1 支持版本说明

| ChatGPT 版本 | MCP 支持状态 | 接入方式 |
|-------------|-------------|---------|
| ChatGPT Enterprise | ✅ 完整支持 | 自定义连接器 |
| ChatGPT Business | ✅ 完整支持 | 自定义连接器 |
| ChatGPT Edu | ✅ 完整支持 | 自定义连接器 |
| ChatGPT Plus / Pro | ⚠️ 部分支持 | 仅深度研究模式 |
| ChatGPT Free | ❌ 不支持 | - |

### 4.2 接入步骤

#### 步骤 1：进入连接器设置

1. 登录 [ChatGPT 网页端](https://chat.openai.com)
2. 点击左下角头像 → **设置（Settings）**
3. 左侧菜单选择 **连接器（Connectors）**
4. 点击 **添加自定义连接器（Add custom connector）**

#### 步骤 2：配置 MCP 服务

填写以下信息：

| 字段 | 填写内容 | 示例 |
|------|---------|------|
| 连接器名称 | 你的技能名称 | `Code Statistics` |
| MCP SSE URL | 你的公网 SSE 地址 | `https://mcp.yourdomain.com/sse` |
| 描述（可选） | 技能功能简介 | `统计代码行数的工具` |

如果你的 MCP 服务开启了 API Key 鉴权：

1. 点击 **添加请求头（Add header）**
2. Header 名称：`x-api-key`
3. Header 值：你的 API Key

#### 步骤 3：验证连接

1. 点击 **验证连接（Verify connection）**
2. 系统会自动连接你的 MCP 服务并拉取工具列表
3. 验证成功后，点击 **保存（Save）**

#### 步骤 4：启用连接器

1. 回到连接器列表，找到你刚添加的连接器
2. 打开开关启用它
3. 开始新对话，模型即可自动调用你的技能

### 4.3 专属适配要点

1. **工具描述长度**：建议控制在 200 字符以内，过长会被截断导致识别率下降
2. **参数 Schema**：严格遵循 JSON Schema Draft 7 规范，不支持 `oneOf`、`anyOf` 等复杂语法
3. **返回结果大小**：单次工具返回结果建议控制在 4000 字符以内，超出部分会被忽略
4. **工具命名**：使用英文小写 + 下划线命名（如 `count_code_lines`），识别率最高
5. **深度研究模式**：Plus/Pro 用户需手动切换到「深度研究」模式才能使用自定义连接器

### 4.4 验证方法

在 ChatGPT 中输入测试指令：

```
请调用 [你的连接器名称] 的 [工具名] 工具，测试一下是否正常工作
```

如果模型成功调用工具并返回结果，说明接入成功。

---

## 5. 通义千问接入教程

### 5.1 支持版本说明

| 平台 | MCP 支持状态 | 说明 |
|------|-------------|------|
| 阿里云百炼平台 | ✅ 原生支持 | 开发者/企业级平台 |
| 通义千问个人网页版 | ❌ 不支持 | 暂不开放自定义 MCP |
| 通义千问 APP | ❌ 不支持 | - |
| Qwen 开源模型 | ✅ 支持 | 通过 Function Calling 适配 |

> 通义千问的 MCP 能力通过**阿里云百炼平台**提供，支持 Qwen3.5/3.6/3.7 全系列模型。

### 5.2 控制台可视化接入（零代码）

#### 步骤 1：登录百炼控制台

1. 访问 [阿里云百炼控制台](https://bailian.console.aliyun.com/)
2. 使用阿里云账号登录
3. 确保已开通百炼服务（免费开通）

#### 步骤 2：创建智能体应用

1. 左侧菜单选择 **应用开发** → **智能体**
2. 点击 **创建应用**
3. 填写应用名称和描述
4. 选择基础模型（推荐 `qwen3.7-max`，工具调用能力最优）
5. 点击 **创建**

#### 步骤 3：添加 MCP Server

1. 进入应用编辑页面
2. 左侧菜单选择 **插件 / MCP**
3. 点击 **添加 MCP Server**
4. 选择 **自定义 MCP**
5. 填写配置信息：

| 字段 | 填写内容 |
|------|---------|
| 名称 | 你的技能名称 |
| SSE 地址 | 你的公网 SSE 地址（如 `https://mcp.yourdomain.com/sse`） |
| 请求头（可选） | 如需鉴权，添加 `x-api-key: 你的密钥` |

6. 点击 **验证连接**
7. 验证通过后，工具列表会自动同步
8. 点击 **保存**

#### 步骤 4：发布与使用

1. 点击右上角 **发布**
2. 发布成功后，可通过以下方式使用：
   - **预览页面**：控制台提供的在线对话页面
   - **API 调用**：通过百炼 API 集成到你的系统
   - **嵌入网页**：获取嵌入代码，集成到你的网站

### 5.3 API 代码调用

如果你希望通过 API 方式调用（集成到自有系统），可以使用百炼兼容 OpenAI 格式的接口：

```python
from openai import OpenAI

# 初始化客户端（百炼兼容 OpenAI 格式）
client = OpenAI(
    api_key="你的百炼API Key",  # 在百炼控制台 → API Key 管理中获取
    base_url="https://dashscope.aliyuncs.com/compatible-mode/v1"
)

# 方式一：在请求中直接指定 MCP 工具
response = client.chat.completions.create(
    model="qwen3.7-max",
    messages=[
        {"role": "user", "content": "统计一下 /app 目录下的 Python 代码行数"}
    ],
    tools=[{
        "type": "mcp",
        "mcp": {
            "url": "https://mcp.yourdomain.com/sse",
            "headers": {"x-api-key": "你的密钥"}  # 可选
        }
    }],
    auto_tool_calls=True  # 自动执行工具调用
)

print(response.choices[0].message.content)
```

```bash
# 也可以使用 curl 直接调用
curl -X POST "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions" \
  -H "Authorization: Bearer 你的API Key" \
  -H "Content-Type: application/json" \
  -d '{
    "model": "qwen3.7-max",
    "messages": [{"role": "user", "content": "统计代码行数"}],
    "tools": [{"type": "mcp", "mcp": {"url": "https://mcp.yourdomain.com/sse"}}],
    "auto_tool_calls": true
  }'
```

### 5.4 专属适配要点

1. **CORS 跨域**：百炼平台要求 MCP 服务支持跨域，确保你的服务返回正确的 CORS 响应头
2. **中文优化**：通义千问对中文指令理解更精准，工具描述和参数说明建议使用中文
3. **数量限制**：单个智能体最多同时添加 5 个 MCP Server，超出需分批配置
4. **超时设置**：单次工具调用超时时间为 60 秒，超时会被强制中断
5. **HTTPS 要求**：必须使用 HTTPS，不支持 HTTP 地址

---

## 6. 豆包接入教程

### 6.1 支持版本说明

| 平台 | MCP 支持状态 | 说明 |
|------|-------------|------|
| 火山引擎方舟（企业级） | ✅ 原生支持 | 官方 MCP Servers 服务 |
| 豆包个人网页版 | ❌ 不支持 | 暂不开放自定义 MCP |
| 豆包 APP | ❌ 不支持 | - |
| Trae IDE | ✅ 支持 | 可直接配置 MCP 服务 |

> 豆包的 MCP 能力通过**火山引擎方舟平台**提供，对接豆包全系列模型。

### 6.2 火山方舟接入步骤

#### 步骤 1：登录火山方舟控制台

1. 访问 [火山引擎方舟控制台](https://console.volcengine.com/ark/)
2. 使用火山引擎账号登录
3. 确保已开通方舟服务

#### 步骤 2：添加自定义 MCP 服务

1. 左侧菜单选择 **MCP Servers**
2. 点击 **添加自定义服务**
3. 选择 **SSE 远程服务**
4. 填写配置信息：

| 字段 | 填写内容 |
|------|---------|
| 服务名称 | 你的技能名称（英文） |
| 显示名称 | 展示给用户的名称（中文） |
| SSE 地址 | 你的公网 SSE 地址 |
| 鉴权方式 | 无 / API Key（根据你的服务配置选择） |
| 请求头 | 如需鉴权，添加 Header 名称和值 |

5. 点击 **验证连接**
6. 验证成功后，系统会自动拉取工具列表
7. 点击 **保存**

#### 步骤 3：创建智能体应用

1. 左侧菜单选择 **应用管理** → **智能体**
2. 点击 **创建应用**
3. 填写应用名称和描述
4. 选择基础模型（推荐 `Doubao-Seed-1.6` 或 `Doubao-Pro`）
5. 在 **工具配置** 中，勾选你刚添加的 MCP 服务
6. 配置系统提示词（可选）
7. 点击 **保存并发布**

#### 步骤 4：测试与使用

1. 进入应用详情页
2. 点击 **预览** 打开对话页面
3. 输入测试指令，验证技能是否正常调用

### 6.3 API 调用示例

```python
from openai import OpenAI

# 初始化客户端
client = OpenAI(
    api_key="你的火山方舟API Key",  # 在控制台 → API Key 管理中获取
    base_url="https://ark.cn-beijing.volces.com/api/v3"
)

# 调用模型（使用 Function Calling 格式）
response = client.chat.completions.create(
    model="你的模型端点ID",  # 如：ep-20240806xxxxx
    messages=[
        {"role": "user", "content": "帮我统计项目代码行数"}
    ],
    tools=[{
        "type": "function",
        "function": {
            "name": "count_code_lines",
            "description": "统计指定目录下代码文件的行数信息",
            "parameters": {
                "type": "object",
                "properties": {
                    "dir_path": {
                        "type": "string",
                        "description": "要统计的目录绝对路径"
                    },
                    "suffix": {
                        "type": "string",
                        "description": "代码文件后缀，默认.py",
                        "default": ".py"
                    }
                },
                "required": ["dir_path"]
            }
        }
    }],
    tool_choice="auto"
)

print(response.choices[0].message.content)
```

### 6.4 专属适配要点

1. **中文优先**：豆包模型对中文指令理解更精准，工具描述、参数说明建议全部使用中文
2. **端点 ID**：API 调用时使用的是「模型端点 ID」（`ep-` 开头），不是模型名称
3. **Trae IDE 集成**：如果你在 Trae IDE 中使用豆包，可直接在 IDE 的 MCP 配置中添加 SSE 地址，与 Claude Code 配置方式一致
4. **公共广场**：火山方舟支持将 MCP 服务发布到公共广场，供其他开发者使用

---

## 7. 其他模型通用接入方案

对于没有原生 MCP 支持的模型（如部分开源模型、小众平台），可以通过以下两种方案实现接入。

### 7.1 MCP 适配网关方案

#### 原理

在大模型和你的 MCP 服务之间增加一层适配网关，自动完成协议转换：

```
┌─────────────┐    Function Calling    ┌─────────────┐    MCP 协议    ┌─────────────┐
│  任意大模型   │ ◄──────────────────► │  MCP 适配网关 │ ◄───────────► │  MCP Server │
│ (无原生MCP)  │                        │  (协议转换)   │               │  (你的技能)  │
└─────────────┘                        └─────────────┘               └─────────────┘
```

1. 网关从 MCP Server 拉取工具列表，转换为模型的 Function Calling Schema
2. 模型输出工具调用指令，网关转发给 MCP Server 执行
3. 网关将执行结果转换为模型要求的格式，返回给模型

#### 现成开源方案

| 项目 | 语言 | 特点 |
|------|------|------|
| [OpenMCP](https://github.com/openmcp/openmcp) | Go | 轻量、高性能、支持多模型 |
| [MCP Gateway](https://github.com/mcp-gateway/mcp-gateway) | TypeScript | 功能丰富、支持插件 |
| [LiteLLM + MCP](https://github.com/BerriAI/litellm) | Python | 兼容 100+ 模型 |

#### 快速搭建（Python 简易版）

如果你只需要简单的适配，可以自己实现一个轻量网关：

```python
import json
import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

app = FastAPI()

# MCP 服务配置
MCP_SERVER_URL = "https://mcp.yourdomain.com/sse"
MCP_API_KEY = "你的密钥"  # 可选

# 缓存工具列表
_tools_cache = None

async def get_mcp_tools():
    """从 MCP Server 获取工具列表并转换为 OpenAI Function Calling 格式"""
    global _tools_cache
    if _tools_cache is not None:
        return _tools_cache
    
    # 连接 MCP SSE，获取工具列表
    # 实际实现需要处理 SSE 协议握手和消息解析
    # 此处为简化示例
    async with httpx.AsyncClient() as client:
        # 发送 tools/list 请求
        response = await client.post(
            MCP_SERVER_URL.replace("/sse", "/messages"),
            headers={"x-api-key": MCP_API_KEY} if MCP_API_KEY else {},
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/list",
                "params": {}
            }
        )
        result = response.json()
        mcp_tools = result.get("result", {}).get("tools", [])
    
    # 转换为 OpenAI Function Calling 格式
    openai_tools = []
    for tool in mcp_tools:
        openai_tools.append({
            "type": "function",
            "function": {
                "name": tool["name"],
                "description": tool.get("description", ""),
                "parameters": tool.get("inputSchema", {})
            }
        })
    
    _tools_cache = openai_tools
    return openai_tools


@app.post("/v1/chat/completions")
async def chat_completions(request: Request):
    """兼容 OpenAI 格式的聊天接口，自动处理工具调用"""
    body = await request.json()
    messages = body.get("messages", [])
    model = body.get("model", "default-model")
    
    # 获取工具列表
    tools = await get_mcp_tools()
    
    # 调用上游模型（此处替换为你实际使用的模型 API）
    async with httpx.AsyncClient() as client:
        response = await client.post(
            "https://api.xxx.com/v1/chat/completions",  # 上游模型 API 地址
            headers={"Authorization": "Bearer 上游API Key"},
            json={
                "model": model,
                "messages": messages,
                "tools": tools,
                "tool_choice": "auto"
            }
        )
        result = response.json()
    
    # 检查是否需要执行工具调用
    message = result["choices"][0]["message"]
    if message.get("tool_calls"):
        tool_results = []
        for tool_call in message["tool_calls"]:
            # 调用 MCP 工具
            tool_name = tool_call["function"]["name"]
            tool_args = json.loads(tool_call["function"]["arguments"])
            
            async with httpx.AsyncClient() as client:
                mcp_response = await client.post(
                    MCP_SERVER_URL.replace("/sse", "/messages"),
                    headers={"x-api-key": MCP_API_KEY} if MCP_API_KEY else {},
                    json={
                        "jsonrpc": "2.0",
                        "id": tool_call["id"],
                        "method": "tools/call",
                        "params": {"name": tool_name, "arguments": tool_args}
                    }
                )
                mcp_result = mcp_response.json()
            
            # 收集工具结果
            tool_results.append({
                "role": "tool",
                "tool_call_id": tool_call["id"],
                "name": tool_name,
                "content": json.dumps(mcp_result.get("result", {}))
            })
        
        # 将工具结果加入上下文，再次调用模型
        messages.append(message)
        messages.extend(tool_results)
        
        async with httpx.AsyncClient() as client:
            final_response = await client.post(
                "https://api.xxx.com/v1/chat/completions",
                headers={"Authorization": "Bearer 上游API Key"},
                json={
                    "model": model,
                    "messages": messages
                }
            )
            result = final_response.json()
    
    return JSONResponse(content=result)
```

> **注意**：以上为简化示例，实际使用时需要完整处理 SSE 协议、会话管理、错误处理等。建议使用成熟的开源网关方案。

### 7.2 关键词触发降级方案

如果目标模型连 Function Calling 能力都不支持，或者你需要**100% 可控的触发**（不依赖模型自主判断），可以使用关键词触发方案。

#### 方案 A：前置关键词拦截（最稳定）

在对话输入层增加关键词匹配模块，用户输入命中关键词时直接调用技能：

```python
import re
import httpx

# 定义触发关键词和对应工具的映射
TRIGGER_MAP = {
    r"^代码统计\s+(.+)$": "count_code_lines",
    r"^/count\s+(.+)$": "count_code_lines",
    # 添加更多触发规则...
}

async def process_user_input(user_input: str) -> dict:
    """
    处理用户输入，检查是否命中技能触发关键词
    
    Returns:
        {"triggered": True, "tool_name": "...", "result": {...}}
        或 {"triggered": False}
    """
    for pattern, tool_name in TRIGGER_MAP.items():
        match = re.match(pattern, user_input.strip())
        if match:
            # 提取参数
            param_value = match.group(1)
            
            # 调用 MCP 工具
            result = await call_mcp_tool(tool_name, {"param": param_value})
            
            return {
                "triggered": True,
                "tool_name": tool_name,
                "result": result
            }
    
    return {"triggered": False}


async def call_mcp_tool(tool_name: str, arguments: dict) -> dict:
    """调用 MCP 工具"""
    async with httpx.AsyncClient() as client:
        response = await client.post(
            "https://mcp.yourdomain.com/messages",
            headers={"x-api-key": "你的密钥"},
            json={
                "jsonrpc": "2.0",
                "id": "1",
                "method": "tools/call",
                "params": {"name": tool_name, "arguments": arguments}
            }
        )
        return response.json().get("result", {})
```

**使用流程**：

```
用户输入 → 关键词检测 → 命中？→ 是 → 调用 MCP 技能 → 结果 + 用户输入 → 大模型 → 回复
                              ↓
                             否 → 直接传给大模型 → 回复
```

**优点**：
- 100% 触发可控，不依赖模型能力
- 实现简单，改造成本极低
- 响应速度快，无需模型判断

**缺点**：
- 仅支持单轮简单调用
- 复杂多步任务需要自行处理上下文
- 交互不够自然

#### 方案 B：提示词约定 + 输出标记解析

通过系统提示词约束模型行为，让模型在需要时输出固定格式的标记：

**系统提示词示例**：

```
你是一个智能助手，拥有以下特殊能力：

当用户的问题需要使用「代码统计工具」时，请不要直接回答，而是输出以下格式的标记：
【调用工具：count_code_lines | 参数：{"dir_path": "目录路径", "suffix": ".py"}】

使用规则：
1. 只有当用户明确要求统计代码行数时才调用
2. 参数必须是合法的 JSON 格式
3. 调用标记必须单独占一行
4. 调用后等待工具返回结果再继续回答

工具说明：
- count_code_lines：统计指定目录下代码文件的行数信息
  - dir_path（必填）：要统计的目录绝对路径
  - suffix（可选）：代码文件后缀，默认.py
```

然后在对话系统中检测模型输出，命中标记则调用 MCP 工具：

```python
import re
import json

TOOL_CALL_PATTERN = r"【调用工具：(\w+)\s*\|\s*参数：({.+?})】"

def detect_tool_call(response_text: str) -> dict | None:
    """检测模型输出中的工具调用标记"""
    match = re.search(TOOL_CALL_PATTERN, response_text)
    if match:
        tool_name = match.group(1)
        try:
            arguments = json.loads(match.group(2))
            return {"tool_name": tool_name, "arguments": arguments}
        except json.JSONDecodeError:
            return None
    return None
```

**优点**：
- 保留对话自然感
- 支持一定的参数解析
- 适用于任何文本生成模型

**缺点**：
- 依赖模型遵循指令的能力，存在漏触发或误触发
- 需要多轮交互，响应速度较慢

---

## 8. 完整实操示例

下面以一个**代码行数统计技能**为例，完整演示从开发到接入的全流程。

### 8.1 技能介绍

**技能名称**：`code-statistics`  
**功能**：统计指定目录下代码文件的行数信息（总行数、代码行、空行、注释行）  
**包含工具**：`count_code_lines`  
**触发关键词**：`统计代码行数`、`代码统计`、`/count`

### 8.2 完整代码

创建 `server.py`：

```python
from mcp.server.fastmcp import FastMCP
import os

# 初始化 MCP 服务
mcp = FastMCP("code-statistics")


@mcp.tool()
def count_code_lines(dir_path: str, suffix: str = ".py") -> dict:
    """
    统计指定目录下代码文件的行数信息。
    
    统计内容包括：总行数、有效代码行数、空行数、注释行数。
    支持递归遍历子目录。
    
    Args:
        dir_path: 要统计的目录绝对路径
        suffix: 代码文件后缀名，默认为 .py
    
    Returns:
        包含统计结果的字典：
        - total_lines: 总行数
        - code_lines: 有效代码行数
        - empty_lines: 空行数
        - comment_lines: 注释行数
        - file_count: 文件数量
        - file_suffix: 统计的文件后缀
    """
    total_lines = 0
    code_lines = 0
    empty_lines = 0
    comment_lines = 0
    file_count = 0

    # 检查目录是否存在
    if not os.path.isdir(dir_path):
        return {"error": f"目录不存在: {dir_path}"}

    for root, _, files in os.walk(dir_path):
        for file in files:
            if file.endswith(suffix):
                file_count += 1
                file_path = os.path.join(root, file)
                try:
                    with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
                        for line in f:
                            total_lines += 1
                            stripped = line.strip()
                            if not stripped:
                                empty_lines += 1
                            elif stripped.startswith("#"):
                                comment_lines += 1
                            else:
                                code_lines += 1
                except Exception as e:
                    # 跳过无法读取的文件
                    continue

    return {
        "total_lines": total_lines,
        "code_lines": code_lines,
        "empty_lines": empty_lines,
        "comment_lines": comment_lines,
        "file_count": file_count,
        "file_suffix": suffix
    }


# SSE 模式启动
if __name__ == "__main__":
    mcp.run(
        transport="sse",
        host="0.0.0.0",
        port=9000,
        # api_key="your-secret-api-key"  # 生产环境请开启
    )
```

创建 `requirements.txt`：

```txt
mcp[fastmcp]>=1.0.0
uvicorn>=0.30.0
```

### 8.3 部署流程

```bash
# 1. 安装依赖
pip install -r requirements.txt

# 2. 启动服务（本地测试）
python server.py

# 3. 另开一个终端，使用 ngrok 暴露到公网
ngrok http 9000

# 4. 记录 ngrok 给出的公网地址
# 例如：https://abc123.ngrok.io
# 对应的 MCP SSE 地址：https://abc123.ngrok.io/sse
```

### 8.4 各模型触发演示

#### ChatGPT 中触发

**用户输入**：

```
帮我统计一下 /home/user/project/src 目录下的 Python 代码有多少行
```

**模型执行流程**：
1. 识别用户需求，匹配到 `count_code_lines` 工具
2. 自动调用 MCP 工具，传入参数 `dir_path="/home/user/project/src", suffix=".py"`
3. 接收工具返回结果
4. 整理成自然语言回复

**模型输出示例**：

> 已完成代码统计，`/home/user/project/src` 目录下的 Python 文件情况如下：
>
> | 统计项 | 数量 |
> |--------|------|
> | 文件总数 | 42 个 |
> | 总行数 | 3,856 行 |
> | 有效代码 | 2,914 行 |
> | 空行 | 523 行 |
> | 注释 | 419 行 |
>
> 代码注释率约为 10.9%，整体代码结构较为清晰。

#### 通义千问中触发

**用户输入**：

```
用代码统计工具，查一下 D:\work\backend 目录下的 Java 代码行数
```

**模型执行流程**：与 ChatGPT 完全一致，自动识别并调用 MCP 工具。

**模型输出示例**：

> 已为你统计 `D:\work\backend` 目录下的 Java 代码：
>
> - 📁 共扫描 68 个 Java 文件
> - 📝 总行数：8,742 行
> - 💻 有效代码：6,521 行
> - 📭 空行：1,203 行
> - 💡 注释：1,018 行

#### 关键词精准触发

在系统提示词中添加规则：

```
当用户输入包含「代码统计」或以「/count」开头时，必须调用 count_code_lines 工具。
```

用户只需输入：

```
代码统计 /data/project
```

或：

```
/count /data/project .js
```

系统即可精准触发技能调用。

---

## 9. 常见问题与故障排查

### 9.1 连接失败

**症状**：平台提示「无法连接到 MCP 服务」或「连接超时」

**排查步骤**：

```bash
# 1. 检查本地服务是否正常启动
curl -N http://localhost:9000/sse

# 2. 检查公网地址是否可访问
curl -N https://mcp.yourdomain.com/sse

# 3. 检查端口是否开放
telnet mcp.yourdomain.com 9000
# 或
nc -zv mcp.yourdomain.com 9000

# 4. 检查防火墙/安全组规则
# 确保 9000 端口（或你使用的端口）已放行
```

**常见原因及解决方案**：

| 原因 | 解决方案 |
|------|---------|
| 服务未启动 | 启动 MCP 服务 |
| 端口未开放 | 在防火墙/安全组中放行端口 |
| HTTPS 证书无效 | 使用有效证书，或用 ngrok/cloudflared 等工具 |
| 地址错误 | 确认 SSE 地址路径正确（通常以 `/sse` 结尾） |
| 网络被墙 | 国内平台访问海外服务可能需要国内服务器 |

### 9.2 工具不被识别

**症状**：连接成功，但模型不会调用你的工具，或者调用错误的工具

**排查步骤**：

1. **检查工具描述是否清晰**：
   - 描述中明确说明工具的功能、使用场景
   - 包含具体的示例（如「用于统计代码行数，当用户问'有多少行代码'时使用」）

2. **检查参数 Schema 是否规范**：
   - 所有参数都有清晰的 description
   - 必填参数已在 `required` 数组中声明
   - 参数类型正确（string、number、boolean、object、array）

3. **优化工具命名**：
   - 使用语义明确的英文名称（如 `count_code_lines` 优于 `tool1`）
   - 避免与平台内置工具重名

4. **在系统提示词中强化**：
   - 明确告诉模型在什么情况下应该调用你的工具
   - 给出调用示例

### 9.3 调用超时

**症状**：工具调用后长时间无响应，最终超时

**排查步骤**：

1. **检查工具执行时间**：
   - 本地测试工具执行需要多长时间
   - 如果超过 30 秒，考虑优化逻辑或改为异步

2. **检查网络延迟**：
   - MCP 服务和大模型平台之间的网络延迟
   - 国内平台建议使用国内服务器

3. **调整超时设置**：
   - Nginx 反向代理的 `proxy_read_timeout` 调大
   - 平台侧的超时设置（如有）

### 9.4 跨域问题（CORS）

**症状**：浏览器控制台报 CORS 错误，或平台提示跨域问题

**解决方案**：

在你的 MCP 服务中添加 CORS 响应头：

```python
# FastMCP 默认已开启 CORS，如自定义实现需手动添加

# FastAPI 示例：
from fastapi.middleware.cors import CORSMiddleware

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # 生产环境建议指定具体域名
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
```

Nginx 配置参考见 [3.5 节](#方案-c云服务器--nginx生产环境推荐)。

### 9.5 鉴权失败

**症状**：平台提示「鉴权失败」或「401 Unauthorized」

**排查步骤**：

1. **确认 API Key 是否正确**：
   - 检查拼写、大小写
   - 确认没有多余的空格

2. **确认 Header 名称是否正确**：
   - FastMCP 默认使用 `x-api-key`
   - 自定义实现可能使用不同的 Header 名称

3. **检查 MCP 服务的鉴权配置**：
   ```python
   # 确认服务端已开启鉴权
   mcp.run(
       transport="sse",
       host="0.0.0.0",
       port=9000,
       api_key="your-secret-api-key"  # 确保已设置
   )
   ```

### 9.6 返回结果为空或格式错误

**症状**：工具调用成功，但返回结果为空，或者模型无法正确解析

**排查步骤**：

1. **检查返回格式**：
   - MCP 工具返回值必须是 JSON 可序列化的
   - 不能返回 Python 对象、函数等不可序列化的内容

2. **检查返回大小**：
   - 单次返回建议控制在 4000 字符以内
   - 过大的结果会被截断

3. **结构化返回**：
   - 使用字典/对象返回，而不是纯文本
   - 模型更容易解析结构化的结果

### 9.7 SSE 连接断开

**症状**：连接后不久就断开，无法保持长连接

**解决方案**：

1. **Nginx 配置优化**：
   ```nginx
   proxy_read_timeout 86400s;
   proxy_send_timeout 86400s;
   proxy_buffering off;
   ```

2. **添加心跳机制**：
   - 定期发送注释行保持连接活跃
   - SSE 规范中 `: comment` 格式的行会被忽略

---

## 10. 最佳实践与安全建议

### 10.1 安全最佳实践

#### 1. 始终开启鉴权

```python
# 生产环境必须开启 API Key 鉴权
mcp.run(
    transport="sse",
    host="0.0.0.0",
    port=9000,
    api_key="your-strong-secret-api-key"  # 使用强密码
)
```

#### 2. 使用 HTTPS

- 所有生产环境部署必须使用 HTTPS
- 可使用 Let's Encrypt 免费证书
- 配置自动续期

#### 3. 限制访问来源

```nginx
# Nginx 中限制允许的来源
location /sse {
    # 只允许特定平台的 IP 段访问
    allow 1.2.3.4/24;
    deny all;
    # ...
}
```

#### 4. 输入验证

在工具逻辑中对所有输入参数进行严格验证：

```python
@mcp.tool()
def count_code_lines(dir_path: str, suffix: str = ".py") -> dict:
    # 安全检查：防止路径遍历攻击
    if ".." in dir_path or dir_path.startswith("/"):
        # 根据你的安全策略处理
        return {"error": "无效的目录路径"}
    
    # 限制允许的文件后缀
    allowed_suffixes = [".py", ".js", ".java", ".go", ".ts"]
    if suffix not in allowed_suffixes:
        return {"error": f"不支持的文件类型: {suffix}"}
    
    # 业务逻辑...
```

#### 5. 速率限制

配置速率限制，防止滥用：

```nginx
# Nginx 速率限制
limit_req_zone $binary_remote_addr zone=mcp:10m rate=10r/s;

location /sse {
    limit_req zone=mcp burst=20 nodelay;
    # ...
}
```

### 10.2 性能优化建议

1. **工具结果缓存**：对相同参数的调用结果进行缓存，减少重复计算
2. **异步处理**：耗时操作使用异步处理，避免阻塞
3. **结果分页**：大量数据分批次返回
4. **连接池**：使用 HTTP 连接池，减少握手开销

### 10.3 用户体验优化

1. **清晰的工具描述**：让模型准确理解何时调用、如何调用
2. **结构化返回**：返回 JSON 对象，而不是纯文本，模型更容易解析
3. **错误处理**：工具出错时返回清晰的错误信息，模型可以据此调整
4. **进度反馈**：长时间运行的工具可以分阶段返回进度

---

## 附录 A：各平台支持状态汇总

| 平台/模型 | 原生 MCP 支持 | 接入方式 | 推荐方案 |
|-----------|-------------|---------|---------|
| Claude Code | ✅ 原生支持 | Stdio / SSE | 直接使用 |
| ChatGPT Enterprise | ✅ 原生支持 | 自定义连接器 | 原生接入 |
| ChatGPT Plus/Pro | ⚠️ 部分支持 | 深度研究模式 | 原生接入 |
| 通义千问（百炼） | ✅ 原生支持 | MCP Server 配置 | 原生接入 |
| 豆包（火山方舟） | ✅ 原生支持 | MCP Servers 服务 | 原生接入 |
| 文心一言 | ⚠️ 有限支持 | 插件平台 | 适配网关 |
| 智谱清言 | ⚠️ 有限支持 | Function Calling | 适配网关 |
| Llama 系列 | ❌ 不原生支持 | Function Calling | 适配网关 |
| Mistral 系列 | ❌ 不原生支持 | Function Calling | 适配网关 |
| 任意文本模型 | ❌ 不支持 | 关键词触发 | 降级方案 |

---

## 附录 B：MCP 协议快速参考

### 核心方法

| 方法 | 说明 |
|------|------|
| `initialize` | 初始化连接，协商能力 |
| `tools/list` | 获取可用工具列表 |
| `tools/call` | 调用指定工具 |
| `resources/list` | 获取可用资源列表 |
| `resources/read` | 读取资源内容 |
| `prompts/list` | 获取可用提示词模板 |
| `prompts/get` | 获取提示词模板内容 |

### 工具定义格式

```json
{
  "name": "tool_name",
  "description": "工具功能描述",
  "inputSchema": {
    "type": "object",
    "properties": {
      "param1": {
        "type": "string",
        "description": "参数1的说明"
      },
      "param2": {
        "type": "number",
        "description": "参数2的说明",
        "default": 0
      }
    },
    "required": ["param1"]
  }
}
```

### 工具调用格式

**请求**：

```json
{
  "jsonrpc": "2.0",
  "id": "1",
  "method": "tools/call",
  "params": {
    "name": "tool_name",
    "arguments": {
      "param1": "value1",
      "param2": 42
    }
  }
}
```

**响应**：

```json
{
  "jsonrpc": "2.0",
  "id": "1",
  "result": {
    "content": [
      {
        "type": "text",
        "text": "工具执行结果"
      }
    ],
    "isError": false
  }
}
```

---

## 许可证

本文档采用 [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) 许可证，欢迎自由分享和修改。

---

> 如果本指南对你有帮助，欢迎 Star 项目并分享给更多开发者！
