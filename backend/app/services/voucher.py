"""预测采样凭单领域服务。

凭单把「一笔预测」锚定到「产生它的模型版本」，并列出该版本训练时实际读入的
标注成员及其标签版本快照。核心规则：

1. 追溯依据只来自预测行上的模型版本；凭单成员快照在出具时固化训练时点的标签值，
   现用标签之后被修订，凭单仍展示训练前的真实值。
2. 案例身份（案例编号 + 渠道）与标签身份（标签身份 + 标签版本）分开识别；
   同文的甲/乙两案编号不同，只有凭单实际列出的成员才有办理资格。
3. 成员回执是“模型确实读到该件”的证明：已领取但回执中断/未达时，
   发起纠错只登记待核队列（保留待核入口），不产生正式纠错；
   迟到回执送达并核对后，才允许针对该旧成员发起正式纠错。
4. 纠错记录严格绑定 member_key / 标签身份 / 标签版本，v2 与 v3 各自只能
   办理自己凭单证明的成员，不能跨版本、跨案例（如同文乙案）误发。
"""
from __future__ import annotations

import copy
from datetime import datetime
from typing import Any

from app.scenario_data import (
    CHECK_QUEUE_CONVERTED,
    CHECK_QUEUE_PENDING,
    CHECK_QUEUE_READY,
    CHECK_QUEUE_REJECTED,
    CHECK_PENDING,
    CHECK_REJECTED,
    CHECK_VERIFIED,
    CLAIM_DONE,
    CLAIM_NONE,
    CORRECT_DONE,
    CORRECT_NONE,
    CORRECT_PENDING,
    RECEIPT_ARRIVED,
    RECEIPT_INTERRUPTED,
    RECEIPT_NONE,
    RECEIPT_PENDING,
    ADOPT_CONFIRMED,
    ADOPT_PENDING,
    scenario_module_rows,
)
from app.services.base import BaseModuleService
from app.store import store

# 查询参数别名：验收脚本可能用中文或英文键。
FILTER_ALIASES: dict[str, list[str]] = {
    "case_no": ["案例编号", "case_no", "case"],
    "model_version": ["模型版本", "model_version", "version"],
    "voucher_no": ["凭单编号", "voucher_no"],
    "verify_status": ["核验状态", "verify_status"],
    "receipt_status": ["回执状态", "receipt_status"],
    "claim_status": ["领取状态", "claim_status"],
    "correct_status": ["纠错状态", "correct_status"],
    "label_id": ["标签身份", "label_id"],
    "label_version": ["标签版本", "label_version"],
    "proof": ["读入证明", "proof"],
}

CORRECT_LABEL_KEYS = ["正确类别", "新标签值", "新标签", "标签类别", "标注类别"]


def now_text() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def today_text() -> str:
    return datetime.now().strftime("%Y-%m-%d")


def _norm_filters(raw: dict[str, Any] | None) -> dict[str, str]:
    """把任意查询参数归一化为标准过滤键 → 期望值。"""
    normalized: dict[str, str] = {}
    for standard, aliases in FILTER_ALIASES.items():
        for key in aliases:
            if raw and key in raw and str(raw[key]).strip():
                normalized[standard] = str(raw[key]).strip()
                break
    return normalized


# 归一化后的标准过滤键 → 成员视图上的实际字段名（成员快照以中文业务字段为主）。
FILTER_ROW_KEYS: dict[str, str] = {
    "case_no": "案例编号",
    "model_version": "模型版本",
    "voucher_no": "凭单编号",
    "verify_status": "核验状态",
    "receipt_status": "回执状态",
    "claim_status": "领取状态",
    "correct_status": "纠错状态",
    "label_id": "标签身份",
    "label_version": "标签版本",
    "proof": "读入证明",
}


def _matches(value: Any, expected: str) -> bool:
    if expected in ("true", "True", "1", "是"):
        return bool(value) is True or str(value).lower() == "true"
    if expected in ("false", "False", "0", "否"):
        return bool(value) is False
    return expected.casefold() in str(value if value is not None else "").casefold()


def _apply_filters(items: list[dict[str, Any]], filters: dict[str, str]) -> list[dict[str, Any]]:
    for standard, expected in filters.items():
        row_key = FILTER_ROW_KEYS.get(standard, standard)
        items = [row for row in items if _matches(row.get(row_key), expected)]
    return items


class VoucherService(BaseModuleService):
    MODULE = "voucher"
    ENTITY = "预测采样凭单"
    OPERATION_TERM = "出具凭单"
    LIST_FIELDS = [
        "凭单编号", "预测编号", "模型版本", "出具时间", "采样成员数",
        "核验状态", "登记编号", "负责人", "附注",
    ]
    REQUIRED_FIELDS = ["凭单编号", "预测编号", "模型版本"]
    STATUS_ORDER = ["草稿", "已出具", "待核", "已核对", "已归档"]
    ACTION_RULES = {
        "出具凭单": "已出具",
        "标记待核": "待核",
        "核对凭单": "已核对",
        "归档凭单": "已归档",
    }
    NEGATIVE_ACTIONS = ["归档凭单"]

    # 通用动作信封 /api/voucher/{id}/actions 也可驱动成员级流程：
    # 动作名属于成员生命周期/纠错时，按 values.member_key（或唯一成员/案例编号）分派。
    MEMBER_ACTIONS = {
        "领取成员", "训练领取", "暂停回包", "恢复回包",
        "送达回执", "回执到达", "确认回执",
        "核对采用", "核对",
        "发起纠错", "纠错", "办理待核", "核对办理",
    }

    def _run_action(
        self, entry_id: int, action: str, values: dict[str, Any] | None = None
    ) -> tuple[dict[str, Any] | None, str]:
        voucher = store.find(self.MODULE, entry_id)
        if voucher is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        values = values or {}
        if action in self.MEMBER_ACTIONS:
            key = values.get("member_key") or values.get("成员身份") or values.get("memberKey")
            if not key:
                case_no = values.get("案例编号") or values.get("case_no")
                if case_no:
                    matched = [
                        m for m in voucher.get("成员", [])
                        if str(m.get("案例编号", "")) == str(case_no)
                    ]
                    key = matched[0].get("member_key") if matched else None
                elif len(voucher.get("成员", [])) == 1:
                    key = voucher["成员"][0].get("member_key")
            if not key:
                return None, "凭单含多个成员，请在 values 中提供 member_key（成员身份）后再执行该动作"
            result = self.member_action(
                str(key), action, values,
                operator=str(values.get("操作人") or values.get("operator") or "分析员"),
            )
            if not result.get("ok"):
                return None, result["message"]
            entry = result.get("entry")
            return entry if isinstance(entry, dict) else voucher, result["message"]
        return super()._run_action(entry_id, action, values)

    # ------------------------------------------------------------ 读取与解析

    def get_by_prediction_ref(self, ref: str | int) -> dict[str, Any] | None:
        prediction = self.find_prediction(ref)
        if prediction is None:
            return None
        return self.voucher_for_prediction(prediction)

    def find_prediction(self, ref: str | int) -> dict[str, Any] | None:
        rows = store.rows("prediction")
        if isinstance(ref, int) or (isinstance(ref, str) and ref.isdigit()):
            row = store.find("prediction", int(ref))
            if row:
                return row
        text = str(ref)
        for row in rows:
            if text in (
                str(row.get("登记编号", "")),
                str(row.get("预测标识", "")),
                str(row.get("案例编号", "")),
            ):
                return row
        return None

    def find_model(self, ref: str | None) -> dict[str, Any] | None:
        if not ref:
            return None
        text = str(ref)
        for row in store.rows("model"):
            if text in (
                str(row.get("版本号", "")),
                str(row.get("版本标识", "")),
                str(row.get("登记编号", "")),
            ):
                return row
        return None

    def voucher_for_prediction(self, prediction: dict[str, Any]) -> dict[str, Any] | None:
        pred_id = prediction.get("id")
        pred_no = str(prediction.get("登记编号", ""))
        for voucher in store.rows("voucher"):
            if voucher.get("预测id") == pred_id:
                return voucher
            if pred_no and str(voucher.get("预测编号", "")) == pred_no:
                return voucher
        return None

    def iter_member_views(self) -> list[dict[str, Any]]:
        """把所有凭单的内嵌成员摊平，并补齐当前标签值等实时信息。"""
        annotations = store.rows("annotation")
        views: list[dict[str, Any]] = []
        for voucher in store.rows("voucher"):
            for member in voucher.get("成员", []):
                views.append(self.member_view(voucher, member, annotations))
        return views

    def member_view(
        self,
        voucher: dict[str, Any],
        member: dict[str, Any],
        annotations: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        annotations = annotations if annotations is not None else store.rows("annotation")
        annotation = self._find_annotation(member, annotations)
        view = dict(member)
        view["voucher_id"] = voucher.get("id")
        view["voucher_no"] = voucher.get("凭单编号")
        view["prediction_id"] = voucher.get("预测id")
        view["prediction_no"] = voucher.get("预测编号")
        view["voucher_status"] = voucher.get("status")
        # 现用标签实时值：标签被管理员更正后这里会变，快照字段保持训练前值。
        if annotation is not None:
            view["当前标签值"] = annotation.get("标注类别", member.get("训练时标签值"))
            view["当前标签版本"] = annotation.get("标签版本", member.get("标签版本"))
            view["标注记录现状"] = {
                "id": annotation.get("id"),
                "status": annotation.get("status"),
                "标签身份": annotation.get("标签身份"),
                "标签版本": annotation.get("标签版本"),
                "标签值": annotation.get("标注类别"),
            }
        else:
            view.setdefault("当前标签值", member.get("训练时标签值"))
            view.setdefault("当前标签版本", member.get("标签版本"))
        view["读入已证明"] = bool(member.get("读入证明")) and member.get("回执状态") == RECEIPT_ARRIVED
        return view

    def _find_annotation(
        self, member: dict[str, Any], annotations: list[dict[str, Any]]
    ) -> dict[str, Any] | None:
        ann_id = member.get("标注记录id")
        if ann_id is not None:
            for row in annotations:
                if row.get("id") == ann_id:
                    return row
        for row in annotations:
            if (
                str(row.get("案例编号", "")) == str(member.get("案例编号", ""))
                and (not member.get("标签身份") or row.get("标签身份") == member.get("标签身份"))
            ):
                return row
        for row in annotations:
            if str(row.get("案例编号", "")) == str(member.get("案例编号", "")):
                return row
        return None

    def query_members(self, raw_filters: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        filters = _norm_filters(raw_filters)
        items = self.iter_member_views()
        return _apply_filters(items, filters)

    def members_of_voucher(self, voucher_id: int, raw_filters: dict[str, Any] | None = None):
        voucher = store.find(self.MODULE, voucher_id)
        if voucher is None:
            return None
        filters = _norm_filters(raw_filters)
        annotations = store.rows("annotation")
        items = [self.member_view(voucher, m, annotations) for m in voucher.get("成员", [])]
        items = _apply_filters(items, filters)
        return voucher, items

    def find_member(self, member_key: str) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
        """返回 (凭单, 成员快照)；成员键全局唯一。"""
        for voucher in store.rows("voucher"):
            for member in voucher.get("成员", []):
                if member.get("member_key") == member_key:
                    return voucher, member
        return None, None

    def member_detail(self, member_key: str) -> dict[str, Any] | None:
        voucher, member = self.find_member(member_key)
        if member is None:
            return None
        annotations = store.rows("annotation")
        annotation = self._find_annotation(member, annotations)
        case_row = next(
            (row for row in store.rows("case") if row.get("登记编号") == member.get("案例编号")),
            None,
        )
        checks = [
            row for row in store.rows("check_queue") if row.get("成员身份") == member_key
        ]
        corrections = [
            row for row in store.rows("feedback") if row.get("成员身份") == member_key
        ]
        detail = self.member_view(voucher, member, annotations)
        detail["voucher"] = {
            "id": voucher.get("id"),
            "凭单编号": voucher.get("凭单编号"),
            "预测编号": voucher.get("预测编号"),
            "模型版本": voucher.get("模型版本"),
            "模型登记编号": voucher.get("模型登记编号"),
            "追溯依据": voucher.get("追溯依据"),
            "status": voucher.get("status"),
        }
        detail["case"] = case_row
        detail["annotation"] = annotation
        detail["label_versions"] = (annotation or {}).get("标签历史", [])
        detail["checks"] = checks
        detail["corrections"] = corrections
        return detail

    # ------------------------------------------------------------ 凭单出具

    def issue_voucher(
        self,
        prediction_ref: str | int | None = None,
        model_version: str | None = None,
        *,
        values: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        values = values or {}
        ref = prediction_ref if prediction_ref is not None else values.get("预测id") or values.get("预测编号")
        prediction = self.find_prediction(ref) if ref is not None else None
        if prediction is None:
            return None, f"未找到预测记录：{ref}，无法出具采样凭单"
        existing = self.voucher_for_prediction(prediction)
        if existing is not None:
            return existing, f"预测 {prediction.get('登记编号')} 的采样凭单 {existing.get('凭单编号')} 已存在"

        version = model_version or values.get("模型版本") or prediction.get("模型版本")
        model = self.find_model(version)
        version_text = str(model.get("版本号") if model else version or "未知版本")

        with store.cross_transaction("voucher", "training_member") as tables:
            vouchers = tables["voucher"]
            registry = tables["training_member"]
            new_id = max((int(r.get("id", 0)) for r in vouchers), default=0) + 1
            voucher_no = f"VOUCH-{version_text}-P{prediction.get('id')}"
            members = self._build_members_for_issue(
                tables, prediction, model, version_text, voucher_no
            )
            proven = all(m.get("读入证明") for m in members) if members else False
            voucher = {
                "id": new_id,
                "status": "已核对" if proven else "待核",
                "pending": not proven,
                "abnormal": not proven,
                "凭单编号": voucher_no,
                "预测编号": prediction.get("登记编号", ""),
                "预测id": prediction.get("id"),
                "模型版本": version_text,
                "模型登记编号": (model or {}).get("登记编号", ""),
                "出具时间": now_text(),
                "采样成员数": len(members),
                "核验状态": CHECK_VERIFIED if proven else CHECK_PENDING,
                "证明成员数": sum(1 for m in members if m.get("读入证明")),
                "登记编号": voucher_no,
                "负责人": "归因核对台",
                "附注": values.get("remark") or "按预测所属模型版本的训练成员登记出具",
                "追溯依据": (
                    f"本凭单依据预测 {prediction.get('登记编号')} 实际使用的模型版本 "
                    f"{version_text}（{(model or {}).get('登记编号', '未登记')}）训练成员登记出具。"
                ),
                "成员": members,
            }
            vouchers.append(voucher)
            for member in members:
                if not any(r.get("member_key") == member["member_key"] for r in registry):
                    registry.append(dict(member))
        return voucher, f"采样凭单 {voucher_no} 已出具，共登记 {len(members)} 个实际训练成员"

    def _build_members_for_issue(
        self,
        tables: dict[str, list[dict[str, Any]]],
        prediction: dict[str, Any],
        model: dict[str, Any] | None,
        version_text: str,
        voucher_no: str,
    ) -> list[dict[str, Any]]:
        """优先取训练成员登记；登记缺失时用预测案例当前标注构造诚实的待核成员。"""
        registry = tables["training_member"]
        linked = [
            r for r in registry
            if str(r.get("模型版本", "")) == str(version_text)
            or (model and str(r.get("模型登记编号", "")) == str(model.get("登记编号", "")))
        ]
        if linked:
            members = []
            for idx, row in enumerate(linked, start=1):
                member = dict(row)
                member["成员序号"] = idx
                member["凭单编号"] = voucher_no
                member["预测编号"] = prediction.get("登记编号", member.get("预测编号", ""))
                members.append(member)
            return members

        # 兜底：从预测对应案例的标注构造一个成员；无回执证明，状态为待核。
        case_no = str(prediction.get("案例编号", ""))
        annotation = next(
            (r for r in tables["annotation"] if str(r.get("案例编号", "")) == case_no),
            None,
        ) if "annotation" in tables else None
        member_key = f"VM-{version_text}-{case_no}-AUTO"
        return [{
            "member_key": member_key,
            "成员序号": 1,
            "模型版本": version_text,
            "模型登记编号": (model or {}).get("登记编号", ""),
            "凭单编号": voucher_no,
            "预测编号": prediction.get("登记编号", ""),
            "案例id": (annotation or {}).get("id"),
            "案例编号": case_no,
            "案例身份": case_no,
            "收集渠道": prediction.get("收集渠道", ""),
            "同文组": (annotation or {}).get("同文组", ""),
            "案例文本": prediction.get("原文", prediction.get("案例描述", "")),
            "标注记录id": (annotation or {}).get("id"),
            "标签身份": (annotation or {}).get("标签身份", f"LBL-{case_no}"),
            "标签版本": (annotation or {}).get("标签版本", "v1"),
            "训练时标签值": (annotation or {}).get("标注类别", prediction.get("预测类别", "")),
            "标签值快照说明": "出具凭单时按当前标注登记，回执证明待补",
            "标注人员": (annotation or {}).get("标注人员", ""),
            "领取状态": CLAIM_DONE,
            "领取时间": now_text(),
            "回执状态": RECEIPT_NONE,
            "回执说明": "新出具凭单的成员尚无结案回执，读入证明待核",
            "回执时间": None,
            "读入证明": False,
            "核验状态": CHECK_PENDING,
            "采用状态": ADOPT_PENDING,
            "纠错状态": CORRECT_NONE,
            "待核编号": None,
            "纠错编号": None,
        }]

    # ------------------------------------------------------------ 成员动作

    def member_action(
        self,
        member_key: str,
        action: str,
        values: dict[str, Any] | None = None,
        operator: str | None = None,
    ) -> dict[str, Any]:
        values = values or {}
        operator = operator or str(values.get("操作人") or values.get("operator") or "分析员")
        with store.cross_transaction(
            "voucher", "training_member", "check_queue", "feedback", "audit"
        ) as tables:
            voucher, member = self._locate_in_tables(tables["voucher"], member_key)
            if member is None:
                return self._result(False, f"凭单中不存在训练成员 {member_key}", stage="不存在")
            registry_row = next(
                (r for r in tables["training_member"] if r.get("member_key") == member_key),
                None,
            )
            action = action.strip()
            handler = {
                "领取成员": self._act_claim,
                "训练领取": self._act_claim,
                "暂停回包": self._act_pause,
                "恢复回包": self._act_resume,
                "送达回执": self._act_receipt,
                "回执到达": self._act_receipt,
                "确认回执": self._act_receipt,
                "核对采用": self._act_verify,
                "核对": self._act_verify,
                "发起纠错": self._act_correct,
                "纠错": self._act_correct,
                "办理待核": self._act_process_check,
                "核对办理": self._act_process_check,
            }.get(action)
            if handler is None:
                return self._result(
                    False, f"成员动作「{action}」不属于采样凭单可执行范围", stage="未知动作"
                )
            result = handler(tables, voucher, member, values, operator)
            # 同步训练成员登记台账与凭单快照。
            if registry_row is not None:
                self._sync_registry(registry_row, member)
            self._refresh_voucher_summary(voucher)
            return result

    def _locate_in_tables(
        self, vouchers: list[dict[str, Any]], member_key: str
    ) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
        for voucher in vouchers:
            for member in voucher.get("成员", []):
                if member.get("member_key") == member_key:
                    return voucher, member
        return None, None

    @staticmethod
    def _sync_registry(registry_row: dict[str, Any], member: dict[str, Any]) -> None:
        for key in (
            "领取状态", "领取时间", "回执状态", "回执说明", "回执时间", "读入证明",
            "核验状态", "采用状态", "纠错状态", "待核编号", "纠错编号",
        ):
            if key in member:
                registry_row[key] = member[key]

    @staticmethod
    def _refresh_voucher_summary(voucher: dict[str, Any]) -> None:
        members = voucher.get("成员", [])
        voucher["采样成员数"] = len(members)
        voucher["证明成员数"] = sum(1 for m in members if m.get("读入证明"))
        if all(m.get("核验状态") == CHECK_VERIFIED for m in members) and members:
            voucher["核验状态"] = CHECK_VERIFIED
            voucher["status"] = "已核对"
            voucher["pending"] = False
            voucher["abnormal"] = False
        elif any(m.get("纠错状态") == CORRECT_PENDING for m in members):
            voucher["核验状态"] = CHECK_PENDING
            voucher["status"] = "待核"
            voucher["pending"] = True
            voucher["abnormal"] = True
        else:
            voucher["核验状态"] = CHECK_PENDING
            voucher["status"] = "待核"
            voucher["pending"] = True
            voucher["abnormal"] = any(m.get("回执状态") == RECEIPT_INTERRUPTED for m in members)

    @staticmethod
    def _audit(tables, op_type: str, operator: str, scope: str, note: str) -> None:
        rows = tables["audit"]
        new_id = max((int(r.get("id", 0)) for r in rows), default=0) + 1
        rows.append({
            "id": new_id,
            "status": "已确认",
            "pending": False,
            "abnormal": op_type in ("回执中断", "纠错待核"),
            "操作时间": now_text(),
            "操作类型": op_type,
            "操作人员": operator,
            "影响范围": scope,
            "登记编号": f"AUDI-VOUCH-{new_id:04d}",
            "负责人": operator,
            "附注": note,
        })

    # -- 证据生命周期

    def _act_claim(self, tables, voucher, member, values, operator):
        if member.get("领取状态") != CLAIM_DONE:
            member["领取状态"] = CLAIM_DONE
            member["领取时间"] = member.get("领取时间") or now_text()
        if member.get("回执状态") in (RECEIPT_NONE,):
            member["回执状态"] = RECEIPT_PENDING
            member["回执说明"] = "训练端已领取成员资料，等待结案回执回包"
        self._audit(
            tables, "训练领取", operator,
            f"{voucher.get('凭单编号')}/{member['member_key']}",
            f"训练端领取成员 {member.get('案例编号')} 的标签 {member.get('训练时标签值')}（{member.get('标签身份')}/{member.get('标签版本')}）",
        )
        return self._result(True, "训练端已领取该成员，回执回包状态已更新", entry=self.member_view(voucher, member))

    def _act_pause(self, tables, voucher, member, values, operator):
        member["领取状态"] = CLAIM_DONE
        member["回执状态"] = RECEIPT_INTERRUPTED
        member["读入证明"] = False
        member["核验状态"] = CHECK_PENDING
        member["采用状态"] = ADOPT_PENDING
        member["回执说明"] = "结案回执发送中断，回包暂停；在回执送达前不能证明模型实际读入"
        self._audit(
            tables, "回执中断", operator,
            f"{voucher.get('凭单编号')}/{member['member_key']}",
            "训练端先领取成员后暂停回包，读入证明暂不成立",
        )
        return self._result(True, "已暂停回执回包：该成员恢复为待核，暂不具备纠错办理资格",
                           entry=self.member_view(voucher, member), stage=CHECK_PENDING)

    def _act_resume(self, tables, voucher, member, values, operator):
        if member.get("回执状态") == RECEIPT_INTERRUPTED:
            member["回执状态"] = RECEIPT_PENDING
            member["回执说明"] = "回执发送已恢复，等待迟到回执到达"
        return self._result(True, "回执发送已恢复，等待回执到达",
                           entry=self.member_view(voucher, member))

    def _act_receipt(self, tables, voucher, member, values, operator):
        if member.get("回执状态") == RECEIPT_ARRIVED:
            return self._result(True, "该成员的迟到回执已送达，读入证明已成立",
                               entry=self.member_view(voucher, member), stage="已证明")
        member["回执状态"] = RECEIPT_ARRIVED
        member["回执时间"] = values.get("回执时间") or now_text()
        member["读入证明"] = True
        member["核验状态"] = CHECK_PENDING
        member["采用状态"] = ADOPT_PENDING
        member["回执说明"] = "迟到结案回执已送达，可核对旧标签是否确实被模型采用"
        self._audit(
            tables, "回执送达", operator,
            f"{voucher.get('凭单编号')}/{member['member_key']}",
            f"成员 {member.get('案例编号')} 标签版本 {member.get('标签版本')} 的结案回执到达",
        )
        return self._result(True, "迟到回执已送达：旧标签实际读入获得证明，请核对采用后办理纠错",
                           entry=self.member_view(voucher, member), stage="已证明")

    def _act_verify(self, tables, voucher, member, values, operator):
        if member.get("回执状态") != RECEIPT_ARRIVED or not member.get("读入证明"):
            return self._result(
                False,
                "回执尚未送达，无法核对旧标签确实被采用；该成员仍保留待核入口",
                entry=self.member_view(voucher, member), stage=CHECK_PENDING,
            )
        member["核验状态"] = CHECK_VERIFIED
        member["采用状态"] = ADOPT_CONFIRMED
        member["回执说明"] = "回执与凭单成员的案例/标签身份核对一致，确认旧标签被该模型版本实际采用"
        self._audit(
            tables, "采用核对", operator,
            f"{voucher.get('凭单编号')}/{member['member_key']}",
            f"核对确认 {member.get('模型版本')} 实际采用 {member.get('案例编号')} 的 "
            f"{member.get('标签身份')}@{member.get('标签版本')}（{member.get('训练时标签值')}）",
        )
        # 回执核对通过后，把该成员名下待核队列置为“已可办理”。
        for check in tables["check_queue"]:
            if check.get("成员身份") == member["member_key"] and check.get("status") == CHECK_QUEUE_PENDING:
                check["status"] = CHECK_QUEUE_READY
                check["pending"] = True
                check["附注"] = (check.get("附注", "") + "；回执已核对，可办理").strip("；")
        return self._result(True, "核对完成：凭单证明该旧成员确被模型实际采用，可发起正式纠错",
                           entry=self.member_view(voucher, member), stage=CHECK_VERIFIED)

    # -- 纠错

    def _act_correct(self, tables, voucher, member, values, operator):
        new_label = self._pick_label(values)
        if not new_label:
            return self._result(False, "发起纠错必须填写正确类别（values.正确类别）",
                               entry=self.member_view(voucher, member), stage="缺少字段")
        reason = str(values.get("错误说明") or values.get("原因") or "分析员核对凭单后发起纠错")
        proven = member.get("回执状态") == RECEIPT_ARRIVED and bool(member.get("读入证明"))
        scope = (
            f"案例 {member.get('案例编号')}（{member.get('收集渠道')}） × "
            f"标签 {member.get('标签身份')}@{member.get('标签版本')} "
            f"训练值「{member.get('训练时标签值')}」 / 模型 {member.get('模型版本')}"
        )
        if not proven:
            check = self._upsert_pending_check(tables, voucher, member, new_label, reason, operator, values)
            member["纠错状态"] = CORRECT_PENDING
            member["待核编号"] = check.get("待核编号")
            self._audit(
                tables, "纠错待核", operator,
                f"{voucher.get('凭单编号')}/{member['member_key']}",
                f"对未完成读入证明的成员发起纠错，已登记待核 {check.get('待核编号')}；范围：{scope}",
            )
            return self._result(
                False,
                f"该成员尚缺回执实际读入证明，纠错不能直接办理；已保留待核入口 {check.get('待核编号')}，"
                "迟到回执送达并核对后即可办理。同文的其他案例不会因此获得办理资格。",
                entry=check, stage=CHECK_QUEUE_PENDING, correction_issued=False,
            )

        feedback = self._create_feedback(tables, voucher, member, new_label, reason, operator)
        member["纠错状态"] = CORRECT_DONE
        member["纠错编号"] = feedback.get("登记编号")
        # 若此前有待核申请，转正并关联本次正式纠错。
        for check in tables["check_queue"]:
            if check.get("成员身份") == member["member_key"] and check.get("status") in (
                CHECK_QUEUE_PENDING, CHECK_QUEUE_READY
            ):
                check["status"] = CHECK_QUEUE_CONVERTED
                check["pending"] = False
                check["abnormal"] = False
                check["纠错编号"] = feedback.get("登记编号")
        self._audit(
            tables, "发起纠错", operator,
            f"{voucher.get('凭单编号')}/{member['member_key']}",
            f"凭单证明成员纠错已发起（{feedback.get('登记编号')}），仅针对 {scope}，正确类别「{new_label}」",
        )
        return self._result(
            True,
            f"纠错已发起并登记为 {feedback.get('登记编号')}：仅针对凭单实际证明的旧成员（{scope}）",
            entry=feedback, stage=CORRECT_DONE, correction_issued=True,
        )

    def _act_process_check(self, tables, voucher, member, values, operator):
        open_checks = [
            c for c in tables["check_queue"]
            if c.get("成员身份") == member["member_key"]
            and c.get("status") in (CHECK_QUEUE_PENDING, CHECK_QUEUE_READY)
        ]
        if not open_checks:
            return self._result(False, "该成员没有待办理的待核记录",
                               entry=self.member_view(voucher, member), stage="无待核")
        check = open_checks[-1]
        proven = member.get("回执状态") == RECEIPT_ARRIVED and bool(member.get("读入证明"))
        if not proven:
            check["status"] = CHECK_QUEUE_PENDING
            return self._result(
                False,
                f"待核记录 {check.get('待核编号')} 仍缺回执读入证明，继续保留待核入口",
                entry=check, stage=CHECK_QUEUE_PENDING,
            )
        new_label = check.get("申请正确类别") or self._pick_label(values)
        feedback = self._create_feedback(
            tables, voucher, member, new_label,
            check.get("错误说明") or "待核回执核对通过后办理纠错", operator,
        )
        check["status"] = CHECK_QUEUE_CONVERTED
        check["pending"] = False
        check["abnormal"] = False
        check["纠错编号"] = feedback.get("登记编号")
        member["纠错状态"] = CORRECT_DONE
        member["纠错编号"] = feedback.get("登记编号")
        self._audit(
            tables, "待核转纠错", operator,
            f"{voucher.get('凭单编号')}/{member['member_key']}",
            f"待核 {check.get('待核编号')} 回执核对通过，转正式纠错 {feedback.get('登记编号')}",
        )
        return self._result(True, f"待核 {check.get('待核编号')} 已核对并转为纠错 {feedback.get('登记编号')}",
                           entry=feedback, stage=CORRECT_DONE, correction_issued=True)

    def _upsert_pending_check(self, tables, voucher, member, new_label, reason, operator, values):
        queue = tables["check_queue"]
        existing = next(
            (c for c in queue if c.get("成员身份") == member["member_key"]
             and c.get("status") in (CHECK_QUEUE_PENDING, CHECK_QUEUE_READY)),
            None,
        )
        if existing is not None:
            existing["申请正确类别"] = new_label
            existing["错误说明"] = reason
            existing["申请时间"] = now_text()
            existing["申请人"] = operator
            return existing
        new_id = max((int(r.get("id", 0)) for r in queue), default=0) + 1
        check_no = f"CHECK-{new_id:04d}"
        check = {
            "id": new_id,
            "status": CHECK_QUEUE_PENDING,
            "pending": True,
            "abnormal": True,
            "待核编号": check_no,
            "登记编号": check_no,
            "凭单编号": voucher.get("凭单编号"),
            "预测编号": voucher.get("预测编号"),
            "模型版本": member.get("模型版本"),
            "成员身份": member["member_key"],
            "案例编号": member.get("案例编号"),
            "案例身份": member.get("案例身份", member.get("案例编号")),
            "收集渠道": member.get("收集渠道"),
            "标签身份": member.get("标签身份"),
            "标签版本": member.get("标签版本"),
            "训练时标签值": member.get("训练时标签值"),
            "申请正确类别": new_label,
            "错误说明": reason,
            "待核原因": values.get("原因") or "缺结案回执实际读入证明，需迟到回执核对",
            "申请人": operator,
            "申请时间": now_text(),
            "负责人": operator,
            "附注": "从预测采样凭单发起；回执送达并核对前不生成正式纠错",
        }
        queue.append(check)
        return check

    def _create_feedback(self, tables, voucher, member, new_label, reason, operator):
        feedback_rows = tables["feedback"]
        new_id = max((int(r.get("id", 0)) for r in feedback_rows), default=0) + 1
        reg_no = f"FEED-{new_id:04d}"
        record = {
            "id": new_id,
            "status": "待确认",
            "pending": True,
            "abnormal": False,
            "预测编号": voucher.get("预测编号", ""),
            "错误说明": reason,
            "正确类别": new_label,
            "纠正日期": today_text(),
            "登记编号": reg_no,
            "负责人": operator,
            "附注": "由预测采样凭单成员纠错发起，追溯到模型版本训练成员",
            "来源": "预测采样凭单",
            "凭单编号": voucher.get("凭单编号"),
            "成员身份": member["member_key"],
            "模型版本": member.get("模型版本"),
            "案例编号": member.get("案例编号"),
            "案例身份": member.get("案例身份", member.get("案例编号")),
            "收集渠道": member.get("收集渠道"),
            "标签身份": member.get("标签身份"),
            "目标标签版本": member.get("标签版本"),
            "被纠正标签值": member.get("训练时标签值"),
            "申请人": operator,
        }
        feedback_rows.append(record)
        return record

    @staticmethod
    def _pick_label(values: dict[str, Any]) -> str:
        for key in CORRECT_LABEL_KEYS:
            value = values.get(key)
            if value is not None and str(value).strip():
                return str(value).strip()
        return ""

    @staticmethod
    def _result(ok: bool, message: str, *, entry: Any = None, stage: str | None = None,
                correction_issued: bool | None = None) -> dict[str, Any]:
        payload: dict[str, Any] = {"ok": ok, "message": message, "entry": entry}
        if stage is not None:
            payload["stage"] = stage
        if correction_issued is not None:
            payload["correction_issued"] = correction_issued
        return payload

    def mark_member_rejected(self, member_key: str, reason: str = "核对驳回") -> None:
        """待核被驳回时同步凭单成员与训练成员台账状态（并入当前事务）。"""
        with store.cross_transaction("voucher", "training_member", "audit") as tables:
            voucher, member = self._locate_in_tables(tables["voucher"], member_key)
            if member is None:
                return
            member["纠错状态"] = "已驳回"
            member["核验状态"] = CHECK_REJECTED
            member["回执说明"] = member.get("回执说明", "") + f"；待核驳回：{reason}"
            registry_row = next(
                (r for r in tables["training_member"] if r.get("member_key") == member_key),
                None,
            )
            if registry_row is not None:
                self._sync_registry(registry_row, member)
            self._refresh_voucher_summary(voucher)
            self._audit(
                tables, "待核驳回", "分析员",
                f"{voucher.get('凭单编号')}/{member_key}", f"待核入口驳回：{reason}",
            )

    # ------------------------------------------------------------ 场景重置

    def reset_scenario(self) -> dict[str, Any]:
        """把场景相关模块恢复为 seed 中的规范初始状态（供验收重跑/演示）。"""
        from app.seed import SEED_ROWS

        modules = [
            "case", "annotation", "model", "prediction",
            "voucher", "training_member", "check_queue", "feedback", "audit",
        ]
        with store.transaction(*modules) as tables:
            for name in modules:
                tables[name][:] = copy.deepcopy(SEED_ROWS.get(name, []))
        return self._result(True, "预测采样凭单场景已重置为初始状态", stage="reset")


voucher_service = VoucherService()
