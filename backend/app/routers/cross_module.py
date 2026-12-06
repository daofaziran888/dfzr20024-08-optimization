"""跨模块路由：dag-graph、job-timeline、模糊匹配等横向功能。"""
from __future__ import annotations

from fastapi import APIRouter, Query

from app.services.book import BookService
from app.services.lend import LendService
from app.services.publish import PublishService
from app.services.restore import RestoreService
from app.services.transcript import TranscriptService
from app.services.version_diff import VersionDiffService

router = APIRouter(prefix="/api", tags=["跨模块"])

publish_svc = PublishService()
restore_svc = RestoreService()
lend_svc = LendService()
transcript_svc = TranscriptService()
book_svc = BookService()
version_diff_svc = VersionDiffService()


@router.get("/dag/publish")
def publish_dag():
    """数字发布流程DAG图数据。"""
    return publish_svc.dag_graph()


@router.get("/timeline/restore")
def restore_timeline():
    """修复工序时间线。"""
    return restore_svc.job_timeline()


@router.get("/timeline/lend")
def lend_timeline():
    """调阅记录时间线。"""
    return lend_svc.lend_timeline()


@router.get("/cross/search/transcript")
def search_transcript(
    q: str = Query(default="", description="模糊搜索关键词"),
    keyword: str | None = Query(default=None, description="q 的别名"),
    limit: int = Query(default=20, ge=1, le=200),
    book: str | None = Query(default=None, description="按古籍编号定位"),
    version: str | None = Query(default=None, description="按对照版本定位"),
    paragraph: str | None = Query(default=None, description="按原文段落定位"),
    selected_id: int | None = Query(default=None, description="已选中的释读稿ID；选定后同名异版本稿不再返回"),
    selected_transcript_id: int | None = Query(default=None, description="selected_id 的别名"),
    include_superseded: bool = Query(default=False, description="是否显示已被替代的历史稿"),
):
    """释读记录模糊匹配搜索：关键词仍是模糊匹配，结果区分已确认与待审核稿。"""
    return transcript_svc.fuzzy_search(
        q or (keyword or ""),
        limit,
        book=book,
        version=version,
        paragraph=paragraph,
        selected_id=selected_id if selected_id is not None else selected_transcript_id,
        include_superseded=include_superseded,
    )


@router.get("/cross/transcript/{entry_id}")
def transcript_detail(entry_id: int):
    """释读稿详情：附带审校分类和当前可引用状态，供版本比对工作台选引用。"""
    detail = transcript_svc.selectable_detail(entry_id)
    if detail is None:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail=f"释读稿 {entry_id} 不存在或已归档")
    return detail


@router.get("/cross/review-slips")
def list_review_slips(
    review_no: str | None = Query(default=None, description="按审校编号查回引用单"),
    review_id: str | None = Query(default=None, description="review_no 的别名"),
    transcript_id: int | None = Query(default=None, description="按实际使用的释读稿查回引用单"),
    release_id: int | None = Query(default=None, description="transcript_id 的别名"),
    application_no: str | None = Query(default=None, description="按申请编号查回引用单"),
    apply_no: str | None = Query(default=None, description="application_no 的别名"),
    include_pending: bool = Query(default=True, description="是否包含受理中的申请"),
):
    """审校引用单检索：已完成校勘可按原审校引用查回使用的稿件与实际结论。"""
    return version_diff_svc.reference_slips(
        review_no=review_no or review_id,
        transcript_id=transcript_id if transcript_id is not None else release_id,
        application_no=application_no or apply_no,
        include_pending=include_pending,
    )


@router.get("/cross/books/confirmed")
def list_confirmed_books():
    """已确认的古籍列表，供其他模块引用。"""
    return book_svc.cross_module_snapshot()
@router.get("/cross/snapshot")
def cross_snapshot():
    """全局跨模块快照：各模块总数与状态分布。"""
    from app.store import store
    modules = {}
    for key in store.module_names():
        rows = store.rows(key)
        modules[key] = {
            "total": len(rows),
            "confirmed": sum(1 for r in rows if r.get("status") == "已确认"),
            "pending": sum(1 for r in rows if r.get("pending")),
            "abnormal": sum(1 for r in rows if r.get("abnormal")),
        }
    return {"modules": modules}