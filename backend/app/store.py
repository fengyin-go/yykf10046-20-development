"""Durable module records; a write transaction holds its snapshot through validation."""

from contextlib import closing, contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import sqlite3
from typing import Any

from app.seed import SEED_ROWS


@dataclass
class _Tx:
    """一次写事务的活动状态：主模块活列表 + 额外登记的跨模块活列表。"""

    db: sqlite3.Connection
    primary: str
    records: list[dict[str, Any]]
    extra: dict[str, list[dict[str, Any]]] = field(default_factory=dict)

    def table(self, module: str, reader) -> list[dict[str, Any]]:
        if module == self.primary:
            return self.records
        if module in self.extra:
            return self.extra[module]
        rows = reader(self.db, module)
        self.extra[module] = rows
        return rows

    def flush(self) -> None:
        writes = [(self.primary, self.records), *self.extra.items()]
        for name, rows in writes:
            self.db.execute(
                "UPDATE modules SET records=? WHERE name=?",
                (json.dumps(rows, ensure_ascii=False), name),
            )


class Store:
    def __init__(self):
        self.path = Path(os.environ.get("WORKBENCH_DB", "runtime/workbench.sqlite3"))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.active: ContextVar[_Tx | None] = ContextVar("workbench_transaction", default=None)
        with closing(self.connect()) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS modules (name TEXT PRIMARY KEY, records TEXT NOT NULL)"
            )
            db.executemany(
                "INSERT OR IGNORE INTO modules VALUES (?,?)",
                [
                    (name, json.dumps(rows, ensure_ascii=False))
                    for name, rows in SEED_ROWS.items()
                ],
            )

    def connect(self):
        return sqlite3.connect(self.path, timeout=10)

    @contextmanager
    def edit(self, module: str, extra_modules: tuple[str, ...] = ()):
        """单模块写事务（通用动作/登记使用）；可顺带登记跨模块活列表一起落库。"""
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            records = self.read(db, module)
            tx = _Tx(db=db, primary=module, records=records)
            for name in extra_modules:
                if name != module:
                    tx.extra[name] = self.read(db, name)
            token = self.active.set(tx)
            try:
                yield tx
                tx.flush()
            finally:
                self.active.reset(token)

    @contextmanager
    def transaction(self, *modules: str):
        """独立的多模块写事务：产出 ``{模块名: 行列表}`` 活引用，退出时原子落库。"""
        if not modules:
            raise ValueError("transaction 至少需要一个模块")
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            tables = {name: self.read(db, name) for name in modules}
            tx = _Tx(
                db=db,
                primary=modules[0],
                records=tables[modules[0]],
                extra={name: tables[name] for name in modules[1:]},
            )
            token = self.active.set(tx)
            try:
                yield tables
                tx.flush()
            finally:
                self.active.reset(token)

    @contextmanager
    def cross_transaction(self, *modules: str):
        """在已有写事务内复用同一连接扩展模块；无活动事务时退化为独立事务。

        通用 ``run_action`` 已用 ``edit(主模块)`` 开启事务，领域引擎再需要写
        其他模块时必须走这里，避免第二条连接 ``BEGIN IMMEDIATE`` 造成 database locked。
        嵌套使用时内层不提交，全部由最外层 ``edit/transaction`` 统一落库。
        """
        tx = self.active.get()
        if tx is None:
            with self.transaction(*modules) as tables:
                yield tables
            return
        tables: dict[str, list[dict[str, Any]]] = {}
        for name in modules:
            tables[name] = tx.table(name, self.read)
        yield tables

    @staticmethod
    def read(db, module):
        row = db.execute(
            "SELECT records FROM modules WHERE name=?", (module,)
        ).fetchone()
        return json.loads(row[0]) if row else []

    def module_names(self):
        return sorted(SEED_ROWS)

    def rows(self, module):
        tx = self.active.get()
        if tx is not None:
            if module == tx.primary:
                return tx.records
            if module in tx.extra:
                return tx.extra[module]
            return self.read(tx.db, module)
        with closing(self.connect()) as db:
            return self.read(db, module)

    def find(self, module, entry_id):
        return next((row for row in self.rows(module) if row["id"] == entry_id), None)

    def overview(self):
        with closing(self.connect()) as db:
            modules = []
            for key, encoded in db.execute(
                "SELECT name, records FROM modules ORDER BY name"
            ):
                rows = json.loads(encoded)
                modules.append(
                    dict(
                        name=key,
                        created=len(rows),
                        pending=sum(bool(r.get("pending")) for r in rows),
                        abnormal=sum(bool(r.get("abnormal")) for r in rows),
                    )
                )
        cards = [{"label": "业务模块", "value": len(modules)}]
        for field, label in [
            ("created", "记录总数"),
            ("pending", "待处理"),
            ("abnormal", "异常量"),
        ]:
            cards.append({"label": label, "value": sum(row[field] for row in modules)})
        return {"cards": cards, "modules": modules}


store = Store()
