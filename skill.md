# Skill: auto_ppt_generator

## 元数据
- **名称**: `PPT_skill_langgraph`
- **版本**: 1.0.0
- **描述**: 根据用户提供的 PDF 资料，自动生成带有图标的专业 PPT 文件。支持解析 PDF、构建知识库、调用千问大模型规划大纲，并从 iconify 下载匹配图标。
- **触发关键词**: ["生成PPT", "自动做PPT", "PDF转PPT", "ppt from pdf"]

## 输入参数
| 参数名 | 类型 | 必填 | 说明 |
|--------|------|------|------|
| `pdf_path` | string | 是 | 用户上传的 PDF 文件路径 |
| `output_name` | string | 否 | 输出 PPT 文件名（不含扩展名），默认 `output` |
| `language` | string | 否 | 生成语言，默认 `zh` |
| `style` | string | 否 | 风格提示词，如 "科技蓝、简约" |

## 输出
- 生成的 `.pptx` 文件路径

## 执行流程
1. **parse_pdf**: 解析 PDF，提取所有文本并分块，此外还会识别图像、公式和图表，并与上下文进行关联
2. **build_vectorstore**: 将文本块向量化，存入 FAISS 向量库，向量库位于``vector_store``文件夹下
3. **generate_outline**: 根据用户的 prompt, 从向量库检索关键内容，调用千问大模型生成 PPT 的大纲与布局，确定每个主题涉及的PPT页码
4. **generate_layout**: 详细设计每页 PPT 的排版与内容，包括文本框、插图、公式的大小和位置，字体和文字大小等方面
4. **download_icons**: 根据大纲中的关键词，从 [Iconify](https://icon-sets.iconify.design/) 下载 SVG/PNG 图标
5. **generate_pptx**: 使用 `python-pptx` 组装最终 PPT，嵌入图标

## 注意事项
- 需要设置环境变量 `DASHSCOPE_API_KEY`（千问 API Key）
- 首次运行会下载 `sentence-transformers` 模型，需联网
- 用户每次调用该skill时的对话记录用markdown文件保存在`memory`文件夹下，文件名为对话关闭的时间。