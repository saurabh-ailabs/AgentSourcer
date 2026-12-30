from uuid import UUID

from fastapi import APIRouter, Response

from app.api.deps import Current
from app.modules.bank.schemas import Pool, TagChange
from app.modules.intake import service as intake
from app.modules.intake.schemas import (
    AddToJobIn,
    AddToJobOut,
    Alerts,
    BankOptions,
    BankQuery,
    BankSelection,
    ParsedFilter,
    ParseIn,
    PoolChange,
    PoolIn,
    PoolRemoveIn,
    SavedSearch,
    SavedSearchIn,
    SavedSearchUpdate,
    TagsIn,
    TalentPage,
    UndoAddIn,
)

router = APIRouter(tags=["bank"])


@router.post("/bank/search")
def search(body: BankQuery, current: Current) -> TalentPage:
    return intake.bank_search(current, body.filter, body.offset)


@router.get("/bank/options")
def options(current: Current) -> BankOptions:
    return intake.bank_options(current)


@router.post("/bank/tags")
def change_tags(body: TagsIn, current: Current) -> TagChange:
    return intake.bank_change_tags(current, body)


@router.post("/bank/tags/undo", status_code=204)
def undo_tags(body: TagChange, current: Current) -> None:
    intake.bank_undo_tags(current, body)


@router.post("/bank/add-to-job")
def add_to_job(body: AddToJobIn, current: Current) -> AddToJobOut:
    return intake.bank_add_to_job(current, body)


@router.post("/bank/add-to-job/undo")
def undo_add(body: UndoAddIn, current: Current) -> dict[str, int]:
    return {"count": intake.bank_undo_add(current, body.entry_ids)}


@router.post("/bank/export", response_class=Response,
             responses={200: {"content": {"text/csv": {}}}})
def export(body: BankSelection, current: Current) -> Response:
    # BOM so Excel reads UTF-8 names; no-store: the file can hold contact details.
    return Response("\ufeff" + intake.bank_export(current, body), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="candidates.csv"',
                             "Cache-Control": "no-store"})


@router.post("/bank/parse-filter")
def parse_filter(body: ParseIn, current: Current) -> ParsedFilter:
    return intake.bank_parse_filter(current, body.text)


@router.get("/bank/saved-searches")
def saved_searches(current: Current) -> list[SavedSearch]:
    return intake.bank_saved_searches(current)


@router.post("/bank/saved-searches", status_code=201)
def save_search(body: SavedSearchIn, current: Current) -> SavedSearch:
    return intake.bank_save_search(current, body)


@router.patch("/bank/saved-searches/{view_id}", status_code=204)
def update_search(view_id: UUID, body: SavedSearchUpdate, current: Current) -> None:
    intake.bank_update_search(current, view_id, body)


@router.delete("/bank/saved-searches/{view_id}", status_code=204)
def delete_search(view_id: UUID, current: Current) -> None:
    intake.bank_delete_search(current, view_id)


@router.post("/bank/saved-searches/{view_id}/seen", status_code=204)
def search_seen(view_id: UUID, current: Current) -> None:
    intake.bank_search_seen(current, view_id)


@router.get("/bank/alerts")
def alerts(current: Current) -> Alerts:
    return intake.bank_alerts(current)


@router.post("/bank/pools", status_code=201)
def create_pool(body: PoolIn, current: Current) -> Pool:
    return intake.bank_create_pool(current, body.name)


@router.patch("/bank/pools/{pool_id}", status_code=204)
def rename_pool(pool_id: UUID, body: PoolIn, current: Current) -> None:
    intake.bank_rename_pool(current, pool_id, body.name)


@router.delete("/bank/pools/{pool_id}")
def delete_pool(pool_id: UUID, current: Current) -> PoolChange:
    """Returns the members it had, for undo (make the pool again and add them)."""
    return intake.bank_delete_pool(current, pool_id)


@router.post("/bank/pools/{pool_id}/members")
def add_to_pool(pool_id: UUID, body: BankSelection, current: Current) -> PoolChange:
    return intake.bank_add_to_pool(current, pool_id, body)


@router.post("/bank/pools/{pool_id}/members/remove")
def remove_from_pool(pool_id: UUID, body: PoolRemoveIn, current: Current) -> PoolChange:
    return intake.bank_remove_from_pool(current, pool_id, body.ids)
