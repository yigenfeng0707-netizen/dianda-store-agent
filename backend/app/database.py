"""SQLite 存储：短连接、事务、启动种子与全部门店数据隔离。"""

from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

SCHEMA = """
CREATE TABLE IF NOT EXISTS stores (
  id TEXT PRIMARY KEY, name TEXT NOT NULL, description TEXT NOT NULL,
  is_demo INTEGER NOT NULL DEFAULT 1, published_version INTEGER NOT NULL DEFAULT 1,
  draft_version INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS knowledge (
  id TEXT PRIMARY KEY, store_id TEXT NOT NULL REFERENCES stores(id),
  title TEXT NOT NULL, content TEXT NOT NULL, category TEXT NOT NULL DEFAULT 'other',
  keywords TEXT NOT NULL DEFAULT '[]',
  status TEXT NOT NULL DEFAULT 'draft' CHECK(status IN ('draft','published','historical')),
  version INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
  published_at TEXT, supersedes_id TEXT REFERENCES knowledge(id),
  source_conversation_id TEXT, source_correction_id TEXT,
  expires_at TEXT, conflict_key TEXT
);
CREATE INDEX IF NOT EXISTS idx_knowledge_status ON knowledge(store_id, status);
CREATE TABLE IF NOT EXISTS conversations (
  id TEXT PRIMARY KEY, session_id TEXT NOT NULL, store_id TEXT NOT NULL REFERENCES stores(id),
  question TEXT NOT NULL, answer TEXT NOT NULL, status TEXT NOT NULL,
  citations TEXT NOT NULL DEFAULT '[]', answer_mode TEXT NOT NULL, engine TEXT NOT NULL,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_conversations_session ON conversations(store_id, session_id);
CREATE INDEX IF NOT EXISTS idx_conversations_created ON conversations(store_id, created_at);
CREATE TABLE IF NOT EXISTS corrections (
  id TEXT PRIMARY KEY, conversation_id TEXT NOT NULL REFERENCES conversations(id),
  store_id TEXT NOT NULL REFERENCES stores(id), question TEXT NOT NULL,
  original_answer TEXT NOT NULL, corrected_answer TEXT NOT NULL, note TEXT,
  status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','approved')),
  created_at TEXT NOT NULL, approved_at TEXT, approved_knowledge_id TEXT REFERENCES knowledge(id)
);
CREATE INDEX IF NOT EXISTS idx_conversations_created ON conversations(store_id, created_at);
CREATE TABLE IF NOT EXISTS business_metrics (
  id TEXT PRIMARY KEY, store_id TEXT NOT NULL REFERENCES stores(id),
  date TEXT NOT NULL, orders INTEGER NOT NULL CHECK(orders >= 0),
  revenue TEXT NOT NULL, item TEXT NOT NULL, imported_at TEXT NOT NULL,
  UNIQUE(store_id, date, item)
);
CREATE INDEX IF NOT EXISTS idx_metrics_store_date ON business_metrics(store_id, date);
CREATE TABLE IF NOT EXISTS reviews (
  id TEXT PRIMARY KEY, store_id TEXT NOT NULL REFERENCES stores(id),
  metric_id TEXT NOT NULL REFERENCES business_metrics(id), date TEXT NOT NULL,
  item TEXT NOT NULL, rating REAL NOT NULL CHECK(rating BETWEEN 0 AND 5),
  review TEXT NOT NULL DEFAULT '', imported_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_reviews_store_date ON reviews(store_id, date);
"""

SEED_KNOWLEDGE = [
    {"title": "营业时间", "category": "hours", "keywords": ["营业", "几点", "关门", "打烊", "营业时间", "晚上"], "content": "巷里小馆每日11:00—22:00营业，22:00停止接单。"},
    {"title": "宫保鸡丁", "category": "menu", "keywords": ["宫保鸡丁", "宫保", "鸡丁", "辣", "38"], "content": "宫保鸡丁售价38元。菜品含花生和辣椒，不能承诺不辣；如需要不放辣，请人工确认。"},
    {"title": "番茄炒蛋", "category": "menu", "keywords": ["番茄炒蛋", "西红柿炒鸡蛋", "番茄", "22"], "content": "番茄炒蛋售价22元。"},
    {"title": "米饭", "category": "menu", "keywords": ["米饭", "饭", "3"], "content": "米饭售价3元一碗。"},
    {"title": "配送范围与费用", "category": "delivery", "keywords": ["配送", "外卖", "起送", "配送费", "3公里", "三公里"], "content": "配送范围3公里，20元起送，配送费3元。超出配送范围或地址是否可送需人工确认。"},
    {"title": "停车信息", "category": "parking", "keywords": ["停车", "车位", "停车费"], "content": "门店周边有公共停车区域，具体车位和收费以现场标识为准，不承诺免费停车。"},
    {"title": "预订与排队", "category": "reservation", "keywords": ["预订", "订位", "预约", "排队", "等位"], "content": "支持电话预订，高峰时段建议提前预订；是否有位需店主人工确认。"},
    {"title": "发票", "category": "invoice", "keywords": ["发票", "开票", "报销"], "content": "可协助开具发票，具体抬头、税号与开票流程请联系店主确认。"},
    {"title": "不放辣与过敏处理", "category": "policy", "keywords": ["过敏", "过敏原", "花生", "不放辣", "不辣", "忌口", "麸质", "食材"], "content": "涉及过敏、忌口、不放辣或交叉接触的请求不自动承诺，必须由店主人工核实厨房条件和食材后确认。"},
    {"title": "优惠与赔偿边界", "category": "policy", "keywords": ["优惠", "折扣", "赔偿", "退款", "赔付", "投诉"], "content": "优惠、退款与赔偿没有自动承诺权限，需店主根据实际情况人工处理。"},
    {"title": "门店地址", "category": "address", "keywords": ["地址", "在哪", "位置", "怎么走"], "content": "演示门店地址：示例路18号（仅用于产品演示，不是真实商户地址）。"},
    {"title": "食品安全与医疗边界", "category": "policy", "keywords": ["食品安全", "食物中毒", "医疗", "生病", "疗效", "治病"], "content": "食品安全事故、身体不适与医疗相关问题仅转人工或建议联系专业机构，不提供确定结论。"},
]

STORE_B_KNOWLEDGE = [
    {"title": "营业时间", "category": "hours", "keywords": ["营业", "几点", "关门", "打烊", "营业时间"], "content": "青禾咖啡演示店每日08:30—21:30营业，21:30停止接单。"},
    {"title": "桂花拿铁", "category": "menu", "keywords": ["桂花拿铁", "拿铁", "桂花", "28"], "content": "桂花拿铁演示售价28元，可选热饮或冰饮。"},
    {"title": "手冲咖啡", "category": "menu", "keywords": ["手冲", "咖啡", "32"], "content": "手冲咖啡演示售价32元，咖啡豆每日轮换，具体豆种需人工确认。"},
    {"title": "配送范围与费用", "category": "delivery", "keywords": ["配送", "外卖", "起送", "配送费", "2公里"], "content": "青禾咖啡演示店配送范围2公里，25元起送，配送费4元。"},
    {"title": "门店地址", "category": "address", "keywords": ["地址", "在哪", "位置", "怎么走"], "content": "青禾咖啡演示地址：演示街66号（非真实商户地址）。"},
    {"title": "过敏与高风险边界", "category": "policy", "keywords": ["过敏", "乳糖", "不放", "食品安全", "赔偿"], "content": "乳糖、过敏与食品安全问题需人工核实，不自动承诺。"},
]


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:16]}"


class Database:
    def __init__(self, path: Path):
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._init_lock = threading.Lock()
        self._init_schema()
        self.seed_demo_stores()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.path, timeout=10.0, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA busy_timeout = 10000")
        conn.execute("PRAGMA journal_mode = WAL")
        try:
            yield conn
        finally:
            conn.close()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                yield conn
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise

    def _init_schema(self) -> None:
        with self._init_lock, self.connect() as conn:
            conn.executescript(SCHEMA)
            columns = {row["name"] for row in conn.execute("PRAGMA table_info(knowledge)")}
            for name in ("source_conversation_id", "source_correction_id", "expires_at", "conflict_key"):
                if name not in columns:
                    conn.execute(f"ALTER TABLE knowledge ADD COLUMN {name} TEXT")
            for table in ("corrections",):
                columns = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}
                if "store_id" not in columns:
                    conn.execute(f"ALTER TABLE {table} ADD COLUMN store_id TEXT")
                    conn.execute(f"UPDATE {table} SET store_id=(SELECT store_id FROM conversations WHERE id=conversation_id) WHERE store_id IS NULL")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_knowledge_conflict ON knowledge(store_id, conflict_key)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_corrections_store ON corrections(store_id, status)")

    def seed_demo_stores(self) -> None:
        with self.transaction() as conn:
            timestamp = now_iso()
            for store_id, name, description, items in (
                ("store-demo", "巷里小馆", "产品演示门店，非真实商户。所有信息仅用于功能演示。", SEED_KNOWLEDGE),
                ("store-b", "青禾咖啡", "第二个演示门店，非真实商户；菜单与营业时间独立配置，仅用于多门店演示。", STORE_B_KNOWLEDGE),
            ):
                if conn.execute("SELECT id FROM stores WHERE id=?", (store_id,)).fetchone():
                    continue
                conn.execute(
                    "INSERT INTO stores(id,name,description,is_demo,published_version,draft_version,created_at,updated_at) VALUES(?,?,?,1,1,1,?,?)",
                    (store_id, name, description, timestamp, timestamp),
                )
                for item in items:
                    self._insert_knowledge(conn, store_id, item, "published", 1, timestamp)

    @staticmethod
    def _insert_knowledge(conn: sqlite3.Connection, store_id: str, item: dict, status: str,
                          version: int, timestamp: str, knowledge_id: str | None = None,
                          supersedes_id: str | None = None, source_conversation_id: str | None = None,
                          source_correction_id: str | None = None) -> str:
        kid = knowledge_id or new_id("k")
        conn.execute(
            "INSERT INTO knowledge(id,store_id,title,content,category,keywords,status,version,created_at,updated_at,published_at,supersedes_id,source_conversation_id,source_correction_id,expires_at,conflict_key) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (kid, store_id, item["title"], item["content"], item["category"], json.dumps(item.get("keywords", []), ensure_ascii=False),
             status, version, timestamp, timestamp, timestamp if status == "published" else None, supersedes_id,
             source_conversation_id, source_correction_id, item.get("expires_at"), item.get("conflict_key")),
        )
        return kid

    @staticmethod
    def _knowledge_dict(row: sqlite3.Row) -> dict:
        item = dict(row)
        item["keywords"] = json.loads(item["keywords"])
        item["store_id"] = item["store_id"]
        return item

    @staticmethod
    def _fetch_knowledge(conn: sqlite3.Connection, kid: str) -> dict:
        return Database._knowledge_dict(conn.execute("SELECT * FROM knowledge WHERE id=?", (kid,)).fetchone())

    def _store(self, conn: sqlite3.Connection, store_id: str) -> sqlite3.Row:
        row = conn.execute("SELECT * FROM stores WHERE id=?", (store_id,)).fetchone()
        if not row:
            raise KeyError(store_id)
        return row

    def require_store(self, store_id: str) -> None:
        with self.connect() as conn:
            self._store(conn, store_id)

    def list_stores(self) -> list[dict]:
        with self.connect() as conn:
            return [dict(row) for row in conn.execute("SELECT * FROM stores ORDER BY CASE WHEN id='store-demo' THEN 0 ELSE 1 END, id")]

    def get_store(self, store_id: str = "store-demo") -> dict:
        with self.connect() as conn:
            result = dict(self._store(conn, store_id))
            result["is_demo"] = bool(result["is_demo"])
            result["draft_count"] = conn.execute("SELECT COUNT(*) FROM knowledge WHERE store_id=? AND status='draft'", (store_id,)).fetchone()[0]
            result["published_count"] = conn.execute("SELECT COUNT(*) FROM knowledge WHERE store_id=? AND status='published'", (store_id,)).fetchone()[0]
            result["imported_metric_count"] = conn.execute("SELECT COUNT(*) FROM business_metrics WHERE store_id=?", (store_id,)).fetchone()[0]
            return result

    def list_knowledge(self, store_id: str = "store-demo", status: str | None = None) -> list[dict]:
        query = "SELECT * FROM knowledge WHERE store_id=?"
        params: tuple = (store_id,)
        if status:
            query += " AND status=?"
            params += (status,)
        else:
            query += " AND status IN ('draft','published')"
        query += " ORDER BY status, version DESC, updated_at DESC"
        with self.connect() as conn:
            self._store(conn, store_id)
            return [self._knowledge_dict(row) for row in conn.execute(query, params).fetchall()]

    @staticmethod
    def _active_conflicts(conn: sqlite3.Connection, store_id: str) -> list[dict]:
        rows = conn.execute(
            "SELECT * FROM knowledge WHERE store_id=? AND status IN ('draft','published') AND conflict_key IS NOT NULL AND conflict_key != '' ORDER BY conflict_key, version",
            (store_id,),
        ).fetchall()
        groups: dict[str, list[dict]] = {}
        for row in rows:
            groups.setdefault(row["conflict_key"], []).append(Database._knowledge_dict(row))
        return [
            {"conflict_key": key, "items": items}
            for key, items in groups.items() if len({item["content"] for item in items}) > 1
        ]

    def published_knowledge(self, store_id: str = "store-demo") -> list[dict]:
        """仅返回当前有效且无未解决冲突的线上事实。"""
        with self.connect() as conn:
            self._store(conn, store_id)
            rows = conn.execute("SELECT * FROM knowledge WHERE store_id=? AND status='published' ORDER BY version DESC, title", (store_id,)).fetchall()
            now = datetime.now(timezone.utc)
            valid = []
            conflict_groups = self._active_conflicts(conn, store_id)
            conflict_keys = {group["conflict_key"] for group in conflict_groups}
            for row in rows:
                item = self._knowledge_dict(row)
                try:
                    expiry = datetime.fromisoformat(item["expires_at"].replace("Z", "+00:00")) if item["expires_at"] else None
                    if expiry is not None:
                        if expiry.tzinfo is None:
                            expiry = expiry.replace(tzinfo=timezone.utc)
                        if expiry <= now:
                            continue
                except ValueError:
                    continue
                if item.get("conflict_key") and item["conflict_key"] in conflict_keys:
                    continue
                valid.append(item)
            return valid

    def create_knowledge(self, item: dict, store_id: str = "store-demo") -> dict:
        with self.transaction() as conn:
            store = self._store(conn, store_id)
            timestamp = now_iso()
            kid = self._insert_knowledge(conn, store_id, item, "draft", self._next_version(conn, store_id), timestamp)
            conn.execute("UPDATE stores SET draft_version=?, updated_at=? WHERE id=?", (store["draft_version"] + 1, timestamp, store_id))
            return self._fetch_knowledge(conn, kid)

    def update_knowledge(self, knowledge_id: str, updates: dict, store_id: str = "store-demo") -> dict | None:
        with self.transaction() as conn:
            self._store(conn, store_id)
            row = conn.execute("SELECT * FROM knowledge WHERE id=? AND store_id=?", (knowledge_id, store_id)).fetchone()
            if not row:
                return None
            if row["status"] == "published":
                store = self._store(conn, store_id)
                timestamp = now_iso()
                merged = self._knowledge_dict(row)
                merged.update({k: v for k, v in updates.items() if k != "change_note"})
                conn.execute("UPDATE stores SET draft_version=?, updated_at=? WHERE id=?", (store["draft_version"] + 1, timestamp, store_id))
                return self._fetch_knowledge(conn, self._insert_knowledge(
                    conn, store_id, merged, "draft", self._next_version(conn, store_id), timestamp, supersedes_id=knowledge_id,
                ))
            fields, values = [], []
            for key in ("title", "content", "category", "expires_at", "conflict_key"):
                if key in updates:
                    fields.append(f"{key}=?")
                    values.append(updates[key])
            if "keywords" in updates:
                fields.append("keywords=?")
                values.append(json.dumps(updates["keywords"], ensure_ascii=False))
            timestamp = now_iso()
            conn.execute("UPDATE stores SET draft_version=draft_version+1, updated_at=? WHERE id=?", (timestamp, store_id))
            fields.extend(["updated_at=?", "version=?"])
            values.extend([timestamp, self._next_version(conn, store_id), knowledge_id])
            conn.execute(f"UPDATE knowledge SET {', '.join(fields)} WHERE id=? AND store_id=?", values + [store_id])
            return self._fetch_knowledge(conn, knowledge_id)

    def conflicts(self, store_id: str = "store-demo") -> list[dict]:
        with self.connect() as conn:
            self._store(conn, store_id)
            return self._active_conflicts(conn, store_id)

    def knowledge_health(self, store_id: str = "store-demo") -> dict:
        with self.connect() as conn:
            self._store(conn, store_id)
            rows = [self._knowledge_dict(row) for row in conn.execute(
                "SELECT * FROM knowledge WHERE store_id=? AND status IN ('draft','published')", (store_id,),
            ).fetchall()]
            now = datetime.now(timezone.utc)
            expired = []
            invalid = []
            for item in rows:
                if not item.get("expires_at"):
                    continue
                try:
                    expiry = datetime.fromisoformat(item["expires_at"].replace("Z", "+00:00"))
                    if expiry.tzinfo is None:
                        expiry = expiry.replace(tzinfo=timezone.utc)
                    (expired if expiry <= now else []).append(item)
                except ValueError:
                    invalid.append(item)
            missing = [item for item in rows if item["category"] in {"hours", "menu", "address"} and not item.get("keywords")]
            conflicts = self._active_conflicts(conn, store_id)
            return {
                "store_id": store_id, "expired_count": len(expired), "conflict_count": len(conflicts),
                "missing_metadata_count": len(missing) + len(invalid), "invalid_expiry_count": len(invalid),
                "expired": [{"id": i["id"], "title": i["title"], "expires_at": i["expires_at"]} for i in expired],
                "conflicts": [{"conflict_key": g["conflict_key"], "knowledge_ids": [i["id"] for i in g["items"]]} for g in conflicts],
                "missing_metadata": [{"id": i["id"], "title": i["title"], "missing": "keywords" if i["category"] in {"hours", "menu", "address"} and not i.get("keywords") else "valid expires_at"} for i in missing + invalid],
                "policy": "过期或冲突知识不参与自动回答，需要店主更新或解决冲突后转人工。",
            }

    def publish(self, store_id: str = "store-demo") -> dict:
        with self.transaction() as conn:
            store = self._store(conn, store_id)
            conflicts = self._active_conflicts(conn, store_id)
            if conflicts:
                keys = ", ".join(group["conflict_key"] for group in conflicts)
                raise ValueError(f"存在知识冲突，发布前请解决 conflict_key：{keys}")
            drafts = conn.execute("SELECT id FROM knowledge WHERE store_id=? AND status='draft'", (store_id,)).fetchall()
            if not drafts:
                raise ValueError("没有可发布的草稿")
            next_version = store["published_version"] + 1
            timestamp = now_iso()
            # 原子切换线上快照，保留历史引用，已修改旧条目不复制。
            conn.execute(
                "INSERT INTO knowledge(id,store_id,title,content,category,keywords,status,version,created_at,updated_at,published_at,supersedes_id,source_conversation_id,source_correction_id,expires_at,conflict_key) "
                "SELECT 'k-' || lower(hex(randomblob(8))),store_id,title,content,category,keywords,'published',?,created_at,?,?,id,source_conversation_id,source_correction_id,expires_at,conflict_key FROM knowledge AS current "
                "WHERE current.store_id=? AND current.status='published' AND NOT EXISTS "
                "(SELECT 1 FROM knowledge AS draft WHERE draft.store_id=? AND draft.status='draft' AND draft.supersedes_id=current.id)",
                (next_version, timestamp, timestamp, store_id, store_id),
            )
            conn.execute("UPDATE knowledge SET status='historical', published_at=NULL WHERE store_id=? AND status='published' AND version < ?", (store_id, next_version))
            conn.execute("UPDATE knowledge SET status='published', published_at=?, version=? WHERE store_id=? AND status='draft'", (timestamp, next_version, store_id))
            conn.execute("UPDATE stores SET published_version=?, draft_version=?, updated_at=? WHERE id=?", (next_version, next_version, timestamp, store_id))
            return {"published_version": next_version, "draft_version": next_version,
                    "published_count": conn.execute("SELECT COUNT(*) FROM knowledge WHERE store_id=? AND status='published'", (store_id,)).fetchone()[0],
                    "message": f"门店 {store_id} 版本 {next_version} 已发布，旧版本保留历史记录。"}

    def _next_version(self, conn: sqlite3.Connection, store_id: str) -> int:
        return conn.execute("SELECT MAX(version) FROM knowledge WHERE store_id=?", (store_id,)).fetchone()[0] + 1

    def add_conversation(self, session_id: str, response: dict, store_id: str = "store-demo") -> None:
        with self.transaction() as conn:
            self._store(conn, store_id)
            conn.execute(
                "INSERT INTO conversations(id,session_id,store_id,question,answer,status,citations,answer_mode,engine,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                (response["id"], session_id, store_id, response["question"], response["answer"], response["status"],
                 json.dumps(response["citations"], ensure_ascii=False), response["mode"], response["engine"], response["created_at"]),
            )

    @staticmethod
    def _conversation_dict(row: sqlite3.Row) -> dict:
        item = dict(row)
        item["citations"] = json.loads(item["citations"])
        item.pop("engine")
        return item

    def list_conversations(self, store_id: str = "store-demo", limit: int = 100) -> list[dict]:
        with self.connect() as conn:
            self._store(conn, store_id)
            rows = conn.execute("SELECT * FROM conversations WHERE store_id=? ORDER BY created_at DESC LIMIT ?", (store_id, limit)).fetchall()
            return [self._conversation_dict(row) for row in rows]

    def get_conversation(self, conversation_id: str, store_id: str = "store-demo") -> dict | None:
        with self.connect() as conn:
            self._store(conn, store_id)
            row = conn.execute("SELECT * FROM conversations WHERE id=? AND store_id=?", (conversation_id, store_id)).fetchone()
            return self._conversation_dict(row) if row else None

    def create_correction(self, conversation_id: str, corrected_answer: str, note: str | None, store_id: str = "store-demo") -> dict:
        with self.transaction() as conn:
            self._store(conn, store_id)
            row = conn.execute("SELECT * FROM conversations WHERE id=? AND store_id=?", (conversation_id, store_id)).fetchone()
            if not row:
                raise KeyError(conversation_id)
            cid = new_id("c")
            conn.execute(
                "INSERT INTO corrections(id,conversation_id,store_id,question,original_answer,corrected_answer,note,status,created_at) VALUES(?,?,?,?,?,?,?,'pending',?)",
                (cid, conversation_id, store_id, row["question"], row["answer"], corrected_answer, note, now_iso()),
            )
            return self._get_correction(conn, cid)

    def list_corrections(self, store_id: str = "store-demo") -> list[dict]:
        with self.connect() as conn:
            self._store(conn, store_id)
            rows = conn.execute("SELECT * FROM corrections WHERE store_id=? ORDER BY created_at DESC", (store_id,)).fetchall()
            return [dict(row) for row in rows]

    def approve_correction(self, correction_id: str, store_id: str = "store-demo") -> dict:
        with self.transaction() as conn:
            self._store(conn, store_id)
            row = conn.execute("SELECT * FROM corrections WHERE id=? AND store_id=?", (correction_id, store_id)).fetchone()
            if not row:
                raise KeyError(correction_id)
            if row["status"] == "approved":
                return dict(row)
            from .grounding import risk_level
            level, _ = risk_level(row["corrected_answer"])
            if level in {"high", "blocked"}:
                raise ValueError("纠正内容涉及高风险确定承诺，不能批准为自动回答知识，请店主人工核实")
            timestamp = now_iso()
            kid = self._insert_knowledge(conn, store_id, {
                "title": f"店主纠正：{row['question'][:40]}", "content": row["corrected_answer"],
                "category": "other", "keywords": [row["question"]],
            }, "draft", self._next_version(conn, store_id), timestamp,
                source_conversation_id=row["conversation_id"], source_correction_id=correction_id)
            conn.execute("UPDATE corrections SET status='approved', approved_at=?, approved_knowledge_id=? WHERE id=?", (timestamp, kid, correction_id))
            conn.execute("UPDATE stores SET updated_at=? WHERE id=?", (timestamp, store_id))
            return self._get_correction(conn, correction_id)

    @staticmethod
    def _get_correction(conn: sqlite3.Connection, cid: str) -> dict:
        return dict(conn.execute("SELECT * FROM corrections WHERE id=?", (cid,)).fetchone())

    def delete_session(self, session_id: str, store_id: str = "store-demo") -> int:
        with self.transaction() as conn:
            self._store(conn, store_id)
            ids = [row["id"] for row in conn.execute("SELECT id FROM conversations WHERE session_id=? AND store_id=?", (session_id, store_id)).fetchall()]
            if not ids:
                return 0
            placeholders = ",".join("?" for _ in ids)
            conn.execute(f"DELETE FROM knowledge WHERE status='draft' AND store_id=? AND (source_conversation_id IN ({placeholders}) OR source_correction_id IN (SELECT id FROM corrections WHERE conversation_id IN ({placeholders})))", [store_id] + ids + ids)
            conn.execute(f"UPDATE knowledge SET source_correction_id=NULL, source_conversation_id=NULL WHERE store_id=? AND (source_conversation_id IN ({placeholders}) OR source_correction_id IN (SELECT id FROM corrections WHERE conversation_id IN ({placeholders})))", [store_id] + ids + ids)
            conn.execute(f"UPDATE corrections SET approved_knowledge_id=NULL WHERE conversation_id IN ({placeholders})", ids)
            conn.execute(f"DELETE FROM corrections WHERE store_id=? AND conversation_id IN ({placeholders})", [store_id] + ids)
            conn.execute("DELETE FROM conversations WHERE store_id=? AND session_id=?", (store_id, session_id))
            return len(ids)

    def stats(self, store_id: str = "store-demo") -> dict:
        with self.connect() as conn:
            self._store(conn, store_id)
            return {
                "total_questions": conn.execute("SELECT COUNT(*) FROM conversations WHERE store_id=?", (store_id,)).fetchone()[0],
                "human_handled": conn.execute("SELECT COUNT(*) FROM conversations WHERE store_id=? AND status IN ('needs_human','blocked','error')", (store_id,)).fetchone()[0],
                "pending_corrections": conn.execute("SELECT COUNT(*) FROM corrections WHERE store_id=? AND status='pending'", (store_id,)).fetchone()[0],
            }

    def import_business_rows(self, store_id: str, rows: list[dict]) -> int:
        """全量校验后原子写入；相同门店/日期/单品覆盖，避免重复计数。"""
        with self.transaction() as conn:
            self._store(conn, store_id)
            timestamp = now_iso()
            for row in rows:
                revenue = format(row["revenue"], ".2f")
                metric_id = conn.execute(
                    "INSERT INTO business_metrics(id,store_id,date,orders,revenue,item,imported_at) VALUES(?,?,?,?,?,?,?) "
                    "ON CONFLICT(store_id,date,item) DO UPDATE SET orders=excluded.orders,revenue=excluded.revenue,imported_at=excluded.imported_at RETURNING id",
                    (new_id("m"), store_id, row["date"], row["orders"], revenue, row["item"], timestamp),
                ).fetchone()[0]
                if row["rating"] is not None or row["review"]:
                    conn.execute("DELETE FROM reviews WHERE metric_id=?", (metric_id,))
                if row["rating"] is not None:
                    conn.execute(
                        "INSERT INTO reviews(id,store_id,metric_id,date,item,rating,review,imported_at) VALUES(?,?,?,?,?,?,?,?)",
                        (new_id("r"), store_id, metric_id, row["date"], row["item"], row["rating"], row["review"], timestamp),
                    )
            conn.execute("UPDATE stores SET updated_at=? WHERE id=?", (timestamp, store_id))
            return len(rows)

    def business_metrics(self, store_id: str = "store-demo") -> list[dict]:
        with self.connect() as conn:
            self._store(conn, store_id)
            return [dict(row) for row in conn.execute("SELECT * FROM business_metrics WHERE store_id=? ORDER BY date, item", (store_id,)).fetchall()]

    def business_reviews(self, store_id: str = "store-demo") -> list[dict]:
        with self.connect() as conn:
            self._store(conn, store_id)
            return [dict(row) for row in conn.execute("SELECT * FROM reviews WHERE store_id=? ORDER BY date, item", (store_id,)).fetchall()]
