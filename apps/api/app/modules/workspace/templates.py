"""System process templates (PRD §6.3). A process made from one is a copy: editing it never
changes the template. The first status of each stage is its default."""

from app.modules.workspace.schemas import StageIn, StatusIn, Template

NS, IP, OK, NO = "not_started", "in_progress", "completed", "failed_dropped"


def _stage(name: str, type_: str, color: str, statuses: list[tuple[str, str]],
           sla: int | None = None) -> StageIn:
    return StageIn.model_validate({
        "name": name, "type": type_, "color": color, "sla_days": sla,
        "statuses": [StatusIn.model_validate({"name": n, "category": c, "is_default": i == 0})
                     for i, (n, c) in enumerate(statuses)],
    })


_OFFER = _stage("Offer", "offer", "orange",
                [("Preparing", NS), ("Sent", IP), ("Accepted", OK), ("Declined", NO)], 7)
_HIRED = _stage("Hired", "hired", "lime", [("Joining", NS), ("Joined", OK), ("No-show", NO)])
_REJECTED = _stage("Rejected", "rejected", "pink", [("Rejected", NO)])

TEMPLATES = [
    Template(key="standard_tech", name="Standard Tech Hiring",
             description="Screening, a technical assessment and interviews, then offer.",
             stages=[
                 _stage("Sourced", "sourced", "slate",
                        [("New", NS), ("Contacted", IP), ("Interested", OK),
                         ("Not interested", NO)]),
                 _stage("Screening", "screening", "sky",
                        [("Pending", NS), ("Scheduled", IP), ("Passed", OK), ("Failed", NO)], 5),
                 _stage("Assessment", "assessment", "violet",
                        [("Pending", NS), ("Sent", IP), ("Completed", OK), ("Failed", NO)], 7),
                 _stage("Interview", "interview", "indigo",
                        [("To schedule", NS), ("Scheduled", IP), ("Feedback pending", IP),
                         ("Passed", OK), ("Failed", NO)], 10),
                 _OFFER, _HIRED, _REJECTED,
             ]),
    Template(key="campus", name="Campus Hiring",
             description="Registration, aptitude test, group discussion and interviews.",
             stages=[
                 _stage("Registration", "sourced", "slate",
                        [("Pending", NS), ("Invited", IP), ("Completed", OK), ("Dropped", NO)]),
                 _stage("Aptitude test", "assessment", "violet",
                        [("Pending", NS), ("Taken", IP), ("Cleared", OK), ("Not cleared", NO)]),
                 _stage("Group discussion", "screening", "sky",
                        [("Pending", NS), ("Cleared", OK), ("Not cleared", NO)]),
                 _stage("Technical interview", "interview", "indigo",
                        [("To schedule", NS), ("Scheduled", IP), ("Passed", OK), ("Failed", NO)]),
                 _stage("HR interview", "interview", "teal",
                        [("To schedule", NS), ("Scheduled", IP), ("Passed", OK), ("Failed", NO)]),
                 _OFFER, _HIRED, _REJECTED,
             ]),
    Template(key="volume", name="Volume / BPO Hiring",
             description="Fast phone screen and skills test for many hires at once.",
             stages=[
                 _stage("Sourced", "sourced", "slate",
                        [("New", NS), ("Contacted", IP), ("Interested", OK), ("No answer", NO)]),
                 _stage("Phone screen", "screening", "sky",
                        [("Pending", NS), ("Passed", OK), ("Failed", NO)], 2),
                 _stage("Skills test", "assessment", "violet",
                        [("Pending", NS), ("Sent", IP), ("Passed", OK), ("Failed", NO)], 3),
                 _stage("Operations interview", "interview", "indigo",
                        [("To schedule", NS), ("Scheduled", IP), ("Passed", OK),
                         ("Failed", NO)], 3),
                 _OFFER, _HIRED, _REJECTED,
             ]),
    Template(key="executive", name="Executive Search",
             description="Longlist to shortlist, panel interviews and references.",
             stages=[
                 _stage("Longlist", "sourced", "slate",
                        [("Identified", NS), ("Approached", IP), ("Interested", OK),
                         ("Declined", NO)]),
                 _stage("Shortlist", "screening", "sky",
                        [("Under review", NS), ("Shortlisted", OK), ("Not shortlisted", NO)]),
                 _stage("First meeting", "interview", "indigo",
                        [("To schedule", NS), ("Scheduled", IP), ("Positive", OK),
                         ("Not a fit", NO)]),
                 _stage("Panel interview", "interview", "teal",
                        [("To schedule", NS), ("Scheduled", IP), ("Passed", OK), ("Failed", NO)]),
                 _stage("References", "custom", "violet",
                        [("Requested", NS), ("In progress", IP), ("Cleared", OK),
                         ("Concerns", NO)]),
                 _OFFER, _HIRED, _REJECTED,
             ]),
]
BY_KEY = {t.key: t for t in TEMPLATES}
BLANK = [_stage("New", "sourced", "slate", [("Pending", NS)])]
