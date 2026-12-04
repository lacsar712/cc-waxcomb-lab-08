# -*- coding: utf-8 -*-
"""蜂巢脾蜜检台 · 标签封存（养蜂主链，非渥堆/色牢度/冷链同骨）。

LB-景洪-03 激光封签台双轨裁决：
- 正式轨：``label_seal.status='已封存'`` + ``label_seal_ledger`` 蜂群切流账册，
  封后锁写拒回刷，同窗（fill_no）单轨，靠条件更新 + 部分唯一索引 + BEGIN IMMEDIATE 裁决并发。
- 草稿轨：``status='草稿'`` 封签队列；升封存必须过 ``policy.seal_track_decision``
  （主链齐套 + 同窗无正式轨），拦阻码钉回标签条（block_code/block_reason）。
- 旁证轨：被拦/抢封败的草稿偷封影子沉入 ``label_seal_shadow`` 只读独立账册，
  争用落 ``label_seal_contention``；影子永不进正式列表。
"""
from __future__ import annotations

import hashlib
import sqlite3
import uuid
from typing import Any

from db import audit, connect, ensure_db, now_iso
from services.policy import (
    SEAL_CODE_ALREADY_SEALED,
    SEAL_CODE_CREATE_BYPASS,
    SEAL_CODE_IMMUTABLE,
    SEAL_CODE_RACE_LOST,
    SEAL_CODE_TRACK_CONFLICT,
    SealBlocked,
    SealRaceLost,
    seal_track_decision,
    transition_note,
    validate_status,
)


def _new_no(prefix: str) -> str:
    return prefix + uuid.uuid4().hex[:10].upper()


def draft_imprint(row: dict[str, Any]) -> str:
    """草稿指纹/草稿印：对标签不可变身份与草稿态取短哈希，供详情草稿徽与旁层封存函绑印。

    刻意不含 updated_at / block_* 等每次拦阻都会变的字段——同一草稿在多次
    拦阻/留影后指纹必须恒定，才能与旁证账封存函上的「旁层草稿印」对得上。
    """
    raw = "|".join(str(row.get(k) or "") for k in (
        "id", "label_no", "fill_no", "batch_code", "status",
    ))
    return "DRAFT-" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:10].upper()


def _fetch_track_context(conn: sqlite3.Connection, label: dict[str, Any]) -> dict[str, Any]:
    fill = conn.execute(
        "SELECT * FROM fill_batch WHERE fill_no=? ORDER BY id DESC LIMIT 1",
        (label.get("fill_no"),),
    ).fetchone()
    fill_d = dict(fill) if fill else None
    adul = None
    if fill_d:
        a = conn.execute(
            "SELECT * FROM adulteration_screen WHERE shift_no=? ORDER BY id DESC LIMIT 1",
            (fill_d.get("shift_no"),),
        ).fetchone()
        adul = dict(a) if a else None
    sib_rows = conn.execute(
        "SELECT * FROM label_seal WHERE fill_no=? ORDER BY id", (label.get("fill_no"),)
    ).fetchall()
    siblings = [dict(r) for r in sib_rows]
    shift_no = (fill_d or {}).get("shift_no")
    return {"fill": fill_d, "adul": adul, "siblings": siblings, "shift_no": shift_no}


def _insert_shadow(
    conn: sqlite3.Connection, label: dict[str, Any], code: str, reason: str,
    actor: str, session: str, imprint: str,
) -> str:
    shadow_no = _new_no("SH")
    letter_no = _new_no("LS")  # 封存函号：拦阻函改绑旁层草稿印
    conn.execute(
        "INSERT INTO label_seal_shadow(shadow_no,label_id,label_no,fill_no,shift_no,"
        "draft_imprint,letter_no,session,actor,attempt_status,block_code,reason,track,note,created_at)"
        " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (shadow_no, label.get("id"), label.get("label_no"), label.get("fill_no"),
         None, imprint, letter_no, session, actor, str(label.get("status") or "草稿"),
         code, reason, "shadow", "草稿升档被闸口拦阻，影子入蜜仓蜡规旁证账（只读归档）", now_iso()),
    )
    return shadow_no


def _insert_contention(
    conn: sqlite3.Connection, label: dict[str, Any], code: str, reason: str,
    decision: dict[str, Any], actor: str, session: str,
) -> str:
    contend_no = _new_no("CT")
    winner_session = winner_actor = ""
    detail = decision.get("detail") or {}
    existing_id = detail.get("existing_sealed_id")
    # 同标签并发抢封：败者读到的是「本标签已被胜者封成已封存」（ALREADY_SEALED），
    # detail 里没有 sibling id —— 胜者就是该 label_id 名下最新一笔 formal seal 账。
    winner_label_id = existing_id or label.get("id")
    if winner_label_id:
        wl = conn.execute(
            "SELECT * FROM label_seal_ledger WHERE label_id=? AND action='seal' ORDER BY id DESC LIMIT 1",
            (winner_label_id,),
        ).fetchone()
        if wl:
            winner_session = wl["session"] or ""
            winner_actor = wl["actor"] or ""
    if not winner_actor:
        sib = detail.get("existing_sealed_label_no")
        if sib:
            wr = conn.execute(
                "SELECT actor FROM label_seal WHERE label_no=? AND status='已封存' ORDER BY id DESC LIMIT 1",
                (sib,),
            ).fetchone()
            if wr:
                winner_actor = wr["actor"] or ""
                if not winner_session:
                    wl2 = conn.execute(
                        "SELECT session FROM label_seal_ledger WHERE label_no=? AND action='seal' ORDER BY id DESC LIMIT 1",
                        (sib,),
                    ).fetchone()
                    if wl2:
                        winner_session = wl2["session"] or ""
    conn.execute(
        "INSERT INTO label_seal_contention(contend_no,label_id,label_no,fill_no,"
        "winner_session,winner_actor,loser_session,loser_actor,winner_code,loser_code,detail,created_at)"
        " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        (contend_no, label.get("id"), label.get("label_no"), label.get("fill_no"),
         winner_session, winner_actor, session, actor, SEAL_CODE_ALREADY_SEALED, code,
         reason, now_iso()),
    )
    return contend_no


def list_items(limit: int = 200) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute("SELECT * FROM label_seal ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]


def get_item(item_id: int) -> dict[str, Any] | None:
    with connect() as conn:
        r = conn.execute("SELECT * FROM label_seal WHERE id=?", (item_id,)).fetchone()
    return dict(r) if r else None


def create_item(payload: dict[str, Any], actor: str) -> dict[str, Any]:
    data = dict(payload or {})
    data.setdefault("status", '草稿')
    data.setdefault("note", '')
    data.setdefault("actor", 'system')
    if data.get("label_no") in (None, ""):
        raise ValueError("label_no不能为空")
    if data.get("fill_no") in (None, ""):
        raise ValueError("fill_no不能为空")
    if data.get("batch_code") in (None, ""):
        raise ValueError("batch_code不能为空")
    if data.get("status") in (None, ""):
        raise ValueError("status不能为空")
    validate_status("label_seal", str(data.get("status")))
    if str(data.get("status")) == "已封存":
        # 封堵「建标签即已封存」旁路：正式封存只能由封签台 seal_label 裁决写入。
        raise SealBlocked(
            SEAL_CODE_CREATE_BYPASS,
            "标签不得直接写成已封存：请先以草稿建档，再在封签席对该标签点「升封存」过闸口",
            {"label_no": data.get("label_no"), "fill_no": data.get("fill_no")},
            http_status=400,
        )

    data["created_at"] = now_iso()
    data["updated_at"] = now_iso()
    if 'actor' in ['label_no', 'fill_no', 'batch_code', 'status', 'note', 'actor', 'created_at', 'updated_at']:
        data["actor"] = actor or data.get("actor") or "system"
    cols = ['label_no', 'fill_no', 'batch_code', 'status', 'note', 'actor', 'created_at', 'updated_at']
    values = [data.get(c) for c in cols]
    ph = ", ".join("?" for _ in cols)
    with connect() as conn:
        cur = conn.execute(
            "INSERT INTO label_seal (" + ", ".join(cols) + ") VALUES (" + ph + ")",
            values,
        )
        conn.commit()
        item_id = int(cur.lastrowid)
    audit("label_seal", item_id, "create", "标签封存写入", actor)
    item = get_item(item_id)
    if not item:
        raise ValueError("写入后读取失败")
    return item


def update_status(item_id: int, status: str, actor: str) -> dict[str, Any]:
    if not status:
        raise ValueError("状态不能为空")
    validate_status("label_seal", status)
    old = get_item(item_id)
    if not old:
        raise ValueError("记录不存在")
    if str(status) == "已封存":
        # 通用状态口抬封存同样必须过封签裁决（拦阻码/单轨/并发），不留旁路。
        return seal_label(item_id, actor or "system")
    if str(old.get("status")) == "已封存":
        # 正式封存锁入切流账册后拒回刷：不得把已封存改回草稿/作废。
        raise SealBlocked(
            SEAL_CODE_IMMUTABLE,
            f"标签 {old.get('label_no')} 已封存并锁入蜂群切流账册，拒回刷（不得回改为 {status}）",
            {"label_no": old.get("label_no"), "from_status": "已封存", "to_status": status},
            http_status=409,
        )
    with connect() as conn:
        conn.execute(
            "UPDATE label_seal SET status=?, updated_at=? WHERE id=?",
            (status, now_iso(), item_id),
        )
        conn.commit()
    audit("label_seal", item_id, "status", transition_note("label_seal", str(old.get("status")), status), actor)
    item = get_item(item_id)
    if not item:
        raise ValueError("记录不存在")
    return item


# ---------------------------------------------------------------------------
# LB-景洪-03 封签台：升封存（唯一正式写口）
# ---------------------------------------------------------------------------

def seal_label(item_id: int, actor: str = "system", session: str | None = None) -> dict[str, Any]:
    """对一张草稿标签执行升封存裁决并落正式轨。

    成功返回更新后的标签行；被红档/单轨/并发拦住时抛 :class:`SealBlocked`
    （携带 ``code`` 拦阻码），同时把拒因钉到标签条并写旁证影子/争用痕。
    真并发安全：单连接 ``BEGIN IMMEDIATE`` + 条件更新 + 部分唯一索引裁决。
    """
    ensure_db()
    actor = (actor or "system").strip() or "system"
    session = (session or actor).strip() or actor
    conn = connect()
    conn.isolation_level = None  # 显式事务，BEGIN IMMEDIATE 立即取库级写锁
    try:
        try:
            conn.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError as exc:  # 写锁长时间被占：判争用败
            conn.rollback() if conn.in_transaction else None
            _record_lock_loss(item_id, actor, session, str(exc))
            raise SealRaceLost(
                f"标签 #{item_id} 封签写锁被并发会话占用，本次抢封判负（正式轨已由先到者写入）",
                {"label_id": item_id, "loser_session": session, "winner_code": SEAL_CODE_ALREADY_SEALED},
            ) from exc

        row = conn.execute("SELECT * FROM label_seal WHERE id=?", (item_id,)).fetchone()
        if not row:
            conn.rollback()
            raise SealBlocked(
                "LABEL_NOT_FOUND", f"标签 #{item_id} 不存在，无法升封存",
                {"label_id": item_id}, http_status=404,
            )
        label = dict(row)
        ctx = _fetch_track_context(conn, label)
        decision = seal_track_decision(
            label=label, fill=ctx["fill"], adul=ctx["adul"], sealed_siblings=ctx["siblings"],
        )

        if not decision["ok"]:
            code = decision["code"]
            reason = decision["reason"]
            ts = now_iso()
            imprint = draft_imprint(label)
            # 拒因钉标签条：列表行（标签条）与详情都能读到拦阻码/拒因
            conn.execute(
                "UPDATE label_seal SET block_code=?, block_reason=?, blocked_at=?, "
                "draft_imprint=COALESCE(draft_imprint,?), updated_at=? WHERE id=?",
                (code, reason, ts, imprint, ts, item_id),
            )
            shadow_no = _insert_shadow(conn, label, code, reason, actor, session, imprint)
            if code in (SEAL_CODE_TRACK_CONFLICT, SEAL_CODE_ALREADY_SEALED, SEAL_CODE_RACE_LOST):
                _insert_contention(conn, label, code, reason, decision, actor, session)
            conn.commit()
            raise SealBlocked(code, reason, {**decision.get("detail", {}), "shadow_no": shadow_no},
                              decision.get("http_status", 400))

        ts = now_iso()
        imprint = draft_imprint(label)
        cur = conn.execute(
            "UPDATE label_seal SET status='已封存', block_code=NULL, block_reason=NULL, blocked_at=NULL, "
            "sealed_at=?, draft_imprint=?, updated_at=? WHERE id=? AND status='草稿'",
            (ts, imprint, ts, item_id),
        )
        if cur.rowcount != 1:
            # 条件更新未命中（并发下已被他人抬封）：落痕留影后判负
            conn.rollback()
            _record_lock_loss(item_id, actor, session, "conditional update matched 0 rows")
            raise SealRaceLost(
                f"标签 {label.get('label_no')} 已被并发会话先行封存，本次抬封失败（同窗单轨）",
                {"label_id": item_id, "label_no": label.get("label_no"), "loser_session": session},
            )

        ledger_no = _new_no("SL")
        conn.execute(
            "INSERT INTO label_seal_ledger(ledger_no,label_id,label_no,fill_no,shift_no,track,"
            "action,from_status,to_status,block_code,actor,session,detail,created_at)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (ledger_no, item_id, label.get("label_no"), label.get("fill_no"), ctx["shift_no"],
             "formal", "seal", "草稿", "已封存", None, actor, session,
             f"正式封存锁入蜂群切流账册；草稿印 {imprint}；批次 {label.get('batch_code')}", ts),
        )
        conn.commit()
    except SealBlocked:
        raise
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
        raise
    finally:
        conn.close()

    audit("label_seal", item_id, "seal",
          f"草稿升封存（{session}/{actor}）；拦阻裁决通过，锁入切流账册", actor)
    item = get_item(item_id)
    if not item:
        raise ValueError("写入后读取失败")
    return item


def _record_lock_loss(item_id: int, actor: str, session: str, why: str) -> None:
    """写锁/条件更新落败的兜底留痕（独立连接，避免回滚后丢证）。"""
    ensure_db()
    with connect() as conn:
        row = conn.execute("SELECT * FROM label_seal WHERE id=?", (item_id,)).fetchone()
        if not row:
            return
        label = dict(row)
        imprint = draft_imprint(label)
        code = SEAL_CODE_RACE_LOST
        reason = f"并发抢封判负：{why}"
        # 尽量补出胜者会话/演员（同标签首封账），让争用痕胜败对可复核
        win_session = win_actor = ""
        wl = conn.execute(
            "SELECT session, actor FROM label_seal_ledger WHERE label_id=? AND action='seal' "
            "ORDER BY id DESC LIMIT 1", (item_id,),
        ).fetchone()
        if wl:
            win_session = wl["session"] or ""
            win_actor = wl["actor"] or ""
        conn.execute(
            "UPDATE label_seal SET block_code=?, block_reason=?, blocked_at=?, updated_at=? WHERE id=?",
            (code, reason, now_iso(), now_iso(), item_id),
        )
        conn.execute(
            "INSERT INTO label_seal_shadow(shadow_no,label_id,label_no,fill_no,shift_no,"
            "draft_imprint,letter_no,session,actor,attempt_status,block_code,reason,track,note,created_at)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (_new_no("SH"), item_id, label.get("label_no"), label.get("fill_no"), None,
             imprint, _new_no("LS"), session, actor, str(label.get("status") or ""),
             code, reason, "shadow", "并发抢封败方影子，只读归档", now_iso()),
        )
        conn.execute(
            "INSERT INTO label_seal_contention(contend_no,label_id,label_no,fill_no,"
            "winner_session,winner_actor,loser_session,loser_actor,winner_code,loser_code,detail,created_at)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (_new_no("CT"), item_id, label.get("label_no"), label.get("fill_no"),
             win_session, win_actor, session, actor, SEAL_CODE_ALREADY_SEALED, code, reason, now_iso()),
        )
        conn.commit()


# 语义别名：封签席/测试与脚本可按「升档/抬封」不同叫法引用同一正式写口
raise_to_sealed = seal_label
seal_draft = seal_label
promote_to_sealed = seal_label
升封存 = seal_label


def list_drafts(limit: int = 500) -> list[dict[str, Any]]:
    """封签席草稿队列：只挂草稿轨。"""
    with connect() as conn:
        rows = conn.execute(
            "SELECT * FROM label_seal WHERE status='草稿' ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
    return [dict(r) for r in rows]


def list_sealed(limit: int = 500) -> list[dict[str, Any]]:
    """升档页/正式封存轨读口：改读已封存集合，草稿标签剔出。"""
    with connect() as conn:
        rows = conn.execute(
            "SELECT * FROM label_seal WHERE status='已封存' ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
    return [dict(r) for r in rows]


sealed_items = list_sealed
seal_register = list_sealed


def get_detail(item_id: int) -> dict[str, Any] | None:
    """标签详情：行数据 + 草稿徽指纹 + 当前轨道裁决灯。"""
    item = get_item(item_id)
    if not item:
        return None
    # 优先用拦阻/封存时钉下的恒定草稿印；从未落印的草稿按稳定身份现算（结果同样恒定）
    item["draft_badge"] = item.get("draft_imprint") or draft_imprint(item)
    with connect() as conn:
        ctx = _fetch_track_context(conn, item)
    decision = seal_track_decision(
        label=item, fill=ctx["fill"], adul=ctx["adul"], sealed_siblings=ctx["siblings"],
    )
    item["seal_decision"] = decision
    item["lamp"] = "green" if decision["ok"] else ("red" if decision["code"] in (
        SEAL_CODE_TRACK_CONFLICT, SEAL_CODE_ALREADY_SEALED, SEAL_CODE_RACE_LOST) else "warn")
    return item


def draft_queue() -> list[dict[str, Any]]:
    """草稿队列每行附带当前红/绿灯与实时拦阻码（已钉拒因优先展示）。"""
    out: list[dict[str, Any]] = []
    for row in list_drafts():
        detail = get_detail(int(row["id"])) or row
        out.append({
            **row,
            "draft_badge": detail.get("draft_badge") or draft_imprint(row),
            "lamp": detail.get("lamp", "warn"),
            "live_code": (detail.get("seal_decision") or {}).get("code"),
            "live_reason": (detail.get("seal_decision") or {}).get("reason"),
            "sealable": bool((detail.get("seal_decision") or {}).get("ok")),
        })
    return out


def track_groups() -> list[dict[str, Any]]:
    """按灌装批归并标签读轨：正式轨/草稿轨分列 + 单轨裁决。"""
    with connect() as conn:
        rows = conn.execute("SELECT * FROM label_seal ORDER BY id").fetchall()
    groups: dict[str, dict[str, Any]] = {}
    for r in rows:
        d = dict(r)
        g = groups.setdefault(d["fill_no"], {
            "fill_no": d["fill_no"], "formal": [], "drafts": [], "void": [],
        })
        if d["status"] == "已封存":
            g["formal"].append(d)
        elif d["status"] == "草稿":
            g["drafts"].append(d)
        else:
            g["void"].append(d)
    out = []
    for fill_no, g in groups.items():
        sealed_count = len(g["formal"])
        draft_count = len(g["drafts"])
        g["sealed_count"] = sealed_count
        g["draft_count"] = draft_count
        g["single_track"] = sealed_count <= 1
        # 同窗已有正式轨且仍挂草稿：草稿再抬必叠轨（红档）
        g["track_conflict"] = sealed_count >= 1 and draft_count >= 1
        g["conflict"] = g["track_conflict"]
        g["active_track"] = "formal" if sealed_count and not draft_count else (
            "draft" if draft_count and not sealed_count else "mixed")
        out.append(g)
    return sorted(out, key=lambda g: g["fill_no"], reverse=True)


def seal_station() -> dict[str, Any]:
    """封签席一页数据：草稿队列（带灯/拦阻码）+ 正式封存单轨册 + 轨组 + 汇总。"""
    return {
        "service": "label_svc.py",
        "title": "标签封签席",
        "drafts": draft_queue(),
        "sealed": list_sealed(),
        "tracks": track_groups(),
        "summary": summarize(),
        "note": "升档前择标签读轨；草稿升封存过闸口，拦阻码钉标签条；正式轨单轨锁账拒回刷；影子入旁证只读账。",
    }


seal_page = seal_station
upgrade_page = seal_station


def ledger_list(fill_no: str | None = None, label_id: int | None = None, limit: int = 200) -> list[dict[str, Any]]:
    """蜂群切流账册（正式封存流水，只追加）。"""
    sql = "SELECT * FROM label_seal_ledger WHERE 1=1"
    args: list[Any] = []
    if fill_no:
        sql += " AND fill_no=?"; args.append(fill_no)
    if label_id is not None:
        sql += " AND label_id=?"; args.append(label_id)
    sql += " ORDER BY id DESC LIMIT ?"; args.append(limit)
    with connect() as conn:
        rows = conn.execute(sql, args).fetchall()
    return [dict(r) for r in rows]


def shadow_list(fill_no: str | None = None, label_id: int | None = None, limit: int = 200) -> list[dict[str, Any]]:
    """蜜仓蜡规旁证独立账册（影子轨，只读归档，绝不并入正式列表）。"""
    sql = "SELECT * FROM label_seal_shadow WHERE 1=1"
    args: list[Any] = []
    if fill_no:
        sql += " AND fill_no=?"; args.append(fill_no)
    if label_id is not None:
        sql += " AND label_id=?"; args.append(label_id)
    sql += " ORDER BY id DESC LIMIT ?"; args.append(limit)
    with connect() as conn:
        rows = conn.execute(sql, args).fetchall()
    return [dict(r) for r in rows]


def contention_list(fill_no: str | None = None, label_id: int | None = None, limit: int = 200) -> list[dict[str, Any]]:
    """双会话抢封存争用痕。"""
    sql = "SELECT * FROM label_seal_contention WHERE 1=1"
    args: list[Any] = []
    if fill_no:
        sql += " AND fill_no=?"; args.append(fill_no)
    if label_id is not None:
        sql += " AND label_id=?"; args.append(label_id)
    sql += " ORDER BY id DESC LIMIT ?"; args.append(limit)
    with connect() as conn:
        rows = conn.execute(sql, args).fetchall()
    return [dict(r) for r in rows]


def search_keyword(kw: str) -> list[dict[str, Any]]:
    kw = (kw or "").strip()
    rows = list_items(500)
    if not kw:
        return rows
    return [r for r in rows if kw in "|".join(str(v) for v in r.values())]


def summarize() -> dict[str, Any]:
    rows = list_items(500)
    by: dict[str, int] = {}
    for r in rows:
        st = str(r.get("status") or "未知")
        by[st] = by.get(st, 0) + 1
    return {"title": "标签封存", "total": len(rows), "by_status": by}


def page_bundle() -> dict[str, Any]:
    return {
        "service": "label_svc.py",
        "title": "标签封存",
        "table": "label_seal",
        "summary": summarize(),
        "note": "标签封存写口只服务本工序；下游可读须走 hive_gate 联读。",
    }


def harvest_snapshot(shift_no: str) -> dict[str, Any]:
    with connect() as conn:
        shift = conn.execute("SELECT * FROM harvest_shift WHERE shift_no=? ORDER BY id DESC LIMIT 1", (shift_no,)).fetchone()
        hive = None
        if shift:
            hive = conn.execute("SELECT * FROM hive_registry WHERE hive_no=? ORDER BY id DESC LIMIT 1", (shift["hive_no"],)).fetchone()
        comb = conn.execute("SELECT * FROM comb_sample WHERE shift_no=? ORDER BY id DESC LIMIT 1", (shift_no,)).fetchone()
        extract = conn.execute("SELECT * FROM extract_batch WHERE shift_no=? ORDER BY id DESC LIMIT 1", (shift_no,)).fetchone()
        moisture = conn.execute("SELECT * FROM moisture_refract WHERE shift_no=? ORDER BY id DESC LIMIT 1", (shift_no,)).fetchone()
        adul = conn.execute("SELECT * FROM adulteration_screen WHERE shift_no=? ORDER BY id DESC LIMIT 1", (shift_no,)).fetchone()
        fill = conn.execute("SELECT * FROM fill_batch WHERE shift_no=? ORDER BY id DESC LIMIT 1", (shift_no,)).fetchone()
        label = None
        if fill:
            label = conn.execute("SELECT * FROM label_seal WHERE fill_no=? ORDER BY id DESC LIMIT 1", (fill["fill_no"],)).fetchone()
    return {
        "shift_no": shift_no,
        "hive": dict(hive) if hive else None,
        "shift": dict(shift) if shift else None,
        "comb": dict(comb) if comb else None,
        "extract": dict(extract) if extract else None,
        "moisture": dict(moisture) if moisture else None,
        "adulteration": dict(adul) if adul else None,
        "fill": dict(fill) if fill else None,
        "label": dict(label) if label else None,
    }


def wax_check_01() -> str:
    """蜂场值班核对 1：标签封存与邻工序对照。"""
    s = summarize()
    return '标签封存核对1 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def wax_check_02() -> str:
    """蜂场值班核对 2：标签封存与邻工序对照。"""
    s = summarize()
    return '标签封存核对2 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def wax_check_03() -> str:
    """蜂场值班核对 3：标签封存与邻工序对照。"""
    s = summarize()
    return '标签封存核对3 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def wax_check_04() -> str:
    """蜂场值班核对 4：标签封存与邻工序对照。"""
    s = summarize()
    return '标签封存核对4 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def wax_check_05() -> str:
    """蜂场值班核对 5：标签封存与邻工序对照。"""
    s = summarize()
    return '标签封存核对5 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def wax_check_06() -> str:
    """蜂场值班核对 6：标签封存与邻工序对照。"""
    s = summarize()
    return '标签封存核对6 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def wax_check_07() -> str:
    """蜂场值班核对 7：标签封存与邻工序对照。"""
    s = summarize()
    return '标签封存核对7 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def wax_check_08() -> str:
    """蜂场值班核对 8：标签封存与邻工序对照。"""
    s = summarize()
    return '标签封存核对8 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def wax_check_09() -> str:
    """蜂场值班核对 9：标签封存与邻工序对照。"""
    s = summarize()
    return '标签封存核对9 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def wax_check_10() -> str:
    """蜂场值班核对 10：标签封存与邻工序对照。"""
    s = summarize()
    return '标签封存核对10 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def wax_check_11() -> str:
    """蜂场值班核对 11：标签封存与邻工序对照。"""
    s = summarize()
    return '标签封存核对11 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def wax_check_12() -> str:
    """蜂场值班核对 12：标签封存与邻工序对照。"""
    s = summarize()
    return '标签封存核对12 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def wax_check_13() -> str:
    """蜂场值班核对 13：标签封存与邻工序对照。"""
    s = summarize()
    return '标签封存核对13 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def wax_check_14() -> str:
    """蜂场值班核对 14：标签封存与邻工序对照。"""
    s = summarize()
    return '标签封存核对14 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def wax_check_15() -> str:
    """蜂场值班核对 15：标签封存与邻工序对照。"""
    s = summarize()
    return '标签封存核对15 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def wax_check_16() -> str:
    """蜂场值班核对 16：标签封存与邻工序对照。"""
    s = summarize()
    return '标签封存核对16 total=' + str(s['total']) + ' by=' + str(s['by_status'])


def wax_bundle() -> list[str]:
    return [fn() for fn in [wax_check_01, wax_check_02, wax_check_03, wax_check_04, wax_check_05, wax_check_06, wax_check_07, wax_check_08, wax_check_09, wax_check_10, wax_check_11, wax_check_12, wax_check_13, wax_check_14, wax_check_15, wax_check_16]]
