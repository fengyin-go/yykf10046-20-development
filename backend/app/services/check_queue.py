"""待核队列领域服务：缺读入证明的纠错申请在此保留入口，回执核对后转正式纠错。

通用动作路由已用 ``store.edit("check_queue")`` 开启事务，这里只操作活动活列表，
跨模块（凭单/训练成员/反馈/审计）写入通过凭单引擎的 ``cross_transaction`` 并入同一事务。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services.voucher import voucher_service
from app.store import store


class CheckQueueService(BaseModuleService):
    MODULE = "check_queue"
    ENTITY = "待核记录"
    OPERATION_TERM = "核对办理"
    LIST_FIELDS = [
        "凭单编号", "模型版本", "案例编号", "待核编号", "标签身份", "标签版本",
        "训练时标签值", "申请正确类别", "待核原因", "申请人", "申请时间",
        "登记编号", "负责人", "附注",
    ]
    REQUIRED_FIELDS = ["凭单编号", "模型版本", "案例编号"]
    STATUS_ORDER = ["待核", "已可办理", "已转纠错", "已驳回"]
    ACTION_RULES = {
        "核对办理": "已转纠错",
        "驳回待核": "已驳回",
        "标记可办理": "已可办理",
    }
    NEGATIVE_ACTIONS = ["驳回待核"]

    def _run_action(
        self, entry_id: int, action: str, values: dict[str, Any] | None = None
    ) -> tuple[dict[str, Any] | None, str]:
        check = store.find(self.MODULE, entry_id)
        if check is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        if action not in self.ACTION_RULES:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"

        member_key = check.get("成员身份")

        if action == "核对办理":
            result = voucher_service.member_action(
                member_key, "办理待核", values or {}, operator=check.get("申请人")
            )
            if not result.get("ok"):
                # 业务未办成（如回执仍未送达）：返回 None 让标准动作信封 ok=false，
                # 前端在页脚展示原因；事务仍会提交已登记的状态，不产生纠错。
                return None, result["message"]
            latest = store.find(self.MODULE, entry_id) or check
            return latest, result["message"]

        if action == "驳回待核":
            reason = str((values or {}).get("原因") or "核对不通过")
            check["status"] = "已驳回"
            check["pending"] = False
            check["abnormal"] = True
            check["附注"] = (check.get("附注", "") + f"；已驳回：{reason}").strip("；")
            if member_key:
                voucher_service.mark_member_rejected(member_key, reason)
            return check, "待核记录已驳回，不生成纠错"

        # 标记可办理：仅当成员回执已证明。
        _, member = voucher_service.find_member(member_key) if member_key else (None, None)
        if member is None or member.get("回执状态") != "已送达":
            return check, "回执尚未送达，暂不能标记为可办理"
        check["status"] = "已可办理"
        check["pending"] = True
        check["abnormal"] = False
        return check, "待核记录已标记为可办理"
