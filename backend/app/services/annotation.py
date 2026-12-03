"""标注样本领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。

额外提供「更正标签」动作：管理员修订现用标签时保留标签身份并追加标签版本历史，
预测采样凭单里的训练时点快照不受影响。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.services.base import BaseModuleService
from app.store import store

LABEL_VALUE_KEYS = ["新标签值", "新标签", "标签类别", "正确类别", "标注类别"]


def _pick_label_value(values: dict[str, Any] | None) -> str:
    values = values or {}
    for key in LABEL_VALUE_KEYS:
        value = values.get(key)
        if value is not None and str(value).strip():
            return str(value).strip()
    return ""


class AnnotationService(BaseModuleService):
    MODULE = "annotation"
    ENTITY = "标注样本"
    OPERATION_TERM = "确认标注"
    ACTION_HOLD = None
    LIST_FIELDS = ["案例编号", "标注类别", "标注人员", "标注日期", "登记编号", "负责人", "附注"]
    REQUIRED_FIELDS = ["案例编号", "标注类别", "标注人员"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {
        "确认标注": "已确认",
        "提交确认": "待确认",
        "撤回记录": "已撤回",
        "更正标签": "已确认",
    }
    NEGATIVE_ACTIONS = ["撤回记录"]

    def revise_label(
        self, entry_id: int, values: dict[str, Any]
    ) -> tuple[dict[str, Any] | None, str]:
        new_value = _pick_label_value(values)
        if not new_value:
            return None, "缺少新标签值（values.新标签 / values.新标签值 / values.正确类别）"
        reason = str(values.get("原因") or values.get("remark") or "管理员更正标签")
        operator = str(values.get("操作人") or values.get("operator") or "管理员")
        with store.cross_transaction("annotation", "audit") as tables:
            rows = tables["annotation"]
            row = next((r for r in rows if r.get("id") == entry_id), None)
            if row is None:
                return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
            old_value = str(row.get("标注类别", ""))
            if old_value == new_value:
                return row, f"标签仍为「{new_value}」，未产生新版本"
            history = row.setdefault("标签历史", [])
            next_version = self._next_label_version(row, history)
            history.append({
                "标签版本": next_version,
                "标签值": new_value,
                "来源": "管理员更正",
                "操作人": operator,
                "生效时间": datetime.now().strftime("%Y-%m-%d %H:%M"),
                "说明": reason,
                "更正前值": old_value,
            })
            row["标注类别"] = new_value
            row["标签版本"] = next_version
            row["status"] = "已确认"
            row["pending"] = False
            row["abnormal"] = False
            audit_rows = tables["audit"]
            audit_id = max((int(r.get("id", 0)) for r in audit_rows), default=0) + 1
            audit_rows.append({
                "id": audit_id,
                "status": "已确认",
                "pending": False,
                "abnormal": False,
                "操作时间": datetime.now().strftime("%Y-%m-%d %H:%M"),
                "操作类型": "更正标签",
                "操作人员": operator,
                "影响范围": f"{row.get('标签身份', row.get('案例编号'))}@{next_version}（{row.get('案例编号')}）",
                "登记编号": f"AUDI-LABEL-{audit_id:04d}",
                "负责人": operator,
                "附注": f"标签由「{old_value}」更正为「{new_value}」；旧版本仍可经预测采样凭单追溯",
            })
        return row, (
            f"标签已更正为「{new_value}」：标签身份 {row.get('标签身份', row.get('案例编号'))} "
            f"保留，新版本 {next_version} 已入历史；旧模型凭单仍可查训练时旧值"
        )

    @staticmethod
    def _next_label_version(row: dict[str, Any], history: list[dict[str, Any]]) -> str:
        import re

        candidates: list[int] = []
        for source in [row.get("标签版本", ""), *[h.get("标签版本", "") for h in history]]:
            match = re.search(r"v(\d+)", str(source or ""), flags=re.IGNORECASE)
            if match:
                candidates.append(int(match.group(1)))
        return f"v{max(candidates, default=0) + 1}"

    def _run_action(
        self, entry_id: int, action: str, values: dict[str, Any] | None = None
    ) -> tuple[dict[str, Any] | None, str]:
        if action == "更正标签":
            return self.revise_label(entry_id, values or {})
        return super()._run_action(entry_id, action, values)
