"""版本比对领域服务：以审校引用单为核心，把校勘申请绑定到确定的释读稿。

流程约定：

1. 校勘人从释读记录检索到稿，按``释读稿ID``（而不是同名文句）提交校勘申请；
2. 申请落库时生成唯一的``审校编号``和``审校引用单``，状态为受理中；
3. 断线重试沿用``申请编号``（或同一份申请指纹）返回原引用单，不重复建单；
4. 版本比对工作台按引用单确认校勘结论，确认后引用单冻结为实际结论；
5. 原稿被新稿确认替代时，未完成的旧申请登记冲突、办理资格与接续责任，
   已确认的校勘记录保持原样；新申请不能引用已被替代的旧稿。
"""
from __future__ import annotations

import hashlib
from datetime import datetime
from typing import Any

from app.services.base import BaseModuleService
from app.services.transcript import (
    is_selectable,
    is_superseded,
    review_category,
    version_text,
)
from app.store import store

# 引用单终态：已确认的校勘记录不再接受修改。
TERMINAL_STATUS = "已确认"


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _text(values: dict[str, Any], *names: str) -> str:
    for name in names:
        value = values.get(name)
        if value is not None and str(value).strip():
            return str(value).strip()
    return ""


def _reference_id(values: dict[str, Any]) -> int | None:
    raw = _text(
        values,
        "释读稿ID", "引用释读稿ID", "审校引用稿ID", "释读稿编号",
        "transcript_id", "transcriptId", "selected_transcript_id",
    )
    if not raw:
        return None
    try:
        return int(raw)
    except ValueError:
        return None


class VersionDiffService(BaseModuleService):
    MODULE = "version_diff"
    ENTITY = "比对记录"
    OPERATION_TERM = "提交确认"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "古籍编号", "对照版本", "异文条数", "校勘结论", "比对日期", "校勘人", "备注",
        "释读稿ID", "审校编号", "申请编号", "受理状态", "记录类别", "办理资格",
        "接续责任", "冲突状态", "冲突说明", "新稿释读稿ID", "确认时间",
    ]
    REQUIRED_FIELDS = ["古籍编号", "对照版本"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {
        "提交确认": "待确认",
        "受理申请": "待确认",
        "提交比对记录": "已确认",
        "确认校勘": "已确认",
        "确认校勘结论": "已确认",
        "撤回记录": "已撤回",
    }
    NEGATIVE_ACTIONS = ["撤回记录"]

    # ---- 申请登记 -------------------------------------------------------
    def create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        # 引用单生成与释读稿校验必须在同一事务里，断线重试才不会并发建出两张单。
        with store.transaction([self.MODULE, "transcript"]):
            return self._create_application(values)

    def _create_application(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        values = dict(values)
        application_no = _text(values, "申请编号", "申请号")
        existing = self._find_application(application_no) if application_no else None
        if existing is None:
            existing = self._find_identical_application(values)
        if existing is not None:
            # 断线重试返回原单；即使原单已确认，也返回同一张引用单，绝不新建。
            return existing, []

        reference_id = _reference_id(values)
        if reference_id is None:
            # 没有引用释读稿的普通比对记录沿用原有登记方式，不生成审校引用单。
            return self._create_plain_comparison(values)
        transcript = store.find("transcript", reference_id)
        if transcript is None:
            return None, [f"释读稿 {reference_id} 不存在或已归档，不能提交校勘申请"]
        if is_superseded(transcript):
            successor = transcript.get("替代释读稿ID")
            return None, [
                f"释读稿 {reference_id} 已被新稿（{successor}）替代，不能作为新的审校引用；"
                "请改用当前有效稿重新提交"
            ]
        if str(transcript.get("status")) == "已撤回":
            return None, [f"释读稿 {reference_id} 已撤回，不能作为审校引用"]

        book = str(values.get("古籍编号") or transcript.get("古籍编号") or "").strip()
        version = str(values.get("对照版本") or "").strip() or version_text(transcript)
        if not book:
            return None, ["缺少必填字段：古籍编号"]
        if not version:
            return None, ["缺少必填字段：对照版本"]
        paragraph = str(transcript.get("原文段落") or "")
        if book != str(transcript.get("古籍编号") or "") and not values.get("允许跨册"):
            # 引用必须落在同一册古籍上，否则同名文句会串册。
            return None, [f"释读稿 {reference_id} 属于古籍 {transcript.get('古籍编号')}，与申请古籍 {book} 不一致"]

        applicant = _text(values, "校勘人", "申请人") or "未署名"
        conclusion = _text(values, "校勘结论", "校勘意见", "结论", "conclusion")
        reference_paragraph = _text(values, "原文段落", "paragraph")
        if reference_paragraph and reference_paragraph != paragraph and transcript.get("原文段落"):
            return None, [
                "申请引用的释读稿原文段落与提交内容不一致，不能用同名文句替代已选稿件；"
                "请回到检索结果重新选择"
            ]

        rows = store.rows(self.MODULE)
        entry_id = max((int(row.get("id", 0)) for row in rows), default=0) + 1
        review_no = self._make_review_no(entry_id, applicant)
        slip = {
            "审校编号": review_no,
            "释读稿ID": reference_id,
            "古籍编号": transcript.get("古籍编号"),
            "对照版本": version_text(transcript),
            "原文段落": paragraph,
            "释读结果": transcript.get("释读结果"),
            "引用时审校状态": review_category(transcript),
            "引用时稿件状态": transcript.get("status"),
            "释读人": transcript.get("释读人"),
            "审校人": transcript.get("审校人"),
            "引用时间": _now(),
            "申请人": applicant,
            "申请编号": application_no or self._fingerprint(values, reference_id),
        }
        entry = {
            "id": entry_id,
            "status": "待确认",
            "pending": True,
            "abnormal": False,
            "古籍编号": book,
            "对照版本": version,
            "异文条数": values.get("异文条数"),
            "校勘结论": conclusion,
            "比对日期": values.get("比对日期") or _now()[:10],
            "校勘人": applicant,
            "备注": values.get("备注"),
            "释读稿ID": reference_id,
            "审校编号": review_no,
            "申请编号": slip["申请编号"],
            "受理状态": "受理中",
            "记录类别": "校勘申请",
            "办理资格": "有效",
            "接续责任": "",
            "冲突状态": "",
            "冲突说明": "",
            "新稿释读稿ID": None,
            "确认时间": "",
            "审校引用单": slip,
        }
        rows.append(entry)
        return entry, []

    def _find_application(self, application_no: str) -> dict[str, Any] | None:
        return next(
            (row for row in store.rows(self.MODULE) if row.get("申请编号") == application_no),
            None,
        )

    def _create_plain_comparison(
        self, values: dict[str, Any]
    ) -> tuple[dict[str, Any] | None, list[str]]:
        """历史用法：没有引用释读稿的版本比对记录直接登记，不绑定审校引用单。"""
        missing = [
            field for field in self.REQUIRED_FIELDS
            if not str(values.get(field) or "").strip()
        ]
        if missing:
            return None, missing
        rows = store.rows(self.MODULE)
        entry = {"id": max((int(row.get("id", 0)) for row in rows), default=0) + 1}
        entry.update({field: values.get(field) for field in self.LIST_FIELDS})
        entry["status"] = self.STATUS_ORDER[0]
        entry["pending"] = True
        entry["abnormal"] = False
        entry["记录类别"] = "普通比对记录"
        entry["受理状态"] = "草稿"
        rows.append(entry)
        return entry, []

    def _find_identical_application(self, values: dict[str, Any]) -> dict[str, Any] | None:
        """没有申请编号时，用稿件ID+申请人+内容识别断线重试的同一次申请。

        即使原单已经确认，同一份申请的重试也返回原引用单，不新建。
        """
        reference_id = _reference_id(values)
        if reference_id is None:
            return None
        applicant = _text(values, "校勘人", "申请人")
        fingerprint = self._fingerprint(values, reference_id)
        for row in store.rows(self.MODULE):
            if row.get("释读稿ID") != reference_id:
                continue
            if str(row.get("status")) == "已撤回":
                continue
            if row.get("校勘人") != applicant:
                continue
            if self._fingerprint(row, reference_id) == fingerprint:
                return row
        return None

    @staticmethod
    def _fingerprint(values: dict[str, Any], reference_id: int) -> str:
        content = "|".join([
            str(reference_id),
            str(values.get("古籍编号") or ""),
            str(values.get("对照版本") or ""),
            str(values.get("异文条数") or ""),
            _text(values, "校勘结论", "校勘意见", "结论"),
        ])
        return "APP-" + hashlib.sha1(content.encode("utf-8")).hexdigest()[:12]

    @staticmethod
    def _make_review_no(entry_id: int, applicant: str) -> str:
        stamp = datetime.now().strftime("%Y%m%d")
        return f"SJ-{stamp}-{entry_id:04d}"

    # ---- 状态流转 -------------------------------------------------------
    def run_action(
        self, entry_id: int, action: str, values: dict[str, Any] | None = None
    ) -> tuple[dict[str, Any] | None, str]:
        with store.transaction([self.MODULE, "transcript"]):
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

        if action == "撤回记录":
            if str(entry.get("status")) == TERMINAL_STATUS:
                return None, "已完成的校勘记录不能撤回，请另行登记更正记录"
            entry["status"] = "已撤回"
            entry["pending"] = True
            entry["abnormal"] = True
            entry["受理状态"] = "已撤回"
            entry["办理资格"] = "已撤回"
            return entry, f"{self.ENTITY}已{action}"

        if target == TERMINAL_STATUS:
            return self._confirm_collation(entry, values)

        # 提交确认：从草稿进入受理中；已完成的记录状态不再回退。
        if str(entry.get("status")) == TERMINAL_STATUS:
            return None, "已完成的校勘记录已确认，不能重复受理"
        if entry.get("冲突状态"):
            return None, self._conflict_message(entry)
        entry["status"] = target
        entry["pending"] = target not in ("已确认", self.STATUS_ORDER[-1])
        entry["abnormal"] = False
        if target == "待确认" and not entry.get("受理状态"):
            entry["受理状态"] = "受理中"
        return entry, f"{self.ENTITY}已{action}"

    def _confirm_collation(
        self, entry: dict[str, Any], values: dict[str, Any]
    ) -> tuple[dict[str, Any] | None, str]:
        provided_no = _text(values, "审校编号", "引用单号")
        if provided_no and provided_no != str(entry.get("审校编号")):
            return None, (
                f"审校编号 {provided_no} 与当前引用单 {entry.get('审校编号')} 不一致，"
                "不能把结论写入另一张引用单"
            )
        if str(entry.get("status")) == TERMINAL_STATUS:
            return entry, "该审校引用单的校勘结论已确认，不再重复写入"
        slip = entry.get("审校引用单") or {}
        if not slip or entry.get("释读稿ID") is None:
            # 历史比对记录没有绑定释读稿，按普通比对记录确认，不生成审校编号。
            conclusion = _text(values, "校勘结论", "校勘意见", "结论") or str(
                entry.get("校勘结论") or ""
            ).strip()
            if not conclusion:
                return None, "请先填写校勘结论，再确认比对记录"
            entry["校勘结论"] = conclusion
            entry["status"] = TERMINAL_STATUS
            entry["pending"] = False
            entry["abnormal"] = False
            entry["记录类别"] = "普通比对记录"
            entry["确认时间"] = _now()
            return entry, f"{self.ENTITY}已确认"

        transcript = store.find("transcript", int(entry["释读稿ID"]))
        if transcript is None:
            return None, "引用单对应的释读稿已归档，无法确认校勘结论"
        if is_superseded(transcript):
            successor = transcript.get("替代释读稿ID")
            self._mark_conflict(entry, transcript, successor)
            return None, self._conflict_message(entry)
        if not is_selectable(transcript):
            return None, "引用单对应的释读稿已撤回，无法确认校勘结论"

        conclusion = _text(values, "校勘结论", "校勘意见", "结论") or str(entry.get("校勘结论") or "").strip()
        if not conclusion:
            return None, "请先填写校勘结论，再按审校引用单确认"

        entry["校勘结论"] = conclusion
        entry["审校编号"] = slip.get("审校编号", entry.get("审校编号"))
        entry["status"] = TERMINAL_STATUS
        entry["pending"] = False
        entry["abnormal"] = False
        entry["受理状态"] = "已确认"
        entry["记录类别"] = "已完成校勘"
        entry["办理资格"] = "已完成"
        entry["确认时间"] = _now()
        entry["确认引用单"] = {
            **slip,
            "确认审校编号": entry["审校编号"],
            "实际确认校勘结论": conclusion,
            "确认时间": entry["确认时间"],
            "确认时稿件": {
                "id": transcript.get("id"),
                "古籍编号": transcript.get("古籍编号"),
                "对照版本": version_text(transcript),
                "原文段落": transcript.get("原文段落"),
                "释读结果": transcript.get("释读结果"),
                "status": transcript.get("status"),
                "审校状态": review_category(transcript),
            },
        }
        return entry, f"{self.ENTITY}已确认，审校编号 {entry['审校编号']} 已关联校勘结论"

    def _mark_conflict(
        self, entry: dict[str, Any], transcript: dict[str, Any], successor: Any
    ) -> None:
        entry["冲突状态"] = "复审替换冲突"
        entry["冲突说明"] = (
            f"原引用释读稿 {entry.get('释读稿ID')} 已被新稿 {successor} 替代，"
            "原申请不得按旧稿确认，须由接续审校人复核"
        )
        entry["新稿释读稿ID"] = successor
        entry["办理资格"] = "原申请保留旧稿快照，旧稿已失去当前办理资格"
        entry["接续责任"] = f"由新稿审校人接续复核（释读稿 {successor}）"
        entry.setdefault("冲突登记时间", _now())

    @staticmethod
    def _conflict_message(entry: dict[str, Any]) -> str:
        return (
            f"原申请对应释读稿 {entry.get('释读稿ID')} 已被新稿替代，"
            f"办理资格：{entry.get('办理资格') or '待核对'}；"
            f"接续责任：{entry.get('接续责任') or '待指派'}。"
            "请核对原申请旧稿快照，并改用新稿重新提交"
        )

    # ---- 引用单检索 -----------------------------------------------------
    def reference_slips(
        self,
        *,
        review_no: str | None = None,
        transcript_id: int | None = None,
        application_no: str | None = None,
        include_pending: bool = True,
    ) -> list[dict[str, Any]]:
        """按原审校引用查回实际使用的稿件与校勘结论。

        已完成校勘在确认时冻结了``确认引用单``，即使稿件后来被替代，也能按
        审校编号查到当时使用的稿件快照和实际确认的结论。
        """
        items = []
        for row in store.rows(self.MODULE):
            if review_no and str(row.get("审校编号")) != review_no:
                continue
            if transcript_id is not None and int(row.get("释读稿ID") or -1) != transcript_id:
                continue
            if application_no and str(row.get("申请编号")) != application_no:
                continue
            if not include_pending and str(row.get("status")) != TERMINAL_STATUS:
                continue
            items.append(self._slip_view(row))
        items.sort(key=lambda item: int(item.get("id", 0)), reverse=True)
        return items

    @staticmethod
    def _slip_view(row: dict[str, Any]) -> dict[str, Any]:
        confirmed = str(row.get("status")) == TERMINAL_STATUS
        confirmed_conclusion = (row.get("确认引用单") or {}).get("实际确认校勘结论")
        if confirmed and not confirmed_conclusion and not row.get("确认引用单"):
            # 普通比对记录（未绑定释读稿）确认后，实际结论就是记录里的校勘结论。
            confirmed_conclusion = row.get("校勘结论")
        return {
            "id": row.get("id"),
            "审校编号": row.get("审校编号"),
            "申请编号": row.get("申请编号"),
            "释读稿ID": row.get("释读稿ID"),
            "古籍编号": row.get("古籍编号"),
            "对照版本": row.get("对照版本"),
            "校勘结论": row.get("校勘结论"),
            "实际确认校勘结论": confirmed_conclusion if confirmed else None,
            "状态": row.get("status"),
            "受理状态": row.get("受理状态"),
            "记录类别": row.get("记录类别"),
            "办理资格": row.get("办理资格"),
            "接续责任": row.get("接续责任"),
            "冲突状态": row.get("冲突状态"),
            "冲突说明": row.get("冲突说明"),
            "新稿释读稿ID": row.get("新稿释读稿ID"),
            "审校引用单": row.get("审校引用单"),
            "确认引用单": row.get("确认引用单"),
            "确认时间": row.get("确认时间"),
        }
