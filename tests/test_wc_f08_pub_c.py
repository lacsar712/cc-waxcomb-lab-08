# -*- coding: utf-8 -*-
"""test_wc_f08_pub_c · LB-景洪-03 争用失败测（race_wc_seal_08 同契约）

同一标签样两端（双会话/真线程+独立连接）并发抬封：
- 必须恰一胜一败，绝不允许两端都成功；
- 胜者写正式已封存轨（蜂群切流账册），败者拿拦阻码、留争用痕与旁证影子；
- 同窗正式封存行只有一份，计数不叠；
- 服务层原子裁决靠 SQLite 写锁 + 条件更新/部分唯一索引，不是单线程队列假象。

修复前本文件必红：旧 update_status 无裁决无锁，两线程同写均成功、同 fill 叠双份。
"""
from __future__ import annotations

import sys
import threading
from pathlib import Path

import pytest

ROOT = Path("/workspace")
sys.path.insert(0, str(ROOT / "backend"))

import db  # noqa: E402
from db import connect, ensure_db, now_iso  # noqa: E402
from seed import seed_data  # noqa: E402
from services import label_svc  # noqa: E402
from services.policy import SealBlocked  # noqa: E402


@pytest.fixture()
def lab_db(tmp_path, monkeypatch):
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setattr(db, "DATA", data)
    monkeypatch.setattr(db, "DB_PATH", data / "waxcomb.sqlite3")
    ensure_db()
    seed_data()
    return data


def _build_race_sample():
    ts = now_iso()
    with connect() as conn:
        conn.execute(
            "INSERT INTO hive_registry(hive_no,yard,frames,status,note,actor,created_at,updated_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            ("HV-RACE08", "景洪抢封台", 24.0, "正式", "race_wc_seal_08", "t", ts, ts),
        )
        conn.execute(
            "INSERT INTO harvest_shift(shift_no,hive_no,target_baum,status,note,actor,created_at,updated_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            ("SH-RACE08", "HV-RACE08", 42.0, "已收工", "race", "t", ts, ts),
        )
        conn.execute(
            "INSERT INTO comb_sample(sample_no,shift_no,cells_pct,status,note,actor,created_at,updated_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            ("CB-R08", "SH-RACE08", 90.0, "已抽", "t", "t", ts, ts),
        )
        conn.execute(
            "INSERT INTO extract_batch(extract_no,shift_no,kg,gap_hours,status,note,actor,created_at,updated_at)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            ("EX-R08", "SH-RACE08", 100.0, 80.0, "已落桶", "t", "t", ts, ts),
        )
        conn.execute(
            "INSERT INTO moisture_refract(refract_no,shift_no,brix,status,note,actor,created_at,updated_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            ("MR-R08", "SH-RACE08", 18.0, "已测", "t", "t", ts, ts),
        )
        conn.execute(
            "INSERT INTO adulteration_screen(screen_no,shift_no,flag,status,note,actor,created_at,updated_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            ("AD-R08", "SH-RACE08", "无异常", "已清", "t", "t", ts, ts),
        )
        conn.execute(
            "INSERT INTO fill_batch(fill_no,shift_no,liters,status,note,actor,created_at,updated_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            ("FL-RACE08", "SH-RACE08", 400.0, "已完成", "race", "t", ts, ts),
        )
        cur = conn.execute(
            "INSERT INTO label_seal(label_no,fill_no,batch_code,status,note,actor,created_at,updated_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            ("LB-RACE08", "FL-RACE08", "WX-RACE08", "草稿", "同一标签样", "dispatcher", ts, ts),
        )
        lid = int(cur.lastrowid)
        conn.commit()
    return lid


def _race(lid, session_a="race-session-甲", session_b="race-session-乙"):
    outcomes: list[dict] = [None, None]
    barrier = threading.Barrier(2)

    def worker(slot, session):
        barrier.wait()
        try:
            item = label_svc.seal_label(lid, "dispatcher", session=session)
            outcomes[slot] = {"ok": True, "status": item["status"], "session": session}
        except SealBlocked as exc:
            outcomes[slot] = {"ok": False, "code": exc.code, "reason": exc.reason, "session": session}
        except Exception as exc:  # 任何其它异常也算败，但要留痕便于定位
            outcomes[slot] = {"ok": False, "code": type(exc).__name__, "reason": str(exc), "session": session}

    t1 = threading.Thread(target=worker, args=(0, session_a))
    t2 = threading.Thread(target=worker, args=(1, session_b))
    t1.start(); t2.start(); t1.join(timeout=30); t2.join(timeout=30)
    return outcomes


def test_丙_同一标签并发抬封恰一胜一败(lab_db):
    lid = _build_race_sample()
    outcomes = _race(lid)
    print("\nRACE OUTCOMES:", outcomes)
    wins = [o for o in outcomes if o["ok"]]
    loses = [o for o in outcomes if not o["ok"]]
    assert len(wins) == 1, f"恰一胜，实际 {outcomes}"
    assert len(loses) == 1, f"恰一败，实际 {outcomes}"
    assert loses[0]["code"], "败方须带拦阻码"

    item = label_svc.get_item(lid)
    assert item["status"] == "已封存"
    with connect() as conn:
        n = conn.execute(
            "SELECT COUNT(*) c FROM label_seal WHERE fill_no='FL-RACE08' AND status='已封存'"
        ).fetchone()["c"]
    assert n == 1, "同窗正式封存只能有一份"
    assert label_svc.summarize()["by_status"].get("已封存", 0) == 2  # LB-01 种子 + LB-RACE08

    # 败方留争用痕 + 旁证影子，且影子不进正式列表
    traces = label_svc.contention_list(fill_no="FL-RACE08")
    assert traces, "并发败方须落争用痕"
    shadows = label_svc.shadow_list(fill_no="FL-RACE08")
    assert shadows, "并发败改须沉旁证影子账"
    assert all(s["track"] == "shadow" for s in shadows)
    sealed = label_svc.list_sealed()
    assert all(r["fill_no"] != "FL-RACE08" or r["label_no"] == "LB-RACE08" for r in sealed)
    assert len([r for r in sealed if r["fill_no"] == "FL-RACE08"]) == 1


def test_丙_并发后胜者可查切流账册_败者码可复核(lab_db):
    lid = _build_race_sample()
    outcomes = _race(lid)
    winner = next(o for o in outcomes if o["ok"])
    loser = next(o for o in outcomes if not o["ok"])
    ledger = label_svc.ledger_list(fill_no="FL-RACE08")
    assert ledger and ledger[0]["to_status"] == "已封存" and ledger[0]["track"] == "formal"
    # 争用痕里胜败会话齐全
    traces = label_svc.contention_list(label_id=lid)
    assert traces
    t0 = traces[0]
    assert t0.get("winner_session") or t0.get("winner_actor")
    assert t0.get("loser_session") or t0.get("loser_actor")
    assert t0.get("block_code") or loser["code"]
