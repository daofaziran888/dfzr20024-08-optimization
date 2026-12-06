"""释读记录领域服务：按古籍/对照版本/原文段落定位审校稿，模糊匹配搜索。

一个释读稿被新稿确认替代后仍保留为历史记录（status 不变），但会带
``替代释读稿ID`` 且不再出现在可引用结果里。这样已经完成的校勘记录不会
因为新稿确认被改写，新申请也不会误选旧稿。
"""
from __future__ import annotations
from datetime import datetime
from typing import Any

from app.services.base import BaseModuleService
from app.store import store

PENDING_STATUS = ("草稿", "待确认")
VERSION_UNKNOWN = "未标注"


def review_category(row: dict[str, Any]) -> str:
    """把内部状态翻译成检索结果上的审校分类。

    已确认的审校稿与尚未审校的草稿/待确认稿必须能一眼区分；被新稿替代的
    旧稿单独标为已替代，避免与“当前有效稿”混在一起。
    """
    if row.get("替代释读稿ID"):
        return "已替代"
    status = str(row.get("status") or "")
    if status == "已确认":
        return "已确认"
    if status in PENDING_STATUS:
        return "待审核"
    return "已撤回"


def is_superseded(row: dict[str, Any]) -> bool:
    return bool(row.get("替代释读稿ID"))


def version_text(row: dict[str, Any]) -> str:
    """历史数据可能没有对照版本；统一成可检索、可比较的占位值。"""
    return str(row.get("对照版本") or VERSION_UNKNOWN).strip() or VERSION_UNKNOWN


def is_settled(row: dict[str, Any]) -> bool:
    """已确认（审校完成）且没有被替代的释读稿。"""
    return str(row.get("status") or "") == "已确认" and not is_superseded(row)


def is_selectable(row: dict[str, Any]) -> bool:
    """可以作为新的审校引用：未撤回、未被替代。"""
    return str(row.get("status") or "") != "已撤回" and not is_superseded(row)


def transcript_key(row: dict[str, Any]) -> tuple[str, str]:
    """同一册书里同一段原文是同一个审校位置。

    对照版本只是这段原文的释读稿版本标签：版本B的新意见确认后可以替换
    版本A的旧稿，因此定位键不能把版本号算进去。
    """
    return (
        str(row.get("古籍编号") or ""),
        str(row.get("原文段落") or ""),
    )


def _coverage(kw: str, text: str) -> int:
    """关键词字符覆盖率，用于同名文本较多时把完整命中的稿排在前面。"""
    if not kw or not text:
        return 0
    return sum(1 for char in set(kw) if char in text)


class TranscriptService(BaseModuleService):
    MODULE = "transcript"
    ENTITY = "释读稿"
    OPERATION_TERM = "提交确认"
    ACTION_HOLD = None
    LIST_FIELDS = ["古籍编号", "对照版本", "原文段落", "释读结果", "释读人", "释读日期", "审校人", "备注"]
    REQUIRED_FIELDS = ["古籍编号", "原文段落", "释读结果"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"提交确认": "待确认", "提交释读稿": "已确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        missing = [
            field for field in self.REQUIRED_FIELDS
            if not str(values.get(field) or "").strip()
        ]
        if missing:
            return None, missing
        values = dict(values)
        # 对照版本是定位审校稿的必填维度；历史调用没有该字段时给出可检索的默认值。
        values["对照版本"] = str(values.get("对照版本") or "未标注").strip() or "未标注"
        rows = store.rows(self.MODULE)
        entry = {"id": max((int(row.get("id", 0)) for row in rows), default=0) + 1}
        entry.update({field: values.get(field) for field in self.LIST_FIELDS})
        entry["status"] = self.STATUS_ORDER[0]
        entry["pending"] = True
        entry["abnormal"] = False
        rows.append(entry)
        return entry, []

    def fuzzy_search(
        self,
        keyword: str,
        limit: int = 20,
        *,
        book: str | None = None,
        version: str | None = None,
        paragraph: str | None = None,
        selected_id: int | None = None,
        include_superseded: bool = False,
    ) -> list[dict[str, Any]]:
        """在原文段落和释读结果中模糊匹配；可同时按古籍、对照版本、原文段落收窄。

        ``selected_id`` 表示当前待提交列表里已经选定的稿。选定版本A之后，
        同一册书、同一原文段落但属于版本B的同名稿不会再出现在候选结果中，
        避免把版本B误加进待提交结果。
        """
        rows = store.rows(self.MODULE)
        kw = (keyword or "").strip().casefold()
        selected = store.find(self.MODULE, int(selected_id)) if selected_id is not None else None
        selected_version = version_text(selected) if selected else ""
        selected_paragraph = str(selected.get("原文段落") or "") if selected else ""
        selected_book = str(selected.get("古籍编号") or "") if selected else ""

        results: list[dict[str, Any]] = []
        for row in rows:
            if not include_superseded and is_superseded(row):
                continue
            book_value = str(row.get("古籍编号") or "")
            version_value = version_text(row)
            paragraph_value = str(row.get("原文段落") or "")
            transcript_value = str(row.get("释读结果") or "")

            if book and book.strip().casefold() not in book_value.casefold():
                continue
            if version and version.strip().casefold() != version_value.casefold():
                continue
            if paragraph and paragraph.strip().casefold() not in paragraph_value.casefold():
                continue
            if selected and book_value == selected_book and paragraph_value == selected_paragraph \
                    and version_value != selected_version:
                continue

            score = 0
            if kw:
                original_lower = paragraph_value.casefold()
                transcript_lower = transcript_value.casefold()
                if kw == original_lower:
                    score += 60
                elif kw in original_lower:
                    score += 35
                if kw == transcript_lower:
                    score += 60
                elif kw in transcript_lower:
                    score += 35
                score += _coverage(kw, original_lower) * 2
                score += _coverage(kw, transcript_lower) * 2
                # 关键词模糊匹配同时覆盖释读人、审校人和备注，便于从人名定位稿。
                for field in ("释读人", "审校人", "备注"):
                    field_value = str(row.get(field) or "").casefold()
                    if kw in field_value:
                        score += 20
                if score == 0:
                    continue
            # 明确指定了古籍/版本时，精确落在该维度的结果优先。
            if book and book.strip().casefold() == book_value.casefold():
                score += 12
            if version and version.strip().casefold() == version_value.casefold():
                score += 12
            if paragraph and paragraph.strip().casefold() == paragraph_value.casefold():
                score += 12
            # 已确认的审校稿优先于待审核稿展示，但仍保留两类标记。
            if is_settled(row):
                score += 6

            results.append({
                **row,
                "对照版本": version_value,
                "_relevance": score,
                "审校状态": review_category(row),
                "可引用": is_selectable(row),
                "是否已确认": is_settled(row),
                "是否待审核": review_category(row) == "待审核",
            })

        results.sort(key=lambda item: (-item["_relevance"], str(item.get("对照版本")), int(item.get("id", 0))))
        return results[:limit]

    def selectable_detail(self, entry_id: int) -> dict[str, Any] | None:
        """返回释读稿详情，附带可引用判断和当前审校分类。"""
        row = store.find(self.MODULE, int(entry_id))
        if row is None:
            return None
        return {
            **row,
            "审校状态": review_category(row),
            "可引用": is_selectable(row),
            "是否已确认": is_settled(row),
        }

    # ---- 状态流转 -------------------------------------------------------
    def run_action(
        self, entry_id: int, action: str, values: dict[str, Any] | None = None
    ) -> tuple[dict[str, Any] | None, str]:
        # 确认新稿会同时改写版本比对里的已受理申请，两个模块必须同一事务提交。
        with store.transaction([self.MODULE, "version_diff"]):
            return self._run_action(entry_id, action, values or {})

    def _run_action(
        self, entry_id: int, action: str, values: dict[str, Any]
    ) -> tuple[dict[str, Any] | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        target = self.ACTION_RULES.get(action)
        if target is None:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"

        if action == "提交释读稿":
            return self._confirm_entry(entry)
        if action == "撤回记录":
            if is_superseded(entry):
                return None, "该释读稿已被更新的审校稿替代，不能再撤回"
            entry["status"] = "已撤回"
            entry["pending"] = True
            entry["abnormal"] = True
            self._flag_applications(entry, reason="原审校稿已撤回")
            return entry, f"{self.ENTITY}已{action}"

        entry["status"] = target
        entry["pending"] = target not in ("已确认", self.STATUS_ORDER[-1])
        entry["abnormal"] = action in self.NEGATIVE_ACTIONS
        return entry, f"{self.ENTITY}已{action}"

    def _confirm_entry(self, entry: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        if is_superseded(entry):
            return None, "该释读稿已被更新的审校稿替代，不能再确认"
        if str(entry.get("status")) == "已撤回":
            return None, "已撤回的释读稿不能确认"

        replaced: list[int] = []
        key = transcript_key(entry)
        # 同一册书同一原文段落只保留一个当前有效稿。确认的是较新的稿时，较旧的
        # 草稿/待审/已确认稿转为历史快照；比它更新的待审稿仍保留，等它自己的审校人
        # 确认后再接替，版本A与版本B因此不会双双成为当前有效稿。
        for other in store.rows(self.MODULE):
            if other.get("id") == entry.get("id") or is_superseded(other):
                continue
            if transcript_key(other) != key:
                continue
            if int(other.get("id", 0)) >= int(entry.get("id", 0)):
                continue
            if str(other.get("status")) not in ("草稿", "待确认", "已确认"):
                continue
            other["替代释读稿ID"] = entry["id"]
            other["替代时间"] = datetime.now().isoformat(timespec="seconds")
            replaced.append(int(other["id"]))
        entry["status"] = "已确认"
        entry["pending"] = False
        entry["abnormal"] = False
        entry["确认时间"] = datetime.now().isoformat(timespec="seconds")
        if replaced:
            entry["取代释读稿ID"] = replaced
            for old_id in replaced:
                self._flag_applications(
                    store.find(self.MODULE, old_id),
                    new_entry=entry,
                    reason="复审替换：新稿确认后旧稿不再作为当前有效稿",
                )
        return entry, f"{self.ENTITY}已确认"

    def _flag_applications(
        self,
        old_entry: dict[str, Any] | None,
        *,
        new_entry: dict[str, Any] | None = None,
        reason: str = "",
    ) -> None:
        """给引用旧稿、尚未完成的校勘申请登记冲突与接续责任。

        已完成（已确认）的校勘记录是真实发生过的校勘结论，必须保持原样，
        因此这里只标记受理中/草稿状态的申请。
        """
        if old_entry is None:
            return
        old_id = old_entry.get("id")
        for row in store.rows("version_diff"):
            if row.get("释读稿ID") != old_id:
                continue
            if str(row.get("status")) == "已确认":
                continue
            if str(row.get("status")) == "已撤回":
                continue
            row["冲突状态"] = "复审替换冲突"
            row["冲突说明"] = reason
            row["办理资格"] = "原申请保留原稿快照，可继续核对原申请；新申请不得再引用旧稿"
            if new_entry is not None:
                row["新稿释读稿ID"] = new_entry.get("id")
                row["接续责任"] = (
                    f"由新稿审校人接续复核（释读稿 {new_entry.get('id')}，"
                    f"审校人 {new_entry.get('审校人') or '待指派'}）"
                )
            else:
                row["接续责任"] = "原稿已撤回，由审校负责人重新指派接续人"
            row["冲突登记时间"] = datetime.now().isoformat(timespec="seconds")

    def domain_snapshot(self) -> dict[str, Any]:
        rows = store.rows(self.MODULE)
        by_status = {
            status: sum(1 for row in rows if row.get("status") == status)
            for status in self.STATUS_ORDER
        }
        categories = {
            "已确认": sum(1 for row in rows if review_category(row) == "已确认"),
            "待审核": sum(1 for row in rows if review_category(row) == "待审核"),
            "已替代": sum(1 for row in rows if review_category(row) == "已替代"),
        }
        return {
            "module": self.MODULE, "entity": self.ENTITY,
            "artifact": f"{self.ENTITY}状态记录", "count": len(rows),
            "by_status": by_status, "abnormal": sum(1 for r in rows if r.get("abnormal")),
            "by_review_category": categories,
            "selectable": sum(1 for row in rows if is_selectable(row)),
        }
