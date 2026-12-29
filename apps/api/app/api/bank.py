from fastapi import APIRouter, Response

from app.api.deps import Current
from app.modules.bank.schemas import BankPage, TagChange
from app.modules.intake import service as intake
from app.modules.intake.schemas import (
    AddToJobIn,
    AddToJobOut,
    BankOptions,
    BankQuery,
    BankSelection,
    ParsedFilter,
    ParseIn,
    TagsIn,
    UndoAddIn,
)

router = APIRouter(tags=["bank"])


@router.post("/bank/search")
def search(body: BankQuery, current: Current) -> BankPage:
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
