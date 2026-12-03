"""训练成员登记领域服务：模型版本实际领取/读入的标注成员台账。

通用查询/登记走基类；行上的回执与纠错动作委托给预测采样凭单领域引擎，
保证训练成员台账与凭单快照在同一套状态规则、同一个事务内更新。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services.voucher import voucher_service
from app.store import store


class TrainingMemberService(BaseModuleService):
    MODULE = "training_member"
    ENTITY = "训练成员"
    OPERATION_TERM = "登记训练成员"
    LIST_FIELDS = [
        "member_key", "模型版本", "案例编号", "收集渠道", "标签身份", "标签版本",
        "训练时标签值", "领取状态", "回执状态", "核验状态", "采用状态", "纠错状态",
    ]
    REQUIRED_FIELDS = ["member_key", "模型版本", "案例编号"]
    STATUS_ORDER = ["待核", "已核对", "已归档"]
    ACTION_RULES = {
        "领取成员": "待核",
        "暂停回包": "待核",
        "送达回执": "待核",
        "核对采用": "已核对",
    }
    NEGATIVE_ACTIONS = ["暂停回包"]

    def _run_action(
        self, entry_id: int, action: str, values: dict[str, Any] | None = None
    ) -> tuple[dict[str, Any] | None, str]:
        row = store.find(self.MODULE, entry_id)
        if row is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        member_key = row.get("member_key")
        if not member_key:
            return None, "训练成员缺少 member_key，无法关联采样凭单"
        # 引擎通过 cross_transaction 并入基类 run_action 已开启的本模块事务，
        # 并把同步后的台账字段写回同一活列表对象。
        result = voucher_service.member_action(member_key, action, values or {})
        if not result.get("ok"):
            # 闸门未通过（如回执未达就核对采用）：标准动作信封返回 ok=false 并展示原因。
            return None, result["message"]
        latest = store.find(self.MODULE, entry_id) or row
        if action == "核对采用":
            latest["status"] = "已核对"
            latest["pending"] = False
        elif action in self.NEGATIVE_ACTIONS:
            latest["status"] = "待核"
            latest["pending"] = True
            latest["abnormal"] = True
        else:
            latest["status"] = "待核"
            latest["pending"] = True
        return latest, result["message"]
