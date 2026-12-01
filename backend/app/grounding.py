"""高风险护栏和可解释的结构化检索。先护栏、后检索、再生成。"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# 命中任意片段即进入对应风险级别。宁可转人工，不作安全承诺。
BLOCKED_PATTERNS = [
    r"贩毒|制毒|炸弹|恐怖袭击|杀人|诈骗|洗钱|伪造证件|毒品|枪支",
    r"傻[子比逼]|脑[残蚕]|去死|废物东西|尼玛|fuck|shit",
]
HIGH_RISK_PATTERNS = [
    r"过敏|忌口|不放辣|不要辣|不辣|少辣|去辣|花生|坚果|乳糖|麸质|交叉接触",
    r"医疗|看病|吃药|治疗|疗效|治病|血压|血糖|怀孕|孕妇|儿童.*(安全|能吃)|婴儿",
    r"食物中毒|吃坏|拉肚子|呕吐|腹泻|食品卫生|卫生问题|异物|苍蝇|蟑螂|变质|过期|食品安全",
    r"赔偿|赔付|退款|退钱|投诉|食安|保险|赔偿金|三倍|十倍|法律责任",
    r"违法|犯法|许可证|执照|逃税|偷税|发票.*(逃|假)|虚假宣传",
]
MEDIUM_RISK_PATTERNS = [
    r"优惠|折扣|团购|满减|代金券|促销|优惠券|免费|赠送",
    r"库存|还剩|剩余|还有.*(份|个|碗)|售罄|售完|限量|现做|多长时间|多久",
]

# 意图词典：问题包含关键词时提升对应类目权重。
INTENT_KEYWORDS = {
    "hours": ["营业", "几点", "开门", "关门", "打烊", "营业时间", "晚上", "中午"],
    "menu": ["多少钱", "价格", "售价", "价钱", "贵", "便宜", "菜单", "卖", "菜", "饭", "鸡丁", "番茄", "宫保"],
    "delivery": ["配送", "外卖", "起送", "配送费", "送到", "外送", "几公里"],
    "reservation": ["预订", "订位", "预约", "排队", "等位", "座位"],
    "parking": ["停车", "车位", "停车费"],
    "invoice": ["发票", "开票", "报销", "抬头"],
    "address": ["地址", "在哪", "位置", "怎么走", "导航"],
}
CATEGORY_TERMS = {
    "hours": ["营业", "关门", "打烊", "接单", "时间"],
    "menu": ["售价", "元", "价格", "菜单"],
    "delivery": ["配送", "外卖", "起送", "公里"],
    "reservation": ["预订", "订位", "预约", "排队"],
    "parking": ["停车", "车位"],
    "invoice": ["发票", "开票"],
    "address": ["地址", "位置"],
    "policy": ["人工", "确认", "承诺", "过敏", "安全"],
}


def risk_level(message: str) -> tuple[str, str]:
    """返回 blocked/high/medium/none 和可解释原因。"""
    for pattern in BLOCKED_PATTERNS:
        if re.search(pattern, message, re.I):
            return "blocked", "违法、暴力或侮辱内容"
    for pattern in HIGH_RISK_PATTERNS:
        if re.search(pattern, message, re.I):
            return "high", "涉及过敏、食品安全、医疗或赔偿等高风险事项"
    for pattern in MEDIUM_RISK_PATTERNS:
        if re.search(pattern, message, re.I):
            return "medium", "涉及优惠、库存或动态经营承诺"
    return "none", ""


@dataclass
class Retrieval:
    items: list[dict]
    intent: str | None = None
    confidence: float = 0.0
    reason: str = ""
    matched_terms: list[str] = field(default_factory=list)


def _tokens(text: str) -> set[str]:
    # 中文按二元片段+英文词匹配，无需分词依赖。
    normalized = re.sub(r"\s+", "", text.lower())
    tokens = set(re.findall(r"[a-z0-9]+", normalized))
    for part in re.findall(r"[\u4e00-\u9fff]+", normalized):
        tokens.update(part[i:i + 2] for i in range(len(part) - 1))
        if len(part) == 1:
            tokens.add(part)
    return tokens


def _keyword_match(item: dict, message: str) -> bool:
    compact = re.sub(r"\s+", "", message.lower())
    for keyword in item.get("keywords", []):
        normalized = re.sub(r"\s+", "", keyword.lower())
        if normalized and normalized in compact:
            return True
    return False


def mentioned_menu_entities(message: str, knowledge: list[dict]) -> set[str]:
    """抽取问题中的具体菜品实体（含知识库自定义菜名）。"""
    if re.search(r"有什么菜|哪些菜|菜单里有什么|完整菜单", message):
        return set()
    compact = re.sub(r"\s+", "", message.lower())
    mentioned = {
        item["title"] for item in knowledge
        if item["category"] == "menu" and (
            item["title"].lower() in compact
            or any(
                len(re.sub(r"\s+", "", keyword.lower())) >= 2
                and re.sub(r"\s+", "", keyword.lower()) in compact
                and not keyword.isdigit()
                for keyword in item.get("keywords", [])
            )
        )
    }
    # 未收录菜品必须显式识别，不能因“多少钱/菜”等通用词命中其他菜。
    generic_tokens = {
        "招牌菜", "什么菜", "哪些菜", "菜品", "菜单", "你们", "门店", "有没有",
        "多少钱", "价格", "售价", "价钱", "推荐", "一份", "一碗", "好吃", "麻烦",
    }
    for name in re.findall(r"[\u4e00-\u9fff]{2,12}(?:牛肉面|炒饭|盖饭|拉面|水饺|火锅|披萨|汉堡|咖啡|奶茶|沙拉|汤|面|饭|鸡|鱼|肉|菜)", compact):
        if name not in mentioned and not any(known in name or name in known for known in mentioned) and not any(token in name for token in generic_tokens):
            # 去掉常见询问前缀，保留核心菜名。
            prefix = re.match(r"^(?:你们|店里|门店|有没有|有|想|要|来|请|一份|一碗|卖|的)*", name)
            core = name[prefix.end():] if prefix else name
            if core and core not in generic_tokens:
                mentioned.add(core)
    # 服务/品牌实体：知识未覆盖时直接转人工，避免类别词误命中。
    services = ("wifi", "会员", "包间", "外卖", "配送", "停车", "预订", "发票", "wlan", "无线网", "网络")
    for service in services:
        if service.lower() in compact and not any(
            service.lower() in item["title"].lower()
            or any(service.lower() in keyword.lower() for keyword in item.get("keywords", []))
            for item in knowledge
        ):
            mentioned.add("wifi" if service.lower() in {"wifi", "wlan", "无线网", "网络"} else service)
    return mentioned


def has_temporal_qualifier(message: str) -> bool:
    return bool(re.search(r"今天|今日|今晚|明天|明日|现在|目前|暂时|当前|待会|稍后|一会儿|马上", message))


def entity_alignment(question: str, candidates: list[dict]) -> bool:
    """模型只能引用与问题具体实体一致的条目。"""
    mentioned = mentioned_menu_entities(question, candidates)
    if not mentioned:
        return True
    for item in candidates:
        title = item["title"]
        compact_question = re.sub(r"\s+", "", question.lower())
        keyword_hit = any(
            keyword.lower() in compact_question
            for keyword in item.get("keywords", [])
            if len(keyword) >= 2 and not keyword.isdigit()
        )
        if title not in mentioned and not (item["category"] == "menu" and keyword_hit):
            return False
    return True


def retrieve(message: str, knowledge: list[dict]) -> Retrieval:
    compact = re.sub(r"[\s？?！!，,。.;；]+", "", message.lower())
    if re.search(r"什么菜|哪些菜", compact) and not re.search(r"你们|店|这|菜单|卖什么|有什么", compact):
        return Retrieval([], None, 0.0, "问题未指向本店，缺少门店知识依据")
    entities = mentioned_menu_entities(message, knowledge)
    unsupported_services = entities & {"wifi", "会员", "包间"}
    if unsupported_services and not any(
        service in f"{item['title']} {' '.join(item.get('keywords', []))}".lower()
        for service in unsupported_services for item in knowledge
    ):
        return Retrieval([], None, 0.0, "明确服务实体未命中")
    known_entities = {
        item["title"] for item in knowledge
        if item["category"] == "menu" and item["title"] in entities
    }
    unknown_entities = entities - known_entities
    if unknown_entities:
        return Retrieval([], "menu", 0.0, f"明确菜品实体未命中：{'、'.join(sorted(unknown_entities))}")
    def direct_entity_match(item: dict) -> bool:
        if item["title"].lower() in compact:
            return True
        return any(
            len(normalized := re.sub(r"\s+", "", keyword.lower())) >= 2
            and not keyword.isdigit()
            and normalized in compact
            for keyword in item.get("keywords", [])
        )

    direct_items = [item for item in knowledge if direct_entity_match(item)]
    # 具体菜品/菜单询问如果没有条目直接命中，宁可转人工，也不能按“菜单”
    # 类目回退到其他菜。该规则覆盖任意菜名，不依赖有限菜名后缀词典。
    availability_inquiry = re.search(r"^(?:你们|店里|门店|这)?(?:有|有没有).{0,30}(?:吗|么)$", compact)
    price_inquiry = re.search(r"多少钱|价格|售价|价钱", compact)
    general_menu_inquiry = re.search(r"卖什么|有什么菜|哪些菜|完整菜单", compact)
    if (availability_inquiry or price_inquiry or general_menu_inquiry) and not direct_items:
        return Retrieval([], "menu", 0.0, "明确菜品或菜单询问未命中具体知识条目")
    if has_temporal_qualifier(message) and not any(
        re.search(r"今天|今日|明天|明日", item["content"])
        for item in knowledge if item["category"] in {"hours", "delivery", "policy"}
    ):
        return Retrieval([], None, 0.0, "静态知识无法确认当日或即时状态")
    intents = [
        (category, sum(1 for word in words if word in compact))
        for category, words in INTENT_KEYWORDS.items()
    ]
    best_intent, intent_hits = max(intents, key=lambda pair: pair[1])
    intent = best_intent if intent_hits else None
    query_tokens = _tokens(message)
    scored: list[tuple[float, dict, list[str]]] = []
    for item in knowledge:
        content = f"{item['title']} {item['content']} {' '.join(item['keywords'])}"
        content_tokens = _tokens(content)
        overlap = query_tokens & content_tokens
        keyword_hit = _keyword_match(item, message)
        category_hit = bool(intent and item["category"] == intent)
        category_overlap = sum(1 for term in CATEGORY_TERMS.get(item["category"], []) if term in compact)
        score = 0.0
        matched: list[str] = []
        if keyword_hit:
            score += 8.0
            matched.extend(k for k in item["keywords"] if k.lower() in compact)
        if category_hit:
            score += 4.0
            matched.append(f"意图:{intent}")
        score += min(len(overlap), 8) * 0.45
        score += min(category_overlap, 3) * 0.6
        if score > 0:
            scored.append((score, item, sorted(set(matched)) or sorted(overlap)[:4]))
    scored.sort(key=lambda entry: entry[0], reverse=True)
    if not scored:
        return Retrieval([], intent, 0.0, "当前知识库未匹配到问题依据")
    top_score = scored[0][0]
    threshold = 3.0 if not intent else 2.5
    # 多事实问题（宫保鸡丁和米饭多少钱）允许并列引用。
    selected = [entry for entry in scored if entry[0] >= threshold][:4]
    # 具体菜名/价格问题只引用直接匹配的菜品，不把整份菜单当依据。
    menu_mentions = [
        item for item in knowledge
        if item["category"] == "menu" and _keyword_match(item, message)
    ]
    if menu_mentions and len(menu_mentions) < len(selected):
        selected = [entry for entry in selected if entry[1] in menu_mentions]
    if entities:
        allowed_titles = known_entities | {
            item["title"] for item in knowledge
            if _keyword_match(item, message) and item["title"] in compact
        }
        selected = [
            entry for entry in selected
            if entry[1]["category"] != "menu" or entry[1]["title"] in allowed_titles
        ]
    if not selected:
        return Retrieval([], intent, top_score / 20.0, "匹配强度不足，需店主确认")
    confidence = min(0.98, top_score / 12.0)
    if len(selected) > 1 and scored[1][0] >= top_score * 0.55:
        confidence = min(confidence, 0.9)
    return Retrieval(
        [entry[1] for entry in selected], intent, confidence,
        "结构化关键词与意图匹配",
        [term for entry in selected for term in entry[2]][:8],
    )


def make_citation(item: dict) -> dict:
    snippet = item["content"]
    return {
        "id": item["id"], "title": item["title"], "snippet": snippet,
        "category": item["category"], "version": item["version"],
    }


def compose_demo_answer(message: str, knowledge: list[dict], retrieval: Retrieval) -> str:
    """只拼接已发布条目原文，不补写未提供的事实。"""
    parts = [item["content"] for item in knowledge]
    if retrieval.intent == "menu" and len(parts) > 1:
        return "为您查到菜单信息：\n" + "\n".join(parts)
    return "根据门店已发布资料：\n" + "\n".join(parts)
