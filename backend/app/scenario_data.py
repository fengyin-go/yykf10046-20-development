"""预测采样凭单验收场景的固定数据。

场景身份约定（验收脚本与界面都按这些稳定编号定位）：

- 同一段文本 ``SHARED_TEXT`` 在两个渠道各登记一案：
  甲渠道 ``CASE-JIA-0001``（甲案）、乙渠道 ``CASE-YI-0001``（乙案），编号不同、案例身份不同。
- 甲案标签身份 ``LBL-JIA-001`` 有两个标签版本：
  v1 旧标签 ``投诉建议``（v2 训练时点实际读到的值）；
  v2 更正标签 ``设施报修``（管理员更正后、v3 训练采用的值）。
  案例身份与标签身份是两条独立的身份线：同文不等于同案，同案不等于同标签版本。
- 模型版本 ``v2``（``MODEL-V2``）产生预测 ``PRED-V2-JIA-001``，其采样凭单
  ``VOUCH-V2-0001`` 只证明一个实际训练成员 ``VM-V2-JIA-LBL001``：甲案 + 旧标签 v1。
  该成员训练端已领取，但结案回执发送中断、回包暂停，读入证明尚未成立（待核）。
- 模型版本 ``v3``（``MODEL-V3``）用更正后的标签训练，产生预测 ``PRED-V3-JIA-001``，
  凭单 ``VOUCH-V3-0001`` 的实际成员 ``VM-V3-JIA-LBL002`` 是甲案 + 更正标签 v2，
  回执已送达、读入已证实。
- 乙案 ``CASE-YI-0001`` 从未进入 v2/v3 的训练成员清单，任何凭单都不得为它办理纠错。

这些行在全新数据库初始化时由 ``app.store.Store`` 写入；
``POST /api/voucher/scenario/reset`` 可把相关模块恢复到本初始状态。
"""
from __future__ import annotations

import copy
from typing import Any

# ---------------------------------------------------------------- 固定身份常量

SHARED_TEXT = (
    "小区南门到北门的路灯连续四天晚上不亮，老人和小孩晚上出门很不方便，"
    "请尽快安排维修。"
)
SAME_TEXT_GROUP = "TXT-LAMP-202611"

JIA_CHANNEL = "甲渠道"
YI_CHANNEL = "乙渠道"
JIA_CASE_NO = "CASE-JIA-0001"
YI_CASE_NO = "CASE-YI-0001"

JIA_CASE_ID = 101
YI_CASE_ID = 102
JIA_ANNOTATION_ID = 101
YI_ANNOTATION_ID = 102

JIA_LABEL_ID = "LBL-JIA-001"
YI_LABEL_ID = "LBL-YI-001"
JIA_OLD_LABEL = "投诉建议"
JIA_NEW_LABEL = "设施报修"
JIA_LABEL_V1 = "v1"
JIA_LABEL_V2 = "v2"

V2_VERSION = "v2"
V3_VERSION = "v3"
V2_MODEL_ID = 101
V3_MODEL_ID = 102
V2_MODEL_REG = "MODEL-V2"
V3_MODEL_REG = "MODEL-V3"

V2_PRED_ID = 101
V3_PRED_ID = 102
V2_PRED_REG = "PRED-V2-JIA-001"
V3_PRED_REG = "PRED-V3-JIA-001"

V2_VOUCHER_ID = 1
V3_VOUCHER_ID = 2
V2_VOUCHER_NO = "VOUCH-V2-0001"
V3_VOUCHER_NO = "VOUCH-V3-0001"

V2_MEMBER_KEY = "VM-V2-JIA-LBL001"
V3_MEMBER_KEY = "VM-V3-JIA-LBL002"

# 证据/核验状态词表（前后端共用同一套中文状态）
CLAIM_NONE = "未领取"
CLAIM_DONE = "已领取"
RECEIPT_NONE = "无回执"
RECEIPT_PENDING = "待回包"
RECEIPT_INTERRUPTED = "发送中断"
RECEIPT_ARRIVED = "已送达"

CHECK_PENDING = "待核"
CHECK_VERIFIED = "已核对"
CHECK_REJECTED = "已驳回"

ADOPT_UNREAD = "未读入"
ADOPT_PENDING = "待核"
ADOPT_CONFIRMED = "已采用"

CORRECT_NONE = "未发起"
CORRECT_PENDING = "待核中"
CORRECT_DONE = "已纠错"

CHECK_QUEUE_PENDING = "待核"
CHECK_QUEUE_READY = "已可办理"
CHECK_QUEUE_CONVERTED = "已转纠错"
CHECK_QUEUE_REJECTED = "已驳回"


def _jia_label_history_initial() -> list[dict[str, Any]]:
    """种子初始时甲标签只有 v1 旧值；管理员更正动作会追加 v2。"""
    return [
        {
            "标签版本": JIA_LABEL_V1,
            "标签值": JIA_OLD_LABEL,
            "来源": "初始标注",
            "操作人": "林标注",
            "生效时间": "2026-11-20 14:05",
            "说明": "甲案初次标注，归入投诉建议",
        }
    ]


def _v2_member() -> dict[str, Any]:
    """v2 凭单实际成员：甲案旧标签 v1，已领取但回执中断（缺读入证明）。"""
    return {
        "member_key": V2_MEMBER_KEY,
        "成员序号": 1,
        "模型版本": V2_VERSION,
        "模型登记编号": V2_MODEL_REG,
        "凭单编号": V2_VOUCHER_NO,
        "预测编号": V2_PRED_REG,
        "案例id": JIA_CASE_ID,
        "案例编号": JIA_CASE_NO,
        "案例身份": JIA_CASE_NO,
        "收集渠道": JIA_CHANNEL,
        "同文组": SAME_TEXT_GROUP,
        "案例文本": SHARED_TEXT,
        "标注记录id": JIA_ANNOTATION_ID,
        "标签身份": JIA_LABEL_ID,
        "标签版本": JIA_LABEL_V1,
        "训练时标签值": JIA_OLD_LABEL,
        "标签值快照说明": "v2 训练时点实际读入的标签值，标签后续修订不改变本快照",
        "标注人员": "林标注",
        "领取状态": CLAIM_DONE,
        "领取时间": "2026-11-21 09:12",
        "回执状态": RECEIPT_INTERRUPTED,
        "回执说明": "训练端已领取甲案旧标签成员资料；结案回执发送中断，回包暂停，尚未证明实际读入",
        "回执时间": None,
        "读入证明": False,
        "核验状态": CHECK_PENDING,
        "采用状态": ADOPT_PENDING,
        "纠错状态": CORRECT_NONE,
        "待核编号": None,
        "纠错编号": None,
    }


def _v3_member() -> dict[str, Any]:
    """v3 凭单实际成员：甲案更正标签 v2，回执已达、读入已证实。"""
    return {
        "member_key": V3_MEMBER_KEY,
        "成员序号": 1,
        "模型版本": V3_VERSION,
        "模型登记编号": V3_MODEL_REG,
        "凭单编号": V3_VOUCHER_NO,
        "预测编号": V3_PRED_REG,
        "案例id": JIA_CASE_ID,
        "案例编号": JIA_CASE_NO,
        "案例身份": JIA_CASE_NO,
        "收集渠道": JIA_CHANNEL,
        "同文组": SAME_TEXT_GROUP,
        "案例文本": SHARED_TEXT,
        "标注记录id": JIA_ANNOTATION_ID,
        "标签身份": JIA_LABEL_ID,
        "标签版本": JIA_LABEL_V2,
        "训练时标签值": JIA_NEW_LABEL,
        "标签值快照说明": "v3 使用管理员更正后的标签版本训练，快照为设施报修",
        "标注人员": "林标注",
        "领取状态": CLAIM_DONE,
        "领取时间": "2026-12-02 09:00",
        "回执状态": RECEIPT_ARRIVED,
        "回执说明": "更正标签成员的结案回执已送达，训练端确认实际读入",
        "回执时间": "2026-12-02 10:05",
        "读入证明": True,
        "核验状态": CHECK_VERIFIED,
        "采用状态": ADOPT_CONFIRMED,
        "纠错状态": CORRECT_NONE,
        "待核编号": None,
        "纠错编号": None,
    }


def scenario_module_rows() -> dict[str, list[dict[str, Any]]]:
    """返回需要并入 SEED_ROWS 的场景行（含对既有模块的追加行与新模块全量行）。"""
    cases = [
        {
            "id": JIA_CASE_ID,
            "status": "已确认",
            "pending": False,
            "abnormal": False,
            "案例描述": SHARED_TEXT,
            "收集渠道": JIA_CHANNEL,
            "收件日期": "2026-11-18",
            "紧急程度": "高",
            "登记编号": JIA_CASE_NO,
            "负责人": "周受理",
            "附注": "同文场景甲案：与乙案文本相同但渠道、编号独立；仅甲案标签进入 v2 训练",
            "同文组": SAME_TEXT_GROUP,
            "原文": SHARED_TEXT,
            "案例身份": JIA_CASE_NO,
        },
        {
            "id": YI_CASE_ID,
            "status": "已确认",
            "pending": False,
            "abnormal": False,
            "案例描述": SHARED_TEXT,
            "收集渠道": YI_CHANNEL,
            "收件日期": "2026-11-19",
            "紧急程度": "中",
            "登记编号": YI_CASE_NO,
            "负责人": "吴受理",
            "附注": "同文场景乙案：与甲案文本相同、渠道不同、编号不同；从未进入 v2/v3 训练成员",
            "同文组": SAME_TEXT_GROUP,
            "原文": SHARED_TEXT,
            "案例身份": YI_CASE_NO,
        },
    ]

    annotations = [
        {
            "id": JIA_ANNOTATION_ID,
            "status": "已确认",
            "pending": False,
            "abnormal": False,
            "案例编号": JIA_CASE_NO,
            "标注类别": JIA_OLD_LABEL,
            "标注人员": "林标注",
            "标注日期": "2026-11-20",
            "登记编号": "ANNO-JIA-0001",
            "负责人": "林标注",
            "附注": "甲案标签身份 LBL-JIA-001；种子初始为 v1 旧标签，管理员更正后追加 v2 历史",
            "标签身份": JIA_LABEL_ID,
            "标签版本": JIA_LABEL_V1,
            "标签历史": _jia_label_history_initial(),
            "同文组": SAME_TEXT_GROUP,
            "收集渠道": JIA_CHANNEL,
            "原文": SHARED_TEXT,
        },
        {
            "id": YI_ANNOTATION_ID,
            "status": "已确认",
            "pending": False,
            "abnormal": False,
            "案例编号": YI_CASE_NO,
            "标注类别": JIA_NEW_LABEL,
            "标注人员": "陈标注",
            "标注日期": "2026-11-20",
            "登记编号": "ANNO-YI-0001",
            "负责人": "陈标注",
            "附注": "乙案自有标签，与甲案同文但标签身份独立；不是任何预测采样凭单的实际成员",
            "标签身份": YI_LABEL_ID,
            "标签版本": JIA_LABEL_V1,
            "标签历史": [
                {
                    "标签版本": JIA_LABEL_V1,
                    "标签值": JIA_NEW_LABEL,
                    "来源": "初始标注",
                    "操作人": "陈标注",
                    "生效时间": "2026-11-20 15:20",
                    "说明": "乙案独立标注",
                }
            ],
            "同文组": SAME_TEXT_GROUP,
            "收集渠道": YI_CHANNEL,
            "原文": SHARED_TEXT,
        },
    ]

    models = [
        {
            "id": V2_MODEL_ID,
            "status": "已确认",
            "pending": False,
            "abnormal": False,
            "版本号": V2_VERSION,
            "训练日期": "2026-11-21",
            "训练样本数": "1（凭单实际成员 1）",
            "准确率": "0.86",
            "登记编号": V2_MODEL_REG,
            "负责人": "训练组-赵工",
            "附注": "用甲案旧标签 v1 训练；训练端领取成员后回执中断，实际读入待迟到回执证明",
            "版本标识": V2_VERSION,
            "训练成员数": 1,
        },
        {
            "id": V3_MODEL_ID,
            "status": "已确认",
            "pending": False,
            "abnormal": False,
            "版本号": V3_VERSION,
            "训练日期": "2026-12-02",
            "训练样本数": "1（凭单实际成员 1）",
            "准确率": "0.91",
            "登记编号": V3_MODEL_REG,
            "负责人": "训练组-赵工",
            "附注": "管理员更正甲标签后，用标签版本 v2（设施报修）重新训练",
            "版本标识": V3_VERSION,
            "训练成员数": 1,
        },
    ]

    predictions = [
        {
            "id": V2_PRED_ID,
            "status": "待确认",
            "pending": True,
            "abnormal": True,
            "案例编号": JIA_CASE_NO,
            "预测类别": JIA_OLD_LABEL,
            "置信度": 64,
            "模型版本": V2_VERSION,
            "登记编号": V2_PRED_REG,
            "负责人": "预测服务",
            "附注": "v2 对甲案同文文本的归因，预测沿用训练旧标签；低置信度进入人工核对",
            "预测标识": V2_PRED_REG,
            "收集渠道": JIA_CHANNEL,
            "原文": SHARED_TEXT,
        },
        {
            "id": V3_PRED_ID,
            "status": "待确认",
            "pending": True,
            "abnormal": False,
            "案例编号": JIA_CASE_NO,
            "预测类别": JIA_NEW_LABEL,
            "置信度": 92,
            "模型版本": V3_VERSION,
            "登记编号": V3_PRED_REG,
            "负责人": "预测服务",
            "附注": "v3 用更正后标签训练，对甲案同文文本归因设施报修",
            "预测标识": V3_PRED_REG,
            "收集渠道": JIA_CHANNEL,
            "原文": SHARED_TEXT,
        },
    ]

    vouchers = [
        {
            "id": V2_VOUCHER_ID,
            "status": CHECK_PENDING,
            "pending": True,
            "abnormal": True,
            "凭单编号": V2_VOUCHER_NO,
            "预测编号": V2_PRED_REG,
            "预测id": V2_PRED_ID,
            "模型版本": V2_VERSION,
            "模型登记编号": V2_MODEL_REG,
            "出具时间": "2026-11-22 08:30",
            "采样成员数": 1,
            "核验状态": CHECK_PENDING,
            "证明成员数": 0,
            "登记编号": V2_VOUCHER_NO,
            "负责人": "归因核对台",
            "附注": "预测采样凭单：追溯依据只来自产生该预测的模型版本 v2 的训练成员清单",
            "追溯依据": (
                f"本凭单依据预测 {V2_PRED_REG} 实际使用的模型版本 {V2_VERSION}"
                f"（{V2_MODEL_REG}）训练成员登记出具；成员标签值为训练时点快照，"
                "不随后续标签修订而改变。"
            ),
            "成员": [_v2_member()],
        },
        {
            "id": V3_VOUCHER_ID,
            "status": CHECK_VERIFIED,
            "pending": False,
            "abnormal": False,
            "凭单编号": V3_VOUCHER_NO,
            "预测编号": V3_PRED_REG,
            "预测id": V3_PRED_ID,
            "模型版本": V3_VERSION,
            "模型登记编号": V3_MODEL_REG,
            "出具时间": "2026-12-02 11:00",
            "采样成员数": 1,
            "核验状态": CHECK_VERIFIED,
            "证明成员数": 1,
            "登记编号": V3_VOUCHER_NO,
            "负责人": "归因核对台",
            "附注": "v3 凭单成员为更正后标签版本，回执已达、读入已证实",
            "追溯依据": (
                f"本凭单依据预测 {V3_PRED_REG} 实际使用的模型版本 {V3_VERSION}"
                f"（{V3_MODEL_REG}）训练成员登记出具。"
            ),
            "成员": [_v3_member()],
        },
    ]

    training_members = [
        {**_v2_member(), "id": 1, "status": CHECK_PENDING},
        {**_v3_member(), "id": 2, "status": CHECK_VERIFIED},
    ]

    check_queue: list[dict[str, Any]] = []

    audits = [
        {
            "id": 101,
            "status": "已确认",
            "pending": False,
            "abnormal": True,
            "操作时间": "2026-11-21 09:31",
            "操作类型": "回执中断",
            "操作人员": "训练端回包服务",
            "影响范围": f"{V2_VOUCHER_NO}/{V2_MEMBER_KEY}",
            "登记编号": "AUDI-SCENE-001",
            "负责人": "系统",
            "附注": "v2 训练成员甲案旧标签资料领取后，结案回执发送中断，回包暂停",
        },
        {
            "id": 102,
            "status": "已确认",
            "pending": False,
            "abnormal": False,
            "操作时间": "2026-12-02 10:05",
            "操作类型": "回执送达",
            "操作人员": "标注结案回执服务",
            "影响范围": f"{V3_VOUCHER_NO}/{V3_MEMBER_KEY}",
            "登记编号": "AUDI-SCENE-002",
            "负责人": "系统",
            "附注": "v3 更正标签成员结案回执送达，实际读入得到证明",
        },
    ]

    return {
        "case": cases,
        "annotation": annotations,
        "model": models,
        "prediction": predictions,
        "voucher": vouchers,
        "training_member": training_members,
        "check_queue": check_queue,
        "audit": audits,
    }


def canonical_rows(module: str) -> list[dict[str, Any]]:
    """某场景相关模块的规范初始行（深拷贝，供重置使用）。"""
    return copy.deepcopy(scenario_module_rows().get(module, []))
