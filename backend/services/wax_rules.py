# -*- coding: utf-8 -*-
"""蜂场主链 readiness：把联读快照翻成中文可点结论。

LB-景洪-03：封签灯必须按「标签读轨」裁决——焦点草稿若与同灌装批的正式封存轨
并存（叠轨），齐套灯不得再把草稿涂成可升档绿；每个封签检查带稳定 block_code。
"""
from __future__ import annotations
from typing import Any
from services.policy import (
    MIN_EXTRACT_GAP_HOURS,
    SEAL_CODE_OK,
    can_extract,
    can_open_fill,
    can_open_harvest,
    can_refract,
    can_sample_comb,
    can_screen_adulteration,
    seal_track_decision,
)


def _st(row: dict[str, Any] | None, key: str = "status") -> str | None:
    if not row:
        return None
    return str(row.get(key) or "") or None


def _snapshot_labels(snap: dict[str, Any]) -> list[dict[str, Any]]:
    """联读快照里的同轨标签集合（hive_gate 会带出 labels；手构快照至少含焦点 label）。"""
    raw = snap.get("labels")
    if isinstance(raw, list) and raw:
        return [r for r in raw if isinstance(r, dict)]
    focus = snap.get("label")
    return [focus] if isinstance(focus, dict) and focus else []


def seal_lamp_from_snapshot(snap: dict[str, Any]) -> dict[str, Any]:
    """封签台「齐套灯」：对焦点标签做轨道裁决，返回 ok/code/color/reason。"""
    labels = _snapshot_labels(snap)
    focus = snap.get("label") if isinstance(snap.get("label"), dict) else (labels[0] if labels else {})
    fill = snap.get("fill") or {}
    adul = snap.get("adulteration") or {}
    sealed_siblings = [r for r in labels if _st(r) == "已封存"]
    decision = seal_track_decision(
        label=focus or {}, fill=fill, adul=adul, sealed_siblings=sealed_siblings,
    )
    code = decision["code"]
    if decision["ok"]:
        color = "ok"
    elif code in ("LABEL_TRACK_CONFLICT", "LABEL_ALREADY_SEALED", "LABEL_SEAL_RACE_LOST",
                  "LABEL_SEAL_IMMUTABLE", "LABEL_NOT_FOUND"):
        color = "red"
    else:
        color = "warn"
    return {
        "ok": decision["ok"], "code": code if not decision["ok"] else SEAL_CODE_OK,
        "block_code": None if decision["ok"] else code,
        "color": color, "reason": decision["reason"],
        "label_no": (focus or {}).get("label_no"), "fill_no": (focus or {}).get("fill_no") or fill.get("fill_no"),
    }


def seal_side_notes(fill_no: str | None = None) -> list[dict[str, Any]]:
    """蜡规旁注（只读）：正式轨首封才标绿(ok/formal)；拦阻影/争用败影标 warn|red/shadow。

    只读 label_svc 的正式已封存集合、切流账册、旁证影子账与争用痕，不回写任何正式表，
    保证归档旁注与正式封存列表不混轨。
    """
    from services import label_svc

    notes: list[dict[str, Any]] = []
    # 正式轨：以 label_seal 已封存行为准（种子直插的 LB-01 也在册），账册补会话/函号
    ledger_by_label: dict[int, dict[str, Any]] = {}
    for lg in label_svc.ledger_list(fill_no=fill_no, limit=500):
        ledger_by_label[int(lg.get("label_id") or 0)] = lg
    for r in label_svc.list_sealed(limit=500):
        if fill_no and r.get("fill_no") != fill_no:
            continue
        lg = ledger_by_label.get(int(r.get("id") or 0), {})
        notes.append({
            "kind": "formal_seal", "track": "formal", "result": "成功", "color": "ok",
            "code": SEAL_CODE_OK, "label_no": r.get("label_no"), "fill_no": r.get("fill_no"),
            "session": lg.get("session") or r.get("actor"), "actor": r.get("actor"),
            "letter_no": lg.get("ledger_no"), "created_at": r.get("sealed_at") or r.get("updated_at"),
            "note": f"正式封存轨：{r.get('label_no')} 锁入蜂群切流账册，拒回刷",
        })
    # 影子轨：草稿偷封被拦 / 抢封败方，逐笔非绿
    for s in label_svc.shadow_list(fill_no=fill_no, limit=500):
        race = s.get("block_code") in ("LABEL_SEAL_RACE_LOST", "LABEL_ALREADY_SEALED", "LABEL_TRACK_CONFLICT")
        notes.append({
            "kind": "draft_shadow", "track": "shadow",
            "result": "争用失败" if s.get("block_code") in ("LABEL_SEAL_RACE_LOST",) else "拦阻归档",
            "color": "red" if race else "warn",
            "code": s.get("block_code"), "label_no": s.get("label_no"), "fill_no": s.get("fill_no"),
            "session": s.get("session"), "actor": s.get("actor"),
            "draft_imprint": s.get("draft_imprint"), "letter_no": s.get("letter_no"),
            "created_at": s.get("created_at"), "note": s.get("reason") or s.get("note"),
        })
    # 争用痕：胜/败对一笔，败方不得绿
    for t in label_svc.contention_list(fill_no=fill_no, limit=500):
        notes.append({
            "kind": "contention", "track": "shadow", "result": "争用留痕", "color": "red",
            "code": t.get("loser_code") or "LABEL_SEAL_RACE_LOST",
            "label_no": t.get("label_no"), "fill_no": t.get("fill_no"),
            "winner_session": t.get("winner_session"), "winner_actor": t.get("winner_actor"),
            "session": t.get("loser_session"), "actor": t.get("loser_actor"),
            "created_at": t.get("created_at"), "note": t.get("detail"),
        })
    return notes


def readiness_from_snapshot(snap: dict[str, Any]) -> dict[str, Any]:
    hive = snap.get("hive") or {}
    shift = snap.get("shift") or {}
    comb = snap.get("comb") or {}
    extract = snap.get("extract") or {}
    moisture = snap.get("moisture") or {}
    adul = snap.get("adulteration") or {}
    fill = snap.get("fill") or {}
    label = snap.get("label") or {}

    checks: list[dict[str, Any]] = []
    harv_ok, harv_msg = can_open_harvest(_st(hive))
    checks.append({"code": "open_harvest", "title": "可否开班次", "ok": harv_ok, "detail": harv_msg})

    comb_ok, comb_msg = can_sample_comb(_st(hive), _st(shift))
    checks.append({"code": "sample_comb", "title": "可否抽巢脾", "ok": comb_ok, "detail": comb_msg})

    gap = float(extract.get("gap_hours") or 0) if extract else 0.0
    ext_ok, ext_msg = can_extract(_st(comb), gap, _st(extract))
    checks.append({"code": "extract", "title": "可否摇蜜", "ok": ext_ok, "detail": ext_msg})

    ref_ok, ref_msg = can_refract(_st(hive), _st(moisture))
    checks.append({"code": "refract", "title": "可否折射", "ok": ref_ok, "detail": ref_msg})

    scr_ok, scr_msg = can_screen_adulteration(_st(moisture))
    checks.append({"code": "adulteration", "title": "可否筛查", "ok": scr_ok, "detail": scr_msg})

    fill_ok, fill_msg = can_open_fill(
        _st(adul),
        _st(comb) == "已抽",
        _st(moisture) == "已测",
        _st(adul) in ("已清", "退蜜"),
    )
    checks.append({"code": "fill", "title": "可否灌装", "ok": fill_ok, "detail": fill_msg})

    seal_lamp = seal_lamp_from_snapshot(snap)
    checks.append({
        "code": "seal_label", "title": "可否封标签",
        "ok": seal_lamp["ok"], "detail": seal_lamp["reason"],
        "block_code": seal_lamp["block_code"], "color": seal_lamp["color"],
        "label_no": seal_lamp["label_no"],
    })

    # 同窗封存单轨灯：同一灌装批不得既有正式封存轨又挂待抬草稿（叠轨红档）
    labels = _snapshot_labels(snap)
    fill_no = _st(fill, "fill_no") or (label or {}).get("fill_no")
    formal_labels = [r for r in labels if _st(r) == "已封存"]
    draft_labels = [r for r in labels if _st(r) == "草稿"]
    if formal_labels and draft_labels:
        f_no = formal_labels[0].get("label_no")
        d_nos = "、".join(str(r.get("label_no")) for r in draft_labels)
        track_ok = False
        track_msg = (f"同窗 {fill_no} 已有正式封存 {f_no}，草稿 {d_nos} 不得再抬封叠轨（单轨）")
        track_code = "LABEL_TRACK_CONFLICT"
        track_color = "red"
    elif len(formal_labels) > 1:
        track_ok = False
        track_msg = f"同窗 {fill_no} 存在 {len(formal_labels)} 条已封存标签，违反单轨"
        track_code = "LABEL_DUPLICATE_FORMAL"
        track_color = "red"
    else:
        track_ok = True
        track_code = None
        track_color = "ok"
        track_msg = f"同窗 {fill_no} 封存单轨" if fill_no else "尚无标签轨"
    checks.append({
        "code": "label_single_track", "title": "同窗封存单轨",
        "ok": track_ok, "detail": track_msg,
        "block_code": track_code, "color": track_color,
        "formal_count": len(formal_labels), "draft_count": len(draft_labels),
    })

    checks.append({
        "code": "extract_gap",
        "title": "摇蜜间隔",
        "ok": (not extract) or gap >= MIN_EXTRACT_GAP_HOURS or _st(extract) != "已落桶",
        "detail": f"最近间隔 {gap}h，下限 {MIN_EXTRACT_GAP_HOURS}h" if extract else "尚无摇蜜记录",
    })

    blocked = [c for c in checks if not c["ok"]]
    return {
        "shift_no": snap.get("shift_no"),
        "ready_count": sum(1 for c in checks if c["ok"]),
        "blocked_count": len(blocked),
        "checks": checks,
        "blocked": blocked,
        "seal_lamp": seal_lamp,
        "summary_zh": ("主链可继续" if not blocked else "；".join(c["detail"] for c in blocked[:4])),
    }
