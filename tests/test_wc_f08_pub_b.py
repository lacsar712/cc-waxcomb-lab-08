# -*- coding: utf-8 -*-
"""test_wc_f08_pub_b · LB-景洪-03 失败测乙

蜡规章齐套灯不得把「叠轨草稿」误涂成可升档绿：
- hive_gate 联读种子班次 SH-梅林01：焦点标签是草稿 LB-02，同灌装批已有正式封存 LB-01；
  readiness 的 seal_label / 单轨灯必须红，并带拦阻码；
- 纯齐套且无叠轨的草稿仍应绿（不得把正常升档也误杀）；
- 蜡规旁注/影子账：败改/拦阻影标 warn/red 且轨=shadow，正式首封才是 ok/formal；
- label_svc 升档读口只挂已封存集合，草稿剔出，不与正式轨并列。

修复前本文件必红：wax_rules 只看焦点草稿自身状态，seal_label 对 LB-02 报 ok=True。
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path("/workspace")
sys.path.insert(0, str(ROOT / "backend"))

import db  # noqa: E402
from db import ensure_db  # noqa: E402
from seed import seed_data  # noqa: E402
from services import hive_gate, label_svc, wax_rules  # noqa: E402


@pytest.fixture()
def lab_db(tmp_path, monkeypatch):
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setattr(db, "DATA", data)
    monkeypatch.setattr(db, "DB_PATH", data / "waxcomb.sqlite3")
    ensure_db()
    seed_data()
    return data


def _check(readiness, code):
    return next(c for c in readiness["checks"] if c["code"] == code)


def test_乙_联读叠轨草稿_封签灯必须红带拦阻码(lab_db):
    snap = hive_gate.snapshot("SH-梅林01")
    assert snap["label"]["label_no"] == "LB-02" and snap["label"]["status"] == "草稿"
    # 联读快照必须显式带出同轨全部标签与单轨裁决
    assert "labels" in snap and len(snap["labels"]) >= 2
    tracks = snap["label_tracks"]
    assert tracks["fill_no"] == "FL-01"
    assert tracks["conflict"] is True
    assert tracks["sealed_count"] == 1 and tracks["draft_count"] >= 1

    seal = _check(snap["readiness"], "seal_label")
    assert seal["ok"] is False, "叠轨草稿不得亮可升档绿"
    assert seal.get("block_code"), "红灯须带拦阻码"
    assert ("单轨" in seal["detail"] or "封存" in seal["detail"])

    track_check = _check(snap["readiness"], "label_single_track")
    assert track_check["ok"] is False
    assert snap["readiness"]["blocked_count"] >= 1
    # 齐套灯汇总不得是「主链可继续」式全绿
    assert "可继续" not in snap["readiness"]["summary_zh"] or snap["readiness"]["blocked_count"]


def test_乙_择轨读正式封存标签时灯为已封存态(lab_db):
    # 升档前择标签读轨：显式选 LB-01（已封存）作为焦点
    snap = hive_gate.snapshot("SH-梅林01", label_id=1)
    assert snap["label"]["label_no"] == "LB-01"
    seal = _check(snap["readiness"], "seal_label")
    assert seal["ok"] is False  # 已封存本身不可再升
    assert seal.get("block_code")


def test_乙_纯齐套无叠轨草稿_封签灯保持绿(lab_db):
    snap = {
        "shift_no": "SH-CLEAN",
        "hive": {"status": "正式"},
        "shift": {"status": "已收工"},
        "comb": {"status": "已抽"},
        "extract": {"gap_hours": 80.0, "status": "已落桶"},
        "moisture": {"status": "已测"},
        "adulteration": {"status": "已清"},
        "fill": {"fill_no": "FL-CLEAN", "status": "已完成"},
        "label": {"id": 9001, "label_no": "LB-CLEAN", "fill_no": "FL-CLEAN", "status": "草稿"},
        "labels": [{"id": 9001, "label_no": "LB-CLEAN", "fill_no": "FL-CLEAN", "status": "草稿"}],
    }
    r = wax_rules.readiness_from_snapshot(snap)
    seal = _check(r, "seal_label")
    assert seal["ok"] is True, f"齐套单草稿应可升档，实际：{seal}"
    track = _check(r, "label_single_track")
    assert track["ok"] is True


def test_乙_蜡规旁注_拦阻影不得误标首封绿(lab_db):
    lid = next(r["id"] for r in label_svc.list_drafts() if r["label_no"] == "LB-02")
    with pytest.raises(Exception):
        label_svc.seal_label(lid, "dispatcher", session="乙席")
    # 旁证独立账册：拦阻的草稿偷封沉入影子轨，只读可查
    shadows = label_svc.shadow_list(fill_no="FL-01")
    assert shadows, "草稿抬封被拦须留旁证影子"
    assert all(s["track"] == "shadow" for s in shadows)
    assert any(s["label_no"] == "LB-02" for s in shadows)
    assert all(s.get("draft_imprint") for s in shadows), "封存函须改绑旁层草稿印"

    notes = wax_rules.seal_side_notes(fill_no="FL-01")
    assert notes, "蜡规旁注口须存在并给出绿/影区分"
    formal = [n for n in notes if n["track"] == "formal"]
    shadow = [n for n in notes if n["track"] == "shadow"]
    assert formal and all(n["color"] == "ok" for n in formal), "正式首封才绿"
    assert shadow and all(n["color"] != "ok" for n in shadow), "败改/拦阻影绝不得标绿"

    # 收束后升档列表只挂正式封存轨，草稿剔出、不并列
    sealed = label_svc.list_sealed()
    assert [r["label_no"] for r in sealed] == ["LB-01"] or all(r["status"] == "已封存" for r in sealed)
    assert not any(r["label_no"] == "LB-02" for r in sealed)
    drafts = label_svc.list_drafts()
    assert all(r["status"] == "草稿" for r in drafts)
    assert not any(r["status"] == "已封存" for r in drafts)


def test_乙_gate_triage_带出叠轨拦阻提示(lab_db):
    tri = hive_gate.triage()
    refs = " ".join(i.get("ref", "") + i.get("text", "") for i in tri["items"])
    assert "LB-02" in refs
    assert ("单轨" in refs or "冒充" in refs or "封存" in refs)
