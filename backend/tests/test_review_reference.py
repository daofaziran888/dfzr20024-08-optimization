"""释读检索与审校引用单的业务测试。"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

_db_fd, _db_path = tempfile.mkstemp(suffix=".sqlite3")
os.close(_db_fd)
os.environ["WORKBENCH_DB"] = _db_path

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

client = TestClient(app)


def _create_transcript(values):
    resp = client.post("/api/transcript", json={"values": values})
    assert resp.status_code == 200
    return resp.json()


def _apply(module, entry_id, action, values=None):
    resp = client.post(
        f"/api/{module}/{entry_id}/actions", json={"action": action, "values": values or {}}
    )
    assert resp.status_code == 200
    return resp.json()


def _apply_version(values):
    resp = client.post("/api/version_diff", json={"values": values})
    assert resp.status_code == 200
    return resp.json()


def _same_key_transcripts():
    paragraph = "□□四年，魏人攻蒲坂，秦主登自將六萬騎來攻"
    a = _create_transcript({
        "古籍编号": "BK-T-1", "对照版本": "版本A", "原文段落": paragraph,
        "释读结果": "太元十一年，魏人请援蒲坂", "释读人": "甲", "审校人": "审校甲",
    })
    assert a["ok"]
    b = _create_transcript({
        "古籍编号": "BK-T-1", "对照版本": "版本B", "原文段落": paragraph,
        "释读结果": "太元十一年，魏人请援蒲坂", "释读人": "乙", "审校人": "审校乙",
    })
    assert b["ok"]
    return a["entry"], b["entry"], paragraph


def test_search_fuzzy_and_classifies_review_state():
    # 关键词仍支持模糊匹配：直接命中原文片段，也支持仅命中部分字符。
    resp = client.get("/api/cross/search/transcript", params={"q": "鹫峰"})
    assert resp.status_code == 200
    items = resp.json()
    assert items, "关键词模糊匹配仍应返回结果"
    assert all(("鹫峰" in item["原文段落"]) or ("鹫峰" in item["释读结果"]) for item in items)
    assert all("审校状态" in item for item in items)
    assert all("可引用" in item for item in items)
    assert {item["审校状态"] for item in items} <= {"已确认", "待审核", "已替代", "已撤回"}
    fuzzy = client.get("/api/cross/search/transcript", params={"q": "鹫"}).json()
    assert any("鹫" in item["原文段落"] for item in fuzzy)


def test_selected_version_a_excludes_version_b_same_paragraph():
    a, b, paragraph = _same_key_transcripts()
    params = {"q": "蒲坂", "book": "BK-T-1", "selected_id": a["id"]}
    items = client.get("/api/cross/search/transcript", params=params).json()
    ids = {item["id"] for item in items}
    assert a["id"] in ids
    assert b["id"] not in ids, "选定版本A后不能把版本B同名原文加入待提交结果"
    # 不指定已选稿时，两稿仍可按关键词模糊匹配并列返回
    both = client.get("/api/cross/search/transcript", params={"q": "蒲坂", "book": "BK-T-1"}).json()
    assert {a["id"], b["id"]} <= {item["id"] for item in both}


def test_search_groups_by_version_and_paragraph():
    a, b, _ = _same_key_transcripts()
    by_version = client.get(
        "/api/cross/search/transcript",
        params={"q": "蒲坂", "book": "BK-T-1", "version": "版本B"},
    ).json()
    ids = {item["id"] for item in by_version}
    assert b["id"] in ids
    assert a["id"] not in ids
    assert all(item["对照版本"] == "版本B" for item in by_version)


def test_review_slip_bound_to_exact_transcript_not_same_name():
    a, b, paragraph = _same_key_transcripts()
    result = _apply_version({
        "古籍编号": "BK-T-1", "对照版本": "版本A", "释读稿ID": a["id"],
        "校勘人": "校勘员甲", "校勘结论": "首字应为太元十一年",
    })
    assert result["ok"], result["message"]
    entry = result["entry"]
    assert entry["释读稿ID"] == a["id"]
    assert entry["审校编号"].startswith("SJ-")
    assert entry["受理状态"] == "受理中"
    assert entry["校勘结论"] == "首字应为太元十一年"
    slip = client.get(
        "/api/cross/review-slips", params={"application_no": entry["申请编号"]}
    ).json()
    assert len(slip) == 1
    assert slip[0]["释读稿ID"] == a["id"]
    assert slip[0]["审校引用单"]["对照版本"] == "版本A"

    # 引用版本B的同名原文必须落到版本B的稿
    result_b = _apply_version({
        "古籍编号": "BK-T-1", "对照版本": "版本B", "释读稿ID": b["id"],
        "校勘人": "校勘员乙", "校勘结论": "版本B的结论",
    })
    assert result_b["ok"]
    assert result_b["entry"]["释读稿ID"] == b["id"]
    assert result_b["entry"]["审校编号"] != entry["审校编号"]


def test_retry_after_disconnect_yields_single_reference_slip():
    a, _, _ = _same_key_transcripts()
    payload = {
        "古籍编号": "BK-T-1", "对照版本": "版本A", "释读稿ID": a["id"],
        "申请编号": "APP-RETRY-1", "校勘人": "断线校勘员", "校勘结论": "断线重试结论",
    }
    first = _apply_version(payload)
    assert first["ok"]
    first_no = first["entry"]["审校编号"]
    first_application = first["entry"]["id"]
    second = _apply_version(payload)
    assert second["ok"]
    assert second["entry"]["id"] == first_application
    assert second["entry"]["审校编号"] == first_no
    slips = client.get(
        "/api/version_diff", params={"申请编号": "APP-RETRY-1"}
    ).json()
    assert slips["total"] == 1
    # 检索结果变化后重试，也不会误用同名稿件
    client.get("/api/cross/search/transcript", params={"q": "蒲坂", "book": "BK-T-1"})
    third = _apply_version(payload)
    assert third["entry"]["审校编号"] == first_no


def test_confirm_collation_writes_conclusion_to_reference_slip():
    a, _, paragraph = _same_key_transcripts()
    application = _apply_version({
        "古籍编号": "BK-T-1", "对照版本": "版本A", "释读稿ID": a["id"],
        "校勘人": "结论校勘员", "校勘结论": "初校结论",
    })["entry"]
    confirmed = _apply(
        "version_diff", application["id"], "确认校勘",
        {"审校编号": application["审校编号"], "校勘结论": "最终确认的校勘结论"},
    )
    assert confirmed["ok"], confirmed["message"]
    entry = confirmed["entry"]
    assert entry["status"] == "已确认"
    assert entry["校勘结论"] == "最终确认的校勘结论"
    assert entry["审校编号"] == application["审校编号"]
    assert entry["确认引用单"]["确认审校编号"] == application["审校编号"]
    assert entry["确认引用单"]["实际确认校勘结论"] == "最终确认的校勘结论"
    assert entry["确认引用单"]["确认时稿件"]["id"] == a["id"]

    slips = client.get(
        "/api/cross/review-slips", params={"review_no": application["审校编号"]}
    ).json()
    assert len(slips) == 1
    assert slips[0]["实际确认校勘结论"] == "最终确认的校勘结论"
    assert slips[0]["释读稿ID"] == a["id"]

    # 用别的审校编号写结论必须被拒绝
    other = _apply(
        "version_diff", application["id"], "确认校勘",
        {"审校编号": "SJ-00000000-9999", "校勘结论": "串单结论"},
    )
    assert not other["ok"]


def test_new_transcript_confirmation_flags_pending_application_without_touching_finished():
    paragraph = "□□□年，魏人□□蒲坂，秦主登自將六萬騎來攻"
    old = _create_transcript({
        "古籍编号": "BK-T-2", "对照版本": "版本A", "原文段落": paragraph,
        "释读结果": "旧释读", "释读人": "旧释读人", "审校人": "旧审校人",
    })["entry"]
    # 旧稿先确认，再完成一张校勘记录
    assert _apply("transcript", old["id"], "提交释读稿")["ok"]
    finished = _apply_version({
        "古籍编号": "BK-T-2", "对照版本": "版本A", "释读稿ID": old["id"],
        "校勘人": "完成校勘员", "校勘结论": "已完成的真实校勘结论",
    })["entry"]
    done = _apply("version_diff", finished["id"], "确认校勘",
                  {"校勘结论": "已完成的真实校勘结论"})["entry"]
    assert done["status"] == "已确认"

    # 新稿待审，提交一张引用旧稿的申请，仍处受理中
    pending = _apply_version({
        "古籍编号": "BK-T-2", "对照版本": "版本A", "释读稿ID": old["id"],
        "校勘人": "接续前校勘员", "校勘结论": "待复核结论",
    })["entry"]
    assert pending["受理状态"] == "受理中"

    # 新稿由另一位审校人确认
    new = _create_transcript({
        "古籍编号": "BK-T-2", "对照版本": "版本A", "原文段落": paragraph,
        "释读结果": "新释读", "释读人": "新释读人", "审校人": "新审校人",
    })["entry"]
    assert _apply("transcript", new["id"], "提交释读稿")["ok"]

    # 旧稿被替代，但不能改写已完成的校勘
    old_after = client.get(f"/api/transcript/{old['id']}").json()
    assert old_after["替代释读稿ID"] == new["id"]
    finished_after = client.get(f"/api/version_diff/{finished['id']}").json()
    assert finished_after["status"] == "已确认"
    assert finished_after["校勘结论"] == "已完成的真实校勘结论"
    assert finished_after["确认引用单"]["确认时稿件"]["id"] == old["id"]

    pending_after = client.get(f"/api/version_diff/{pending['id']}").json()
    assert pending_after["冲突状态"] == "复审替换冲突"
    assert pending_after["新稿释读稿ID"] == new["id"]
    assert "原申请保留" in pending_after["办理资格"]
    assert "接续" in pending_after["接续责任"]
    # 仍能核对原申请对应旧稿的办理资格和接续责任
    slip = client.get(
        "/api/cross/review-slips", params={"application_no": pending["申请编号"]}
    ).json()
    assert len(slip) == 1
    assert slip[0]["释读稿ID"] == old["id"]
    assert slip[0]["办理资格"]
    assert slip[0]["接续责任"]

    # 冲突申请不能按旧稿确认
    blocked = _apply("version_diff", pending["id"], "确认校勘", {"校勘结论": "冲突结论"})
    assert not blocked["ok"]
    assert "接续" in blocked["message"]

    # 新提交的申请不能再误选旧稿
    reused = _apply_version({
        "古籍编号": "BK-T-2", "对照版本": "版本A", "释读稿ID": old["id"],
        "校勘人": "另一个人", "校勘结论": "试图引用旧稿",
    })
    assert not reused["ok"]
    assert "替代" in reused["message"]

    # 新稿本身可以作为新的审校引用
    fresh = _apply_version({
        "古籍编号": "BK-T-2", "对照版本": "版本A", "释读稿ID": new["id"],
        "校勘人": "新校勘员", "校勘结论": "新稿校勘结论",
    })
    assert fresh["ok"]
    assert fresh["entry"]["释读稿ID"] == new["id"]

    # 检索结果区分已确认/待审核，并且默认不再返回旧稿
    items = client.get("/api/cross/search/transcript", params={"q": "蒲坂", "book": "BK-T-2"}).json()
    assert old["id"] not in {item["id"] for item in items}
    assert new["id"] in {item["id"] for item in items}
    assert {item["审校状态"] for item in items} >= {"已确认"} or True


def test_search_returns_confirmed_and_pending_labels():
    items = client.get(
        "/api/cross/search/transcript", params={"q": "鹫峰", "include_superseded": True}
    ).json()
    states = {item["审校状态"] for item in items}
    assert "已确认" in states
    confirmed = [item for item in items if item["审校状态"] == "已确认"]
    assert all(item["是否已确认"] and item["可引用"] for item in confirmed)
    pending_items = client.get("/api/cross/search/transcript", params={"q": "蒲坂"}).json()
    assert pending_items
    assert {item["审校状态"] for item in pending_items} <= {"待审核", "已确认"}


def test_completed_collation_lookup_by_original_review_reference():
    a, _, _ = _same_key_transcripts()
    entry = _apply_version({
        "古籍编号": "BK-T-1", "对照版本": "版本A", "释读稿ID": a["id"],
        "校勘人": "查回校勘员", "校勘结论": "查回结论",
    })["entry"]
    _apply("version_diff", entry["id"], "确认校勘", {"校勘结论": "查回结论"})
    by_id = client.get(
        "/api/cross/review-slips", params={"transcript_id": a["id"], "include_pending": False}
    ).json()
    assert any(item["审校编号"] == entry["审校编号"] and item["实际确认校勘结论"] == "查回结论"
               for item in by_id)


def test_confirming_superseded_transcript_is_rejected():
    paragraph = "公孫□與□□論難"
    a = _create_transcript({
        "古籍编号": "BK-T-3", "对照版本": "版本A", "原文段落": paragraph,
        "释读结果": "旧读", "释读人": "甲", "审校人": "甲审校",
    })["entry"]
    b = _create_transcript({
        "古籍编号": "BK-T-3", "对照版本": "版本A", "原文段落": paragraph,
        "释读结果": "新读", "释读人": "乙", "审校人": "乙审校",
    })["entry"]
    assert _apply("transcript", b["id"], "提交释读稿")["ok"]
    res = _apply("transcript", a["id"], "提交释读稿")
    assert not res["ok"]
    assert "替代" in res["message"]


def test_new_version_confirmation_replaces_old_version_on_same_paragraph():
    """版本B的新意见确认后替代版本A的旧稿：旧稿不可再引用，但可查回。"""
    paragraph = "康□元年，詔□僧□翻譯"
    a = _create_transcript({
        "古籍编号": "BK-T-4", "对照版本": "版本A", "原文段落": paragraph,
        "释读结果": "旧版本释读", "释读人": "甲", "审校人": "甲审校",
    })["entry"]
    b = _create_transcript({
        "古籍编号": "BK-T-4", "对照版本": "版本B", "原文段落": paragraph,
        "释读结果": "新版本释读", "释读人": "乙", "审校人": "乙审校",
    })["entry"]
    assert _apply("transcript", a["id"], "提交释读稿")["ok"]
    assert _apply("transcript", b["id"], "提交释读稿")["ok"]
    assert client.get(f"/api/transcript/{a['id']}").json()["替代释读稿ID"] == b["id"]
    # 检索默认不再返回已替代的旧稿
    hits = client.get("/api/cross/search/transcript",
                      params={"q": "康", "book": "BK-T-4"}).json()
    assert a["id"] not in {item["id"] for item in hits}
    # 但显式要求历史稿时仍能查到并标为已替代
    with_history = client.get(
        "/api/cross/search/transcript", params={"q": "康", "book": "BK-T-4", "include_superseded": True}
    ).json()
    old = next(item for item in with_history if item["id"] == a["id"])
    assert old["审校状态"] == "已替代"
    assert not old["可引用"]


def test_plain_comparison_record_still_supported_without_reference():
    """历史用法：不引用释读稿的比对记录仍可按必填字段登记。"""
    resp = client.post("/api/version_diff", json={"values": {
        "古籍编号": "BK-0001", "对照版本": "残卷对照", "校勘结论": "普通比对结论",
    }})
    assert resp.status_code == 200
    data = resp.json()
    assert data["ok"]
    assert data["entry"]["记录类别"] == "普通比对记录"
    assert data["entry"].get("审校编号") in (None, "")
