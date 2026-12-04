# -*- coding: utf-8 -*-
"""蜂场状态策略（蜜检语义，非扣留/贯验/渥堆/色牢度）。"""
from __future__ import annotations
from typing import Any

ALLOWED_STATUS = {
    "hive_registry": {"草稿", "正式", "休蜂"},
    "harvest_shift": {"待开", "采蜜中", "已收工"},
    "comb_sample": {"未抽", "已抽"},
    "extract_batch": {"待摇", "已落桶"},
    "moisture_refract": {"未测", "已测"},
    "adulteration_screen": {"未清", "可疑", "已清", "退蜜"},
    "fill_batch": {"待灌", "灌装中", "已完成", "已出库"},
    "label_seal": {"草稿", "已封存", "作废"},
}

PAGE_HINTS = {
    "hives": "草稿蜂群禁开采蜜班次、禁开水分折射。",
    "harvests": "采蜜中禁改目标波美度；休蜂蜂群禁开班次。",
    "combs": "休蜂期禁抽巢脾；未抽禁摇蜜落桶。",
    "extracts": "摇蜜间隔未满禁再摇；未抽禁落桶。",
    "moistures": "未测禁掺假筛查；草稿蜂群禁折射。",
    "adulterations": "未清或可疑禁灌装；退蜜禁封标签。",
    "fills": "未灌装禁打标签；三项未齐禁灌装。",
    "labels": "草稿不得冒充已封存；已封存禁回改草稿。",
}

MIN_EXTRACT_GAP_HOURS = 72.0
TARGET_BAUM_BAND = (38.0, 45.0)
BRIX_BAND = (15.0, 22.0)


def validate_status(table: str, status: str) -> None:
    allowed = ALLOWED_STATUS.get(table)
    if not allowed:
        raise ValueError(f"未知表 {table}")
    if status not in allowed:
        raise ValueError(f"状态「{status}」非法，允许：{' / '.join(sorted(allowed))}")


def transition_note(table: str, old: str, new: str) -> str:
    return f"{table} 从 {old} 改为 {new}；班次联读须重算。"


def assert_target_baum(value: float) -> None:
    lo, hi = TARGET_BAUM_BAND
    if value < lo or value > hi:
        raise ValueError(f"目标波美须在 {lo}～{hi} 工艺带内")


def assert_brix(value: float) -> None:
    lo, hi = BRIX_BAND
    if value < lo or value > hi:
        raise ValueError(f"糖度须在 {lo}～{hi} 可记档")


def can_open_harvest(hive_status: str | None) -> tuple[bool, str]:
    if hive_status in (None, "草稿"):
        return False, "蜂群未建档禁开采蜜班次"
    if hive_status == "休蜂":
        return False, "休蜂期禁开采蜜班次"
    return True, "可开采蜜班次"


def can_sample_comb(hive_status: str | None, shift_status: str | None) -> tuple[bool, str]:
    if hive_status == "休蜂":
        return False, "休蜂期禁抽巢脾"
    if shift_status not in ("采蜜中", "已收工"):
        return False, "班次未开工禁抽巢脾"
    return True, "可抽巢脾"


def can_extract(comb_status: str | None, gap_hours: float, extract_status: str | None) -> tuple[bool, str]:
    if comb_status != "已抽":
        return False, "巢脾未抽禁摇蜜落桶"
    if extract_status == "已落桶" and gap_hours < MIN_EXTRACT_GAP_HOURS:
        return False, f"距上次摇蜜不足 {MIN_EXTRACT_GAP_HOURS}h 禁再摇"
    return True, "可摇蜜落桶"


def can_refract(hive_status: str | None, moisture_status: str | None) -> tuple[bool, str]:
    if hive_status == "草稿":
        return False, "草稿蜂群禁开水分折射"
    return True, "可开水分折射"


def can_screen_adulteration(moisture_status: str | None) -> tuple[bool, str]:
    if moisture_status != "已测":
        return False, "水分未测禁掺假筛查"
    return True, "可开掺假筛查"


def can_open_fill(adul_status: str | None, comb_ok: bool, moisture_ok: bool, screen_ok: bool) -> tuple[bool, str]:
    if adul_status in (None, "未清", "可疑"):
        return False, "掺假未清禁立灌装批"
    if not (comb_ok and moisture_ok and screen_ok):
        return False, "巢脾/水分/掺假三项未齐禁灌装"
    return True, "可立灌装批"


def can_seal_label(fill_status: str | None, adul_status: str | None, label_status: str | None) -> tuple[bool, str]:
    if adul_status == "退蜜":
        return False, "退蜜判定禁封标签"
    if fill_status not in ("已完成", "灌装中"):
        return False, "未灌装禁打标签封存"
    if label_status == "已封存":
        return False, "已封存禁回改草稿标签"
    return True, "可封存标签"


# ---------------------------------------------------------------------------
# LB-景洪-03 激光封签台：草稿/正式双轨裁决与稳定拦阻码
#
# 拦阻码是跨服务（label_svc 写口 / wax_rules 齐套灯 / hive_gate 联读）共用的
# 机器可读裁决；中文 reason 钉在标签条与响应里，测试与值班员都按码认账。
# ---------------------------------------------------------------------------

SEAL_CODE_OK = "SEAL_OK"
SEAL_CODE_NOT_FOUND = "LABEL_NOT_FOUND"
SEAL_CODE_NOT_DRAFT = "LABEL_NOT_DRAFT"
SEAL_CODE_ALREADY_SEALED = "LABEL_ALREADY_SEALED"
SEAL_CODE_VOID = "LABEL_VOID"
SEAL_CODE_FILL_NOT_READY = "FILL_NOT_SEALABLE"
SEAL_CODE_ADUL_RETURNED = "ADULTERATION_RETURNED"
SEAL_CODE_TRACK_CONFLICT = "LABEL_TRACK_CONFLICT"
SEAL_CODE_RACE_LOST = "LABEL_SEAL_RACE_LOST"
SEAL_CODE_IMMUTABLE = "LABEL_SEAL_IMMUTABLE"
SEAL_CODE_CREATE_BYPASS = "LABEL_CREATE_SEAL_VIA_STATION"

# 拦阻码 → 前端灯色（红档/黄档）与默认 HTTP 状态
SEAL_CODE_HTTP_STATUS = {
    SEAL_CODE_ALREADY_SEALED: 409,
    SEAL_CODE_TRACK_CONFLICT: 409,
    SEAL_CODE_RACE_LOST: 409,
    SEAL_CODE_IMMUTABLE: 409,
}


class SealBlocked(ValueError):
    """封签裁决未过。

    同时是 ValueError 子类：旧路由 ``except ValueError`` 仍能兜住；
    新封签路由按 ``http_status`` 映射 400/409，并把 ``code`` 与结构化详情回给列表。
    """

    def __init__(self, code: str, reason: str, detail: dict[str, Any] | None = None,
                 http_status: int | None = None):
        super().__init__(f"[{code}] {reason}")
        self.code = code
        self.reason = reason
        self.detail = detail or {}
        self.http_status = http_status or SEAL_CODE_HTTP_STATUS.get(code, 400)


class SealRaceLost(SealBlocked):
    """并发抢封败方（同一标签样两端抬封，恰一胜一败）。"""

    def __init__(self, reason: str, detail: dict[str, Any] | None = None):
        super().__init__(SEAL_CODE_RACE_LOST, reason, detail, http_status=409)


def _row_status(row: dict[str, Any] | None) -> str | None:
    if not row:
        return None
    return str(row.get("status") or "") or None


def seal_track_decision(
    *,
    label: dict[str, Any] | None,
    fill: dict[str, Any] | None = None,
    adul: dict[str, Any] | None = None,
    sealed_siblings: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """对一张候选标签做「升封存」轨道裁决（纯函数，不碰库）。

    返回 ``{ok, code, reason, http_status, detail}``：
    - 先认标签自身轨道（必须是草稿；已封存/作废各有码）；
    - 再走既有主链规则 ``can_seal_label``（退蜜禁封、未灌装禁封）；
    - 最后裁同窗单轨：同一 fill_no 下不得已有另一条正式已封存标签。
    """
    label = label or {}
    fill = fill or {}
    adul = adul or {}
    sealed_siblings = sealed_siblings or []
    label_no = str(label.get("label_no") or "")
    fill_no = str(label.get("fill_no") or fill.get("fill_no") or "")
    label_status = _row_status(label)
    base_detail = {"label_no": label_no, "fill_no": fill_no, "label_status": label_status}

    if not label:
        return {"ok": False, "code": SEAL_CODE_NOT_FOUND,
                "reason": "标签记录不存在，无法升封存", "http_status": 404, "detail": base_detail}

    if label_status == "已封存":
        return {"ok": False, "code": SEAL_CODE_ALREADY_SEALED,
                "reason": f"标签 {label_no} 已是正式封存轨，不得重复抬封（同窗单轨）",
                "http_status": 409, "detail": base_detail}
    if label_status == "作废":
        return {"ok": False, "code": SEAL_CODE_VOID,
                "reason": f"标签 {label_no} 已作废，不得升封存",
                "http_status": 400, "detail": base_detail}
    if label_status not in ("草稿",):
        return {"ok": False, "code": SEAL_CODE_NOT_DRAFT,
                "reason": f"标签当前状态「{label_status}」不是草稿，封签台只受理草稿升档",
                "http_status": 400, "detail": base_detail}

    chain_ok, chain_msg = can_seal_label(
        _row_status(fill), _row_status(adul), label_status
    )
    if not chain_ok:
        code = SEAL_CODE_ADUL_RETURNED if _row_status(adul) == "退蜜" else SEAL_CODE_FILL_NOT_READY
        return {"ok": False, "code": code, "reason": chain_msg,
                "http_status": 400, "detail": {**base_detail, "chain": chain_msg}}

    others = [
        r for r in sealed_siblings
        if int(r.get("id") or 0) != int(label.get("id") or 0)
        and _row_status(r) == "已封存"
    ]
    if others:
        sib = others[0]
        sib_no = str(sib.get("label_no") or f"#{sib.get('id')}")
        reason = (f"同窗灌装批 {fill_no} 已有正式封存标签 {sib_no}；"
                  f"草稿标签 {label_no} 不得抬封叠轨，同窗封存单轨")
        return {"ok": False, "code": SEAL_CODE_TRACK_CONFLICT, "reason": reason,
                "http_status": 409,
                "detail": {**base_detail, "existing_sealed_label_no": sib_no,
                           "existing_sealed_id": sib.get("id"),
                           "sealed_siblings": [dict(r) for r in others]}}

    return {"ok": True, "code": SEAL_CODE_OK,
            "reason": f"草稿标签 {label_no} 齐套且无同窗正式轨，可升封存",
            "http_status": 200, "detail": base_detail}


def policy_bundle() -> dict[str, Any]:
    return {
        "allowed_status": {k: sorted(v) for k, v in ALLOWED_STATUS.items()},
        "page_hints": [{"slug": k, "hint": v} for k, v in PAGE_HINTS.items()],
        "min_extract_gap_hours": MIN_EXTRACT_GAP_HOURS,
        "target_baum_band": list(TARGET_BAUM_BAND),
        "brix_band": list(BRIX_BAND),
        "seal_block_codes": [
            {"code": c, "http_status": SEAL_CODE_HTTP_STATUS.get(c, 400)}
            for c in (
                SEAL_CODE_NOT_FOUND, SEAL_CODE_NOT_DRAFT, SEAL_CODE_ALREADY_SEALED,
                SEAL_CODE_VOID, SEAL_CODE_FILL_NOT_READY, SEAL_CODE_ADUL_RETURNED,
                SEAL_CODE_TRACK_CONFLICT, SEAL_CODE_RACE_LOST, SEAL_CODE_IMMUTABLE,
                SEAL_CODE_CREATE_BYPASS,
            )
        ],
        "note": "本台不使用扣留匣/齐套贯验/放行证/轧染/渥堆/溶样插标语义。",
    }
