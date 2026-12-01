"""经营 CSV 严格校验、导入统计与基于结构化记录的自然语言分析。"""

from __future__ import annotations

import csv
import io
import re
from datetime import date
from decimal import Decimal, InvalidOperation

FIELDS = ["date", "orders", "revenue", "item", "rating", "review"]
MAX_IMPORT_BYTES = 2 * 1024 * 1024
MAX_IMPORT_ROWS = 5000


class BusinessImportError(ValueError):
    def __init__(self, errors: list[dict]):
        super().__init__("CSV 校验失败")
        self.errors = errors


def parse_business_csv(data: bytes) -> list[dict]:
    if not data:
        raise BusinessImportError([{"row": 1, "field": "file", "error": "CSV 文件为空"}])
    if len(data) > MAX_IMPORT_BYTES:
        raise BusinessImportError([{"row": 0, "field": "file", "error": "文件不能超过 2 MiB"}])
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise BusinessImportError([{"row": 1, "field": "file", "error": "仅支持 UTF-8 编码"}])
    reader = csv.DictReader(io.StringIO(text, newline=""), strict=True)
    headers = [header.strip() for header in (reader.fieldnames or [])]
    missing = [field for field in FIELDS if field not in headers]
    if missing:
        raise BusinessImportError([{"row": 1, "field": "header", "error": f"缺少必需字段：{', '.join(missing)}"}])
    if len(headers) != len(set(headers)):
        raise BusinessImportError([{"row": 1, "field": "header", "error": "存在重复字段名"}])
    rows, errors = [], []
    try:
        for row_number, raw in enumerate(reader, start=2):
            if None in raw:
                errors.append({"row": row_number, "field": "row", "error": "列数多于表头"})
                continue
            values = {key.strip(): (value or "").strip() for key, value in raw.items()}
            if not any(values.values()):
                continue
            try:
                parsed_date = date.fromisoformat(values["date"])
                if parsed_date.isoformat() != values["date"]:
                    raise ValueError("日期须为 YYYY-MM-DD")
            except ValueError:
                errors.append({"row": row_number, "field": "date", "error": "date 须为有效 YYYY-MM-DD"})
            try:
                orders_text = values["orders"]
                if not re.fullmatch(r"\d+", orders_text):
                    raise ValueError
                orders = int(orders_text)
                if orders > 100000000:
                    raise ValueError
            except ValueError:
                errors.append({"row": row_number, "field": "orders", "error": "orders 须为 0 至 100000000 的整数"})
                orders = None
            try:
                revenue = Decimal(values["revenue"])
                if not revenue.is_finite() or revenue < 0 or revenue > Decimal("1000000000") or not re.fullmatch(r"\d+(?:\.\d{1,2})?", values["revenue"]):
                    raise InvalidOperation
            except InvalidOperation:
                errors.append({"row": row_number, "field": "revenue", "error": "revenue 须为最多两位小数的非负数"})
                revenue = None
            item = values["item"]
            if not item or len(item) > 120:
                errors.append({"row": row_number, "field": "item", "error": "item 不能为空且最多 120 个字符"})
            rating = None
            if values["rating"]:
                try:
                    rating = float(values["rating"])
                    if not 0 <= rating <= 5:
                        raise ValueError
                except ValueError:
                    errors.append({"row": row_number, "field": "rating", "error": "rating 须为 0 至 5 的数字，留空表示无评分"})
                    rating = None
            review = values["review"]
            if len(review) > 2000:
                errors.append({"row": row_number, "field": "review", "error": "review 最多 2000 个字符"})
            if not any(error["row"] == row_number for error in errors):
                rows.append({"date": values["date"], "orders": orders, "revenue": revenue, "item": item,
                             "rating": rating, "review": review})
            if len(rows) + len(errors) > MAX_IMPORT_ROWS:
                errors.append({"row": row_number, "field": "file", "error": "数据行不能超过 5000 行"})
                break
    except csv.Error:
        raise BusinessImportError([{"row": reader.line_num, "field": "file", "error": "CSV 格式无法解析"}])
    if errors:
        raise BusinessImportError(errors)
    if not rows:
        raise BusinessImportError([{"row": 2, "field": "file", "error": "没有可导入的数据行"}])
    return rows


def csv_template() -> bytes:
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(FIELDS)
    writer.writerow(["2026-12-01", 10, "380.00", "示例菜品", 4.5, "示例评价（导入前请替换为真实记录）"])
    return output.getvalue().encode("utf-8")


def aggregate_metrics(metrics: list[dict]) -> dict:
    return {
        "record_count": len(metrics),
        "orders": sum(row["orders"] for row in metrics),
        "revenue": float(sum(Decimal(row["revenue"]) for row in metrics)),
    }


def business_insights(store: dict, metrics: list[dict], reviews: list[dict], question: str) -> dict:
    store_id = store["id"]
    base = {"store_id": store_id, "source": "imported", "basis": "仅基于管理员导入的 business_metrics 与 reviews；不使用演示数据、会话或模型推测。"}
    if not metrics:
        return {**base, "status": "no_data", "answer": "该门店暂无已导入经营记录，无法给出经营结论。请先通过 POST /api/business/import 上传 CSV。",
                "metrics": {"record_count": 0}, "references": [], "needs_human": True}
    totals = aggregate_metrics(metrics)
    daily: dict[str, dict] = {}
    items: dict[str, dict] = {}
    for row in metrics:
        bucket = daily.setdefault(row["date"], {"orders": 0, "revenue": Decimal(0)})
        bucket["orders"] += row["orders"]
        bucket["revenue"] += Decimal(row["revenue"])
        bucket = items.setdefault(row["item"], {"orders": 0, "revenue": Decimal(0), "records": 0})
        bucket["orders"] += row["orders"]
        bucket["revenue"] += Decimal(row["revenue"])
        bucket["records"] += 1
    references = [
        {"type": "business_metrics", "store_id": store_id, "date": day,
         "orders": value["orders"], "revenue": float(value["revenue"]), "definition": "当日已导入各单品 orders 求和、revenue 求和"}
        for day, value in sorted(daily.items())
    ]
    rating_refs = [{"type": "review", "store_id": store_id, "date": row["date"], "item": row["item"], "rating": row["rating"], "review": row["review"]} for row in reviews]
    ordered = sorted(daily)
    yesterday = ordered[-1]
    is_yesterday_question = bool(re.search(r"昨天|昨日|上个?[日天]", question))
    selected_date = ordered[-1]
    selected = daily[selected_date]
    summary = (f"导入记录覆盖 {ordered[0]} 至 {ordered[-1]}，共 {totals['record_count']} 条日单品记录，"
               f"累计 {totals['orders']} 单、营收 {totals['revenue']:.2f} 元。")
    if is_yesterday_question:
        if len(ordered) < 2:
            summary += " 记录中没有可用于比较的昨日日期，以上为最新日期统计，不能据此推断昨日表现。"
        else:
            previous = daily[ordered[-2]]
            delta = selected["revenue"] - previous["revenue"]
            summary += f" 最近可比较日期 {selected_date} 营收 {selected['revenue']:.2f} 元、{selected['orders']} 单；较前一日 {ordered[-2]} 营收变化 {float(delta):+.2f} 元。"
    ranked_items = sorted(items.items(), key=lambda pair: (-pair[1]["orders"], -pair[1]["revenue"], pair[0]))
    ranking = "、".join(f"{name}（{value['orders']} 单/{float(value['revenue']):.2f} 元）" for name, value in ranked_items[:5])
    summary += f" 按导入订单量前五：{ranking}。"
    if reviews:
        average = sum(row["rating"] for row in reviews) / len(reviews)
        summary += f" 已导入评分 {len(reviews)} 条，平均 {average:.2f}/5；评价为顾客原文，不据此推断未记录订单。"
    else:
        summary += " 暂无导入评分记录。"
    cautions = ["统计按门店内 date + item 去重，后导入覆盖同日同单品，不跨门店汇总。",
                "orders 按单品行累加，若同一订单包含多单品可能重复计单；revenue 为导入金额原值，不是利润或实收。"]
    if is_yesterday_question:
        cautions.append("“昨天”按导入记录的最新日期及其前一日解释，不读取系统当天日期，也不外推缺失日期。")
    if re.search(r"该关注|哪些.*(菜|品)|建议|提升", question):
        summary += " 建议仅作为复核线索：优先检查订单量靠后或低评分单品，并结合更多日期与人工经营判断；不能归因为菜品质量或预测销量。"
    summary += " 经营分析不是收益保证。"
    return {**base, "status": "answered", "answer": summary, "metrics": totals,
            "latest_date": ordered[-1], "selected_date": selected_date,
            "top_items": [{"item": name, "orders": value["orders"], "revenue": float(value["revenue"])} for name, value in ranked_items[:5]],
            "references": references + rating_refs, "statistical_definitions": cautions, "needs_human": False}
