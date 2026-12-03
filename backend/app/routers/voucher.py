"""预测采样凭单接口：从预测定位凭单、按案例编号/模型版本查询实际训练成员、
查看原标签详情、送达回执与发起 proof-gated 纠错。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Request

from app.schemas import MemberActionPayload, VoucherIssuePayload
from app.services.voucher import voucher_service

router = APIRouter(prefix="/api/voucher", tags=["预测采样凭单"])

# 预测结果页入口的资源式别名：GET /api/prediction/{预测id或编号}/voucher
prediction_router = APIRouter(prefix="/api/prediction", tags=["预测结果-采样凭单"])


@router.get("/members")
def list_voucher_members(request: Request) -> dict[str, Any]:
    """按预测采样凭单查询实际成员；支持 案例编号 与 模型版本 等过滤。"""
    filters = {key: value for key, value in request.query_params.items()}
    items = voucher_service.query_members(filters)
    return {"items": items, "total": len(items), "page": 1, "size": len(items)}


@router.get("/member/{member_key}")
def get_member_detail(member_key: str) -> dict[str, Any]:
    detail = voucher_service.member_detail(member_key)
    if detail is None:
        raise HTTPException(status_code=404, detail=f"凭单训练成员 {member_key} 不存在")
    return detail


@router.post("/member/{member_key}/actions")
def member_action(member_key: str, payload: MemberActionPayload) -> dict[str, Any]:
    """成员级动作：领取/暂停回包/恢复/送达回执/核对采用/发起纠错/办理待核。"""
    return voucher_service.member_action(
        member_key, payload.action.strip(), payload.values or {}, payload.operator
    )


@router.get("/by-prediction/{pred_ref}")
def voucher_by_prediction(pred_ref: str) -> dict[str, Any]:
    voucher = voucher_service.get_by_prediction_ref(pred_ref)
    if voucher is None:
        raise HTTPException(status_code=404, detail=f"未找到预测 {pred_ref} 对应的采样凭单")
    return voucher


@router.post("/issue")
def issue_voucher(payload: VoucherIssuePayload) -> dict[str, Any]:
    ref = payload.预测id if payload.预测id is not None else payload.预测编号
    voucher, message = voucher_service.issue_voucher(
        ref, payload.模型版本, values=payload.values or {"remark": payload.remark}
    )
    if voucher is None:
        return {"ok": False, "message": message, "entry": None}
    return {"ok": True, "message": message, "entry": voucher}


@router.get("/{voucher_id}/members")
def list_voucher_members_of(voucher_id: int, request: Request) -> dict[str, Any]:
    result = voucher_service.members_of_voucher(voucher_id, dict(request.query_params))
    if result is None:
        raise HTTPException(status_code=404, detail=f"采样凭单 {voucher_id} 不存在")
    voucher, items = result
    return {
        "items": items,
        "total": len(items),
        "page": 1,
        "size": len(items),
        "voucher": {"id": voucher.get("id"), "凭单编号": voucher.get("凭单编号")},
    }


@router.post("/scenario/reset")
def reset_scenario() -> dict[str, Any]:
    return voucher_service.reset_scenario()


@prediction_router.get("/{pred_ref}/voucher")
def voucher_for_prediction_resource(pred_ref: str) -> dict[str, Any]:
    """预测结果资源上的采样凭单入口别名。"""
    voucher = voucher_service.get_by_prediction_ref(pred_ref)
    if voucher is None:
        raise HTTPException(status_code=404, detail=f"未找到预测 {pred_ref} 对应的采样凭单")
    return voucher
