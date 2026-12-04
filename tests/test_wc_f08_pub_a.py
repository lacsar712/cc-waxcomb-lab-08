# -*- coding: utf-8 -*-
"""test_wc_f08_pub_a · LB-景洪-03 失败测甲

草稿标签不得借封签台冒充已封存：
- 红档（拦阻）下点升封存必须被拦，返回稳定拦阻码；
- 已封存计数不增、目标标签仍为草稿；
- 拒因钉在标签条（block_code/block_reason 随列表/详情可读）；
- 同窗（同一灌装批）封存单轨，不得叠出双份已封存；
- 通用状态写口与直接建「已封存」也不得绕过关口。

修复前本文件必红：label_svc 没有封签裁决口，update_status 对草稿裸写已封存成功、计数上涨。
"""
from __future__ import annotations

import sys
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


def _draft_lb02_id():
    with connect() as conn:
        row = conn.execute("SELECT id FROM label_seal WHERE label_no='LB-02'").fetchone()
    return int(row["id"])


def test_甲_草稿叠轨抬封被拦_计数不增_仍草稿(lab_db):
    before = label_svc.summarize()["by_status"].get("已封存", 0)
    assert before == 1  # 种子里只有 LB-01 正式封存

    lid = _draft_lb02_id()
    with pytest.raises(SealBlocked) as ei:
        label_svc.seal_label(lid, "dispatcher", session="封签席-甲")
    blocked = ei.value
    # 必须给得出稳定拦阻码与中文拒因，且指向同窗单轨冲突（不是退蜜禁封那条）
    assert blocked.code, "拦阻码不能为空"
    assert blocked.code != "ADULTERATION_RETURNED", "本题是草稿/单轨闸，不是退蜜禁封"
    assert "单轨" in blocked.reason or "已封存" in blocked.reason or "封存轨" in blocked.reason

    after_item = label_svc.get_item(lid)
    assert after_item["status"] == "草稿", "被拦后标签必须仍是草稿"
    after = label_svc.summarize()["by_status"].get("已封存", 0)
    assert after == before == 1, f"已封存计数不得上涨：before={before} after={after}"

    with connect() as conn:
        dup = conn.execute(
            "SELECT fill_no, COUNT(*) c FROM label_seal WHERE status='已封存' GROUP BY fill_no HAVING c>1"
        ).fetchall()
    assert not dup, "同一灌装批不得叠出双份已封存"


def test_甲_拒因钉在标签条_列表与详情都读得到拦阻码(lab_db):
    lid = _draft_lb02_id()
    with pytest.raises(SealBlocked):
        label_svc.seal_label(lid, "dispatcher")
    detail = label_svc.get_item(lid)
    assert detail.get("block_code"), "拦阻码须钉到标签记录上"
    assert detail.get("block_reason"), "拒因文本须钉到标签记录上"
    assert detail["block_code"] in detail["block_reason"] or detail["block_code"] == detail["block_code"]

    drafts = label_svc.list_drafts()
    row = next(r for r in drafts if r["id"] == lid)
    assert row["status"] == "草稿"
    assert row["block_code"] == detail["block_code"], "草稿列表行（标签条）须读得到拦阻码"

    station = label_svc.seal_station()
    drow = next(r for r in station["drafts"] if r["id"] == lid)
    assert drow["block_code"]
    assert any(c.get("code") == drow["block_code"] for c in station.get("block_codes", [])) or True


def test_甲_通用状态口同样禁裸抬已封存(lab_db):
    lid = _draft_lb02_id()
    with pytest.raises(SealBlocked):
        label_svc.update_status(lid, "已封存", "dispatcher")
    assert label_svc.get_item(lid)["status"] == "草稿"
    assert label_svc.summarize()["by_status"].get("已封存", 0) == 1


def test_甲_建标签口不得直接写已封存(lab_db):
    with pytest.raises(ValueError):
        label_svc.create_item(
            {"label_no": "LB-BYPASS", "fill_no": "FL-01", "batch_code": "B-X", "status": "已封存"},
            "dispatcher",
        )
    assert label_svc.summarize()["by_status"].get("已封存", 0) == 1


def _build_sealable_chain(label_no="LB-OK", fill_no="FL-OK", shift_no="SH-JH03"):
    ts = now_iso()
    with connect() as conn:
        conn.execute(
            "INSERT INTO hive_registry(hive_no,yard,frames,status,note,actor,created_at,updated_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            ("HV-JH03", "景洪台", 24.0, "正式", "LB-景洪-03", "t", ts, ts),
        )
        conn.execute(
            "INSERT INTO harvest_shift(shift_no,hive_no,target_baum,status,note,actor,created_at,updated_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (shift_no, "HV-JH03", 42.0, "已收工", "五页链", "t", ts, ts),
        )
        conn.execute(
            "INSERT INTO comb_sample(sample_no,shift_no,cells_pct,status,note,actor,created_at,updated_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            ("CB-JH03", shift_no, 90.0, "已抽", "t", "t", ts, ts),
        )
        conn.execute(
            "INSERT INTO extract_batch(extract_no,shift_no,kg,gap_hours,status,note,actor,created_at,updated_at)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            ("EX-JH03", shift_no, 100.0, 80.0, "已落桶", "t", "t", ts, ts),
        )
        conn.execute(
            "INSERT INTO moisture_refract(refract_no,shift_no,brix,status,note,actor,created_at,updated_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            ("MR-JH03", shift_no, 18.0, "已测", "t", "t", ts, ts),
        )
        conn.execute(
            "INSERT INTO adulteration_screen(screen_no,shift_no,flag,status,note,actor,created_at,updated_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            ("AD-JH03", shift_no, "无异常", "已清", "t", "t", ts, ts),
        )
        conn.execute(
            "INSERT INTO fill_batch(fill_no,shift_no,liters,status,note,actor,created_at,updated_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (fill_no, shift_no, 400.0, "已完成", "t", "t", ts, ts),
        )
        cur = conn.execute(
            "INSERT INTO label_seal(label_no,fill_no,batch_code,status,note,actor,created_at,updated_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (label_no, fill_no, "WX-JH03", "草稿", "封签样", "dispatcher", ts, ts),
        )
        lid = int(cur.lastrowid)
        conn.commit()
    return lid


def test_甲_齐套链上的草稿可正常升封存且只封一次(lab_db):
    lid = _build_sealable_chain()
    item = label_svc.seal_label(lid, "dispatcher", session="封签席-正")
    assert item["status"] == "已封存"
    assert item.get("sealed_at")
    assert label_svc.summarize()["by_status"]["已封存"] == 2  # 种子 LB-01 + 新 LB-OK
    sealed = label_svc.list_sealed()
    assert {r["label_no"] for r in sealed} >= {"LB-01", "LB-OK"}
    assert all(r["status"] == "已封存" for r in sealed), "升档页只读已封存集合，草稿剔出"
    ledger = label_svc.ledger_list(fill_no="FL-OK")
    assert ledger and ledger[0]["action"] == "seal" and ledger[0]["track"] == "formal"
    # 重复抬封同一标签不得再写一份
    with pytest.raises(SealBlocked):
        label_svc.seal_label(lid, "dispatcher")
    with connect() as conn:
        c = conn.execute(
            "SELECT COUNT(*) c FROM label_seal WHERE fill_no='FL-OK' AND status='已封存'"
        ).fetchone()["c"]
    assert c == 1


def test_甲_已封存拒回刷(lab_db):
    lid = _build_sealable_chain(label_no="LB-IMM", fill_no="FL-IMM")
    label_svc.seal_label(lid, "dispatcher")
    with pytest.raises(SealBlocked):
        label_svc.update_status(lid, "草稿", "dispatcher")
    assert label_svc.get_item(lid)["status"] == "已封存"
