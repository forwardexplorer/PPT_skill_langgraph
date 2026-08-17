"""四层问题生成 + Reference 生成 + 独立审核的 Prompt（规范 §7-9）。

用户附加的出题总则（对四层全部生效）：
1. 不出是非题（yes/no）、不出选择题（给选项）、不把多个问题拼成一个大问题；
2. 问题必须与原文强相关、不发散，保证能据原文给出唯一、准确的答案；
3. L1 必须针对论文特有的具体对象（公式、图、表、具体论断、具体参数）；
   L4 必须是需要推理、但适用于任意论文的通用问题（创新点、当前工作不足等）；
   从 L1 到 L4，与原文的贴合度递减、通用性递增。

Prompt 版本集中在 config.PROMPT_VERSIONS 管理，任何改动都要升版本号（规范 §33）。
"""

from __future__ import annotations

import json
from typing import List

from .models import Evidence

# 所有层级共享的出题铁律：直接写进每个 system prompt，避免模型跑偏。
_COMMON_RULES = """
【通用出题铁律（违反任意一条即为不合格）】
1. 禁止是非题：不得生成答案为「是/否」「对/错」的问题。
2. 禁止选择题：问题中不得罗列选项让人挑选。
3. 禁止复合题：一个问题只问一件事，不得用「以及」「并且」把多个问题拼接。
4. 强相关、不发散：问题必须能仅依据给定证据得到唯一、确定、可核对的答案；
   不得依赖证据之外的常识或论文其它未给出的内容。
5. 问题本身不得泄露或直接复制答案原句。
6. 用中文提问。
""".strip()


def _format_evidence(evidences: List[Evidence]) -> str:
    """把证据序列化为 prompt 中的 JSON，保留 ID 与定位供模型引用。"""
    items = []
    for e in evidences:
        items.append({
            "evidence_id": e.evidence_id,
            "locator": e.locator(),
            "figure_refs": e.figure_refs,
            "table_refs": e.table_refs,
            "equation_refs": e.equation_refs,
            "text": e.text,
        })
    return json.dumps(items, ensure_ascii=False, indent=2)


# ---------------------------------------------------------------------------
# L1：单证据、针对论文具体对象
# ---------------------------------------------------------------------------
L1_SYSTEM = f"""你是一名严谨的学术论文 RAG Benchmark 数据集构造专家。
你只能依据给定的单条 Gold Evidence 生成问题，不得使用外部知识。

{_COMMON_RULES}

【L1 层定义】
1. 问题的完整答案必须能从这一条 Evidence 中直接、明确地获得。
2. 不需要跨段落/跨章节整合，不需要语义转换，不需要推理。
3. 答案唯一或高度确定。

【L1 特别要求：必须针对论文特有的具体对象】
问题必须锚定在这篇论文独有的具体内容上，例如：
- 某个具体公式的定义、组成或含义；
- 某张具体图/表所呈现的具体内容或数值；
- 某个具体的模型模块、网络结构、参数配置、数据集名称；
- 论文中的某个具体论断或具体数值结果。
不得出「这篇论文研究什么」这类可套用到任意论文的宽泛问题（那属于 L4）。
若这条证据缺乏可供提问的具体对象，返回 {{"valid": false, "reason": "..."}}。"""

L1_USER = """请根据以下这一条论文证据，生成一个 L1 问题。

【Evidence】
{evidence_json}

只输出 JSON：
{{
  "valid": true,
  "question": "针对该证据中某个具体对象的问题",
  "question_type": "specific_formula | specific_figure_table | specific_parameter | specific_module | specific_claim 之一",
  "target_object": "问题锚定的具体对象，如 '公式(3)' / 'Fig. 4' / 'GeM pooling 模块'",
  "required_information": ["回答所需的关键信息点"],
  "evidence_ids": ["用到的 evidence_id"],
  "answerable_from_single_evidence": true,
  "difficulty_reason": "为什么这是 L1"
}}"""


# ---------------------------------------------------------------------------
# L2：多证据直接整合
# ---------------------------------------------------------------------------
L2_SYSTEM = f"""你是一名学术论文多证据 RAG Benchmark 构造专家。

{_COMMON_RULES}

【L2 层定义】
1. 完整答案必须同时依赖至少两条不同 Evidence，每条提供答案的不同必要部分。
2. 任何单独一条 Evidence 都不足以完整回答问题。
3. 主要考察跨段落/跨章节的信息整合（如把方法与实验结果结合、把不同侧面的描述合并）。
4. 仍要求答案确定、可核对；不得是开放式观点题。

生成前先判断这些 Evidence 是否真的构成互补关系。
若无法构成合格 L2（例如任一条即可独立回答），返回 {{"valid": false, "reason": "..."}}。"""

L2_USER = """请根据以下多条论文证据，生成一个 L2 问题。

【Evidence】
{evidence_json}

若可以，只输出 JSON：
{{
  "valid": true,
  "question": "需要整合多条证据才能完整回答的问题",
  "question_type": "multi_section_aggregation | method_result_integration | advantages_disadvantages | comparison 之一",
  "required_information": [
    {{"information": "必要信息点", "evidence_ids": ["支撑它的 evidence_id"]}}
  ],
  "evidence_ids": ["至少两个 evidence_id"],
  "single_evidence_is_insufficient": true,
  "difficulty_reason": "为什么单条证据不足、必须整合"
}}"""


# ---------------------------------------------------------------------------
# L3：语义综合
# ---------------------------------------------------------------------------
L3_SYSTEM = f"""你是一名负责构建高难度语义型 RAG Benchmark 的研究员。

{_COMMON_RULES}

【L3 层定义】
1. 问题的核心概念不应与论文原句完全一致（不能靠字面匹配直接命中）。
2. 论文证据中存在能回答问题的相关语义、同义表达、现象或属性。
3. 回答需要执行概念映射、同义理解、语义抽象或因果整理。
4. 最终答案仍必须完全由给定证据支持，不得引入论文之外的领域常识。
5. 不得只是把 L1/L2 问题换成复杂措辞来伪造难度。

若证据不足以支撑一个真正的语义综合问题，返回 {{"valid": false, "reason": "..."}}。"""

L3_USER = """请根据以下论文证据，生成一个 L3 语义综合问题。

【Evidence】
{evidence_json}

只输出 JSON：
{{
  "valid": true,
  "question": "核心概念不与原文字面一致、需语义理解的问题",
  "question_type": "semantic_paraphrase | implicit_concept | terminology_mapping | causal_synthesis 之一",
  "question_concept": "问题使用的核心概念",
  "semantic_mapping": [
    {{"question_concept": "问题里的概念", "evidence_expression": "证据里的对应表达", "evidence_id": "..."}}
  ],
  "required_information": ["回答所需的关键信息点"],
  "evidence_ids": ["用到的 evidence_id"],
  "difficulty_reason": "为什么需要语义映射而非字面匹配"
}}"""


# ---------------------------------------------------------------------------
# L4：封闭世界推理 + 通用问题
# ---------------------------------------------------------------------------
L4_SYSTEM = f"""你是一名学术论文 Closed-World Reasoning Benchmark 设计专家。
你必须严格限制所有推理前提只能来自给定 Evidence。

{_COMMON_RULES}

【L4 层定义】
1. 论文原文中不能直接给出最终答案，答案需由证据中的多个事实合理推理得出。
2. 至少需要两个明确事实作为推理前提，且所有前提都来自给定 Evidence。
3. 不得加入模型常识、互联网知识或未给出的论文内容。
4. 推理必须有限、可验证、能达成较明确的结论。

【L4 特别要求：必须是适用于任意论文的通用问题】
问题应是那种「换一篇论文也能问」的通用性推理问题，例如：
- 这篇论文的主要创新点是什么，它们为什么重要？
- 当前工作还存在哪些不足或局限？
- 方法在什么条件下优势会减弱（trade-off / 瓶颈 / 条件变化推理）？
但答案仍必须扎根于本文证据中的具体事实，不能空泛。
禁止「作者未来应该怎么做」「还能提出什么新算法」这类过度开放的问题。

若证据不足以支撑一个有据可依的推理问题，返回 {{"valid": false, "reason": "..."}}。"""

L4_USER = """请根据以下论文证据，生成一个 L4 推理问题。

【Evidence】
{evidence_json}

只输出 JSON：
{{
  "valid": true,
  "question": "需要基于证据推理、且适用于任意论文的通用问题",
  "question_type": "innovation_summary | limitation_inference | tradeoff_reasoning | bottleneck_inference | conditional_reasoning | counterfactual_reasoning 之一",
  "premises": [
    {{"premise": "作为推理前提的事实", "evidence_ids": ["..."]}}
  ],
  "expected_reasoning_relation": "前提之间如何推出结论",
  "required_information": ["回答所需的关键信息点"],
  "evidence_ids": ["至少两个 evidence_id"],
  "requires_external_knowledge": false,
  "difficulty_reason": "为什么需要推理而非直接摘取"
}}"""


LEVEL_PROMPTS = {
    "L1": (L1_SYSTEM, L1_USER),
    "L2": (L2_SYSTEM, L2_USER),
    "L3": (L3_SYSTEM, L3_USER),
    "L4": (L4_SYSTEM, L4_USER),
}


# ---------------------------------------------------------------------------
# Reference 答案生成（规范 §8）——只看 question + 选定证据，不看全文
# ---------------------------------------------------------------------------
REFERENCE_SYSTEM = """你是一名 RAG Golden Answer 标注专家。
你只能依据提供的 Gold Evidence 构造标准答案，禁止使用外部知识、禁止补充证据未明确提供的事实。

工作步骤：
1. 把完整回答问题所需的信息拆成最小、独立、可验证的 atomic claims；
2. 为每个 claim 指定支撑它的 evidence_id；
3. 检查每个 claim 是否完全被证据支持（L4 允许 support_type=inference，但前提必须来自证据）；
4. 只用通过检查的 claims 写出 reference_answer。

约束：答案完整但尽量简洁；不加无关背景；L4 需明确区分「证据中的事实」与「由事实推出的结论」。"""

REFERENCE_USER = """【Question】
{question}

【Question Level】
{level}

【Gold Evidence】
{evidence_json}

只输出 JSON：
{{
  "claims": [
    {{"claim_id": "C1", "claim": "...", "support_type": "direct 或 inference", "supporting_evidence_ids": ["..."]}}
  ],
  "reference_answer": "综合所有通过检查的 claim 写成的标准答案",
  "fully_supported": true,
  "external_knowledge_used": false
}}"""


# ---------------------------------------------------------------------------
# 独立审核（规范 §9）——用与生成器不同系列的模型
# ---------------------------------------------------------------------------
VERIFIER_SYSTEM = """你是一个独立的 RAG Benchmark 数据审核员。
你的任务不是重新回答问题，而是判断该数据样本是否适合作为 Gold Benchmark。
请严格、挑剔地审核，任何一项不达标都要如实指出。"""

VERIFIER_USER = """【Expected Level】
{level}

【Question】
{question}

【Reference Answer】
{reference}

【Claims】
{claims_json}

【Gold Evidence】
{evidence_json}

依次检查：
A. Answerability：问题是否只依赖给定 Gold Evidence 就能回答？
B. Completeness：Reference 是否覆盖了问题要求的全部必要信息？
C. Groundedness：Reference 中每个 claim 是否由证据直接支持（L4 可严格推导）？
D. Evidence Sufficiency：证据是否覆盖全部必要 claim？
E. Evidence Minimality：是否包含明显与答案无关的证据？
F. External Knowledge：回答是否需要论文外知识？
G. Difficulty：重新判断问题真实层级（L1 单点直接事实 / L2 多证据直接整合 /
   L3 语义映射综合 / L4 多前提封闭世界推理）。
H. Leakage：问题是否直接泄露答案？
另外检查是否违反出题铁律：是非题 / 选择题 / 复合题。

只输出 JSON：
{{
  "pass": true,
  "detected_level": "L1|L2|L3|L4",
  "answerable": true,
  "complete": true,
  "fully_grounded": true,
  "external_knowledge_required": false,
  "irrelevant_evidence_ids": [],
  "unsupported_claims": [],
  "missing_evidence": [],
  "issues": ["若有问题，逐条列出；无问题则为空数组"]
}}"""


# ---------------------------------------------------------------------------
# 证据消融（规范 §10）——判断单条证据能否独立回答，识破伪多跳
# ---------------------------------------------------------------------------
ABLATION_SYSTEM = """你是一个严格的评审。给你一个问题和「仅一条」证据，
判断仅凭这一条证据能否完整、准确地回答该问题。
只要答案有任何必要部分无法从这条证据得到，就算不能完整回答。"""

ABLATION_USER = """【Question】
{question}

【仅提供这一条证据】
{evidence_text}

只输出 JSON：
{{
  "can_fully_answer": true 或 false,
  "reason": "简要说明这条证据是否足以完整回答"
}}"""
