#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""race_wc_seal_08 · LB-景洪-03 激光封签台前 —— 双会话抢封存挂名脚本

同一标签样由两个独立会话（两次登录、两枚令牌、两条真线程）在屏障处同时
POST /api/labels/{id}/seal，服务端以 BEGIN IMMEDIATE + 条件更新 + 部分唯一
索引裁决：必须恰一胜（HTTP 200 / SEAL_OK，写正式轨与切流账册）一败
（HTTP 409，LABEL_ALREADY_SEALED 或 LABEL_SEAL_RACE_LOST，留争用痕与旁证影子），
同窗正式封存行恰好一份，已封存计数不叠。

默认自举一条完整主链（蜂群→班次→巢脾→摇蜜→水分→掺假→灌装→草稿标签），
因此对全新库 / 种子库都能直接跑；也可用 --label-id / --label-no 指定已备好的
封签样（例如 grader 夹具）。

仅用标准库。用法：
  python3 scripts/race_wc_seal_08.py --base http://127.0.0.1:13600
  python3 scripts/race_wc_seal_08.py --base http://127.0.0.1:13607 --label-no LB-RACE08
退出码 0 = 争用契约成立；非 0 = 双胜/双败/叠轨/缺痕等违约。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from typing import Any

OK_CODES = {"SEAL_OK"}
LOSER_CODES = {"LABEL_ALREADY_SEALED", "LABEL_SEAL_RACE_LOST", "LABEL_TRACK_CONFLICT"}


def http_request(method: str, base: str, path: str, token: str | None = None,
                 payload: dict[str, Any] | None = None, timeout: float = 20.0):
    """返回 (status, body, token_from_login)。非 2xx 不抛，交给调用方裁决。"""
    url = base.rstrip("/") + path
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    headers = {"Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json; charset=utf-8"
    if token:
        headers["X-Waxcomb-Token"] = token
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
            try:
                body = json.loads(raw) if raw else {}
            except json.JSONDecodeError:
                body = {"_raw": raw}
            return resp.status, body
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        try:
            body = json.loads(raw) if raw else {}
        except json.JSONDecodeError:
            body = {"_raw": raw}
        return exc.code, body
    except urllib.error.URLError as exc:
        return 0, {"error": f"连接失败：{exc.reason}"}


def login(base: str, username: str, password: str) -> str:
    status, body = http_request("POST", base, "/api/login",
                                payload={"username": username, "password": password})
    token = body.get("token") if isinstance(body, dict) else None
    if status != 200 or not token:
        raise SystemExit(f"[FATAL] 登录 {username} 失败：HTTP {status} {body}")
    return token


def post_chain(base: str, token: str, path: str, payload: dict[str, Any], what: str) -> dict[str, Any]:
    status, body = http_request("POST", base, path, token=token, payload=payload)
    item = (body or {}).get("item") if isinstance(body, dict) else None
    if status not in (200, 201) or not item:
        raise SystemExit(f"[FATAL] 自举链失败于 {what} {path}：HTTP {status} {body}")
    return item


def bootstrap_fixture(base: str, token: str, tag: str) -> tuple[int, str, str]:
    """建一条齐套主链 + 一张可升档草稿标签，返回 (label_id, label_no, fill_no)。"""
    suffix = tag or uuid.uuid4().hex[:8].upper()
    hive_no = f"HV-RACE08-{suffix}"
    shift_no = f"SH-RACE08-{suffix}"
    comb_no = f"CB-R08-{suffix}"
    extract_no = f"EX-R08-{suffix}"
    moisture_no = f"MR-R08-{suffix}"
    screen_no = f"AD-R08-{suffix}"
    fill_no = f"FL-RACE08-{suffix}"
    label_no = f"LB-RACE08-{suffix}"
    note = f"race_wc_seal_08 {time.strftime('%Y-%m-%dT%H:%M:%S')}"

    post_chain(base, token, "/api/hives", {
        "hive_no": hive_no, "yard": "景洪抢封台", "frames": 24.0,
        "status": "正式", "note": note,
    }, "蜂群册")
    post_chain(base, token, "/api/harvests", {
        "shift_no": shift_no, "hive_no": hive_no, "target_baum": 42.0,
        "status": "已收工", "note": note,
    }, "采蜜班次")
    post_chain(base, token, "/api/combs", {
        "sample_no": comb_no, "shift_no": shift_no, "cells_pct": 90.0,
        "status": "已抽", "note": note,
    }, "巢脾抽检")
    post_chain(base, token, "/api/extracts", {
        "extract_no": extract_no, "shift_no": shift_no, "kg": 100.0,
        "gap_hours": 80.0, "status": "已落桶", "note": note,
    }, "摇蜜落桶")
    post_chain(base, token, "/api/moistures", {
        "refract_no": moisture_no, "shift_no": shift_no, "brix": 18.0,
        "status": "已测", "note": note,
    }, "水分折射")
    post_chain(base, token, "/api/adulterations", {
        "screen_no": screen_no, "shift_no": shift_no, "flag": "无异常",
        "status": "已清", "note": note,
    }, "掺假筛查")
    post_chain(base, token, "/api/fills", {
        "fill_no": fill_no, "shift_no": shift_no, "liters": 400.0,
        "status": "已完成", "note": note,
    }, "灌装批")
    label = post_chain(base, token, "/api/labels", {
        "label_no": label_no, "fill_no": fill_no, "batch_code": f"WX-RACE08-{suffix}",
        "status": "草稿", "note": "race_wc_seal_08 同一标签样双会话抢封",
    }, "草稿标签")
    label_id = int(label["id"])
    print(f"[FIXTURE] 自举齐套链完成：{shift_no} / {fill_no} / {label_no} (#{label_id}, 草稿)")
    return label_id, label_no, fill_no


def resolve_label(base: str, token: str, label_id: int | None, label_no: str | None) -> tuple[int, str, str]:
    if label_id:
        status, body = http_request("GET", base, f"/api/labels/{label_id}", token=token)
        item = (body or {}).get("item")
        if status != 200 or not item:
            raise SystemExit(f"[FATAL] --label-id {label_id} 不可读：HTTP {status} {body}")
        return int(item["id"]), item.get("label_no", ""), item.get("fill_no", "")
    if label_no:
        status, body = http_request("GET", base, "/api/labels", token=token)
        items = (body or {}).get("items", [])
        match = next((r for r in items if r.get("label_no") == label_no), None)
        if not match:
            raise SystemExit(f"[FATAL] --label-no {label_no} 不在标签列表（共 {len(items)} 条）")
        return int(match["id"]), match.get("label_no", label_no), match.get("fill_no", "")
    raise SystemExit("[FATAL] 未指定 --label-id/--label-no，且自举失败（不应到这里）")


def race_one(base: str, token: str, label_id: int, session: str,
             barrier: threading.Barrier, results: list, slot: int) -> None:
    barrier.wait(timeout=30)
    status, body = http_request(
        "POST", base, f"/api/labels/{label_id}/seal", token=token,
        payload={"session": session, "seat": session, "race": "race_wc_seal_08"},
        timeout=30,
    )
    results[slot] = {"session": session, "http": status, "body": body}


def main() -> int:
    ap = argparse.ArgumentParser(description="LB-景洪-03 双会话抢封存竞赛脚本")
    ap.add_argument("base_pos", nargs="?", default=None,
                    help="可选：服务根地址位置参数（等价 --base）")
    ap.add_argument("--base", default=os.environ.get("RACE_WC_SEAL_BASE")
                    or os.environ.get("WAXCOMB_BASE") or "http://127.0.0.1:13600",
                    help="服务根地址（容器内 13600 / 宿主映射 13607，本地直跑可用 13608）")
    ap.add_argument("--username", default="dispatcher")
    ap.add_argument("--password", default="waxcomb")
    ap.add_argument("--label-id", type=int, default=None)
    ap.add_argument("--label-no", default=None)
    ap.add_argument("--tag", default=None, help="自举夹具编号后缀（默认随机）")
    ap.add_argument("--session-a", default="race_wc_seal_08-甲")
    ap.add_argument("--session-b", default="race_wc_seal_08-乙")
    ap.add_argument("--no-bootstrap", action="store_true",
                    help="不自动建链；未给 --label-id/--label-no 时直接报错")
    args = ap.parse_args()
    base = (args.base_pos or args.base).rstrip("/")

    print(f"=== race_wc_seal_08 · 双会话抢封 {base} ===")
    # 两枚独立会话令牌（两次登录 = 两个 session）
    token_a = login(base, args.username, args.password)
    token_b = login(base, args.username, args.password)
    print(f"[LOGIN] 会话甲令牌 {token_a[:8]}… / 会话乙令牌 {token_b[:8]}…")
    if token_a == token_b:
        print("[WARN] 两次登录返回同一令牌（会话未隔离？）")

    if args.label_id or args.label_no:
        label_id, label_no, fill_no = resolve_label(base, token_a, args.label_id, args.label_no)
        print(f"[TARGET] 指定标签 {label_no} (#{label_id}) fill={fill_no}")
    elif not args.no_bootstrap:
        label_id, label_no, fill_no = bootstrap_fixture(base, token_a, args.tag or "")
    else:
        raise SystemExit("[FATAL] 需要 --label-id 或 --label-no（或允许自举夹具）")

    barrier = threading.Barrier(2)
    results: list = [None, None]
    t_a = threading.Thread(target=race_one, args=(base, token_a, label_id, args.session_a,
                                                   barrier, results, 0), name="seal-session-甲")
    t_b = threading.Thread(target=race_one, args=(base, token_b, label_id, args.session_b,
                                                   barrier, results, 1), name="seal-session-乙")
    t0 = time.time()
    t_a.start(); t_b.start()
    t_a.join(timeout=45); t_b.join(timeout=45)
    elapsed = time.time() - t0
    if any(r is None for r in results):
        print("[FAIL] 竞线程超时未返回")
        return 2

    print(f"--- 对撞结果（{elapsed:.2f}s）---")
    wins, losers = [], []
    for r in results:
        body = r["body"] if isinstance(r["body"], dict) else {}
        code = body.get("block_code") or body.get("code") or (body.get("item") or {}).get("status") or "?"
        ok = r["http"] == 200 and body.get("ok") is not False and (
            body.get("code") in OK_CODES or (body.get("item") or {}).get("status") == "已封存")
        line = f"  {r['session']} -> HTTP {r['http']} code={code} :: {body.get('reason') or body.get('error') or 'SEAL_OK'}"
        print(line)
        (wins if ok else losers).append(r)

    # ---- 服务端复核：标签态 / 同窗单轨 / 账册 / 争用痕 / 影子 ----
    checks: list[tuple[str, bool, str]] = []
    st, detail = http_request("GET", base, f"/api/labels/{label_id}", token=token_a)
    item = (detail or {}).get("item") or {}
    checks.append(("标签最终态=已封存", item.get("status") == "已封存", f"status={item.get('status')}"))

    st, sealed_body = http_request("GET", base, "/api/labels/sealed", token=token_a)
    sealed_items = (sealed_body or {}).get("items", [])
    same_fill = [r for r in sealed_items if r.get("fill_no") == fill_no]
    checks.append((f"同窗 {fill_no} 正式封存恰好 1 条", len(same_fill) == 1,
                   f"actual={len(same_fill)} nos={[r.get('label_no') for r in same_fill]}"))
    checks.append(("胜方就是目标标签", len(same_fill) == 1 and same_fill[0].get("id") == label_id,
                   f"ids={[r.get('id') for r in same_fill]}"))

    st, ledger = http_request("GET", base,
                              f"/api/labels/ledger?label_id={label_id}", token=token_a)
    ledgers = (ledger or {}).get("items", [])
    formal_seals = [g for g in ledgers if g.get("track") == "formal" and g.get("action") == "seal"]
    checks.append(("切流账册有 1 笔 formal seal", len(formal_seals) >= 1,
                   f"ledger={len(ledgers)} formal_seal={len(formal_seals)}"))

    st, cont = http_request("GET", base,
                            f"/api/labels/contention?label_id={label_id}", token=token_a)
    traces = (cont or {}).get("items", [])
    trace_ok = any(t.get("winner_session") or t.get("winner_actor") for t in traces) and \
        any(t.get("loser_session") or t.get("loser_actor") for t in traces)
    checks.append(("争用痕胜/败会话齐全", trace_ok, f"traces={len(traces)}"))
    for t in traces[:2]:
        print(f"  [TRACE] {t.get('contend_no')} 胜={t.get('winner_session')}/{t.get('winner_actor')} "
              f"败={t.get('loser_session')}/{t.get('loser_actor')} 败码={t.get('loser_code')}")

    st, sh = http_request("GET", base,
                          f"/api/labels/shadow?label_id={label_id}", token=token_a)
    shadows = (sh or {}).get("items", [])
    checks.append(("败方旁证影子已归档且 track=shadow",
                   bool(shadows) and all(s.get("track") == "shadow" for s in shadows),
                   f"shadows={len(shadows)}"))

    # ---- 裁决：恰一 200 胜、恰一 409 败且败码属争用/已封族 ----
    http_codes = sorted(r["http"] for r in results)
    race_shape_ok = len(wins) == 1 and len(losers) == 1 and http_codes == [200, 409]
    loser_body = losers[0]["body"] if losers else {}
    loser_code = loser_body.get("block_code") or loser_body.get("code")
    code_ok = loser_code in LOSER_CODES
    checks.insert(0, ("双会话恰一胜(200)一败(409)", race_shape_ok, f"http={http_codes} loser_code={loser_code}"))
    checks.append(("败方拦阻码稳定可复核", code_ok, f"loser_code={loser_code}"))

    print("--- 契约复核 ---")
    all_ok = True
    for name, ok, evidence in checks:
        print(f"  [{'PASS' if ok else 'FAIL'}] {name} ({evidence})")
        all_ok = all_ok and ok

    if all_ok:
        print("=== race_wc_seal_08 结论：通过 · 同窗封存单轨，双会话抢封恰一胜一败 ===")
        return 0
    print("=== race_wc_seal_08 结论：不通过 ===")
    return 1


if __name__ == "__main__":
    sys.exit(main())
