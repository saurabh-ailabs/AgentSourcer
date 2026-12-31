"""Fill the demo workspace with dashboard data (synthetic only): `uv run python -m app.demo`.

Run after `python -m app.seed` and after the demo admin has accepted the invite. It adds
recruiters, business units, teams, a dozen jobs, two events, about a thousand made-up
candidates with six months of stage moves (backdated), sourcing runs and matches. Names and
companies are invented; no email or phone is stored. Runs once: a second run does nothing.

shortcut: writes the other modules' tables directly (like a migration) because the services
always stamp "now" and the history has to be backdated; local demo use only.
"""

import hashlib
import json
import random
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import create_engine, text
from uuid_utils.compat import uuid7

from app.core.config import settings
from app.core.tenant import tenant_session

SLUG = "demo"
MARK = "Sales"  # the business unit this script adds; present means it already ran
NOW = datetime.now(UTC)
rnd = random.Random(7)

RECRUITERS = [("Priya Sample", "recruiter"), ("Arjun Example", "recruiter"),
              ("Neha Demo", "recruitment_lead"), ("Rahul Test", "recruiter"),
              ("Kavya Sample", "recruiter")]
# title, unit, team, openings, status, opened days ago, closed days ago, campus process, size
JOBS = [
    ("Backend engineer (Python)", "Engineering", "Tech hiring", 3, "open", 160, None, 0, 140),
    ("Senior frontend engineer", "Engineering", "Tech hiring", 2, "open", 125, None, 0, 110),
    ("DevOps engineer", "Platform", "Platform hiring", 1, "open", 95, None, 0, 70),
    ("QA automation engineer", "Engineering", "Tech hiring", 2, "on_hold", 140, None, 0, 60),
    ("Machine learning engineer", "Platform", "Platform hiring", 2, "open", 80, None, 0, 90),
    ("Product designer", "Engineering", "Tech hiring", 1, "open", 60, None, 0, 45),
    ("Sales development rep", "Sales", "Business hiring", 8, "open", 175, None, 0, 190),
    ("Account executive", "Sales", "Business hiring", 3, "open", 110, None, 0, 85),
    ("Customer success manager", "Operations", "Business hiring", 2, "open", 75, None, 0, 60),
    ("HR business partner", "Operations", "Business hiring", 1, "closed_filled", 165, 40, 0, 50),
    ("Graduate engineer trainee", "Engineering", "Tech hiring", 10, "open", 100, None, 1, 160),
    ("Data analyst", "Platform", "Platform hiring", 2, "closed_filled", 130, 15, 0, 70),
    ("Site reliability engineer", "Platform", "Platform hiring", 1, "open", 35, None, 0, 30),
]
# Each job's city (name, country); most in India, a few in the US (the launch regions).
CITY = {"Backend engineer (Python)": ("Bengaluru", "IN"),
        "Senior frontend engineer": ("Pune", "IN"),
        "DevOps engineer": ("Hyderabad", "IN"), "QA automation engineer": ("Pune", "IN"),
        "Machine learning engineer": ("San Francisco", "US"),
        "Product designer": ("Bengaluru", "IN"),
        "Sales development rep": ("Gurugram", "IN"), "Account executive": ("New York City", "US"),
        "Customer success manager": ("Austin", "US"), "HR business partner": ("Bengaluru", "IN"),
        "Graduate engineer trainee": ("Hyderabad", "IN"), "Data analyst": ("Pune", "IN"),
        "Site reliability engineer": ("Bengaluru", "IN")}
EVENTS = [("Campus hiring 2027", "campus",
           ["Graduate engineer trainee", "Backend engineer (Python)"]),
          ("Sales hiring sprint", "hiring_drive", ["Sales development rep", "Account executive"])]
SOURCES = [("bank", 30), ("sourcing", 22), ("careers", 17), ("manual", 10), ("resume", 8),
           ("job_board", 5), ("excel", 5), ("referral", 3)]
# chance of moving on from each stage type, and days spent there before deciding
GO_ON = {"sourced": 0.55, "screening": 0.6, "assessment": 0.55, "interview": 0.45,
         "offer": 0.78}
DWELL = {"sourced": (1, 6), "screening": (1, 7), "assessment": (2, 9), "interview": (3, 14),
         "offer": (2, 8), "hired": (0, 0)}
FIRST = ["Aarav", "Diya", "Ishaan", "Ananya", "Kabir", "Meera", "Rohan", "Saanvi", "Vihaan",
         "Tara", "Aditya", "Nisha", "Kiran", "Zoya", "Dev", "Ira", "Yash", "Pooja", "Samar",
         "Leela", "Omar", "Fatima", "Joel", "Maya", "Nikhil", "Ritu", "Sahil", "Asha"]
LAST = ["Sampleton", "Testwala", "Exampur", "Demoray", "Mockerji", "Placeholdar", "Fictiva",
        "Dummykar", "Synthani", "Pretendra"]
COMPANIES = ["Northwind Labs", "Acme Systems", "Globex Retail", "Initech", "Umbrella Health",
             "Contoso Finance", "Fabrikam", "Tailspin Toys"]


def _tenant() -> UUID:
    with create_engine(settings.migration_database_url).connect() as c:
        tenant_id: UUID | None = c.execute(text("SELECT id FROM identity.tenants WHERE slug = :s"),
                                           {"s": SLUG}).scalar()
    if tenant_id is None:
        raise SystemExit("No demo workspace. Run `python -m app.seed` first.")
    return tenant_id


def _at(days_ago: float) -> datetime:
    return NOW - timedelta(days=days_ago, hours=rnd.uniform(0, 8))


def main() -> None:
    t = _tenant()
    with tenant_session(t) as s:
        def q(sql: str, **p: Any) -> Any:
            return s.execute(text(sql), p)

        if q("SELECT 1 FROM identity.business_units WHERE name = :n", n=MARK).first():
            print("Demo data already added.")
            return
        admin = q("SELECT m.user_id FROM identity.memberships m JOIN identity.roles r"
                  " ON r.id = m.role_id WHERE r.system_key = 'tenant_admin' AND m.status ="
                  " 'active' ORDER BY m.number LIMIT 1").scalar()
        if admin is None:
            raise SystemExit("Accept the demo admin's invite (Mailpit) first, then run again.")
        roles: dict[str, UUID] = dict(q("SELECT system_key, id FROM identity.roles").all())
        number = q("SELECT coalesce(max(number), 0) FROM identity.memberships").scalar_one()

        people: list[UUID] = [admin]
        for i, (name, role) in enumerate(RECRUITERS):
            email = name.lower().replace(" ", ".") + "@example.com"
            uid = q("SELECT id FROM identity.users WHERE email = :e", e=email).scalar()
            if uid is None:
                uid = uuid7()
                q("INSERT INTO identity.users (id, email, full_name, status, created_at)"
                  " VALUES (:id, :e, :n, 'active', :at)", id=uid, e=email, n=name, at=_at(220))
            q("INSERT INTO identity.memberships (id, tenant_id, user_id, role_id, status,"
              " joined_at, number) VALUES (:id, :t, :u, :r, 'active', :at, :n)",
              id=uuid7(), t=t, u=uid, r=roles[role], at=_at(210), n=number + i + 1)
            people.append(uid)

        units = dict(q("SELECT name, id FROM identity.business_units").all())
        for name in ("Engineering", "Platform", "Sales", "Operations"):
            if name not in units:
                units[name] = uuid7()
                q("INSERT INTO identity.business_units (id, tenant_id, name) VALUES (:id, :t, :n)",
                  id=units[name], t=t, n=name)
        teams = dict(q("SELECT name, id FROM identity.teams").all())
        crew = {"Tech hiring": people[1:3] + [admin], "Platform hiring": people[3:5] + [admin],
                "Business hiring": people[4:6]}
        for name, members in crew.items():
            if name not in teams:
                teams[name] = uuid7()
                q("INSERT INTO identity.teams (id, tenant_id, name) VALUES (:id, :t, :n)",
                  id=teams[name], t=t, n=name)
            for u in members:
                q("INSERT INTO identity.team_members (tenant_id, team_id, user_id) VALUES"
                  " (:t, :tm, :u) ON CONFLICT DO NOTHING", t=t, tm=teams[name], u=u)

        versions = [r.current_version_id for r in q(
            "SELECT current_version_id FROM workspace.processes"
            " WHERE current_version_id IS NOT NULL ORDER BY (name ILIKE '%campus%'),"
            " archived_at IS NOT NULL,"
            " (SELECT count(*) FILTER (WHERE sla_days IS NOT NULL) FROM workspace.stages"
            "  WHERE process_version_id = current_version_id) DESC").all()]
        campus = q("SELECT current_version_id FROM workspace.processes WHERE name ILIKE"
                   " '%campus%' AND current_version_id IS NOT NULL").scalar() or versions[0]

        def stages(version: UUID) -> list[Any]:
            return list(q("SELECT st.id, st.type, (SELECT s2.id FROM workspace.statuses s2 WHERE"
                     " s2.stage_id = st.id ORDER BY s2.is_default DESC, s2.position LIMIT 1)"
                     " AS status_id FROM workspace.stages st WHERE st.process_version_id = :v"
                     " ORDER BY st.position", v=version).all())

        order = ["sourced", "screening", "assessment", "interview", "offer", "hired"]

        def in_order(v: UUID) -> bool:
            types = [x.type for x in stages(v) if x.type in order]
            return types == sorted(types, key=order.index)

        main_version = next((v for v in versions if in_order(v)), versions[0])
        versions = [main_version]
        flow = {v: stages(v) for v in {main_version, campus}}
        job_ids: dict[str, UUID] = {}
        entries: list[dict[str, Any]] = []
        moves: list[dict[str, Any]] = []
        profiles: list[dict[str, Any]] = []
        candidates: list[dict[str, Any]] = []
        hired_in: dict[UUID, list[tuple[UUID, UUID]]] = {}

        def person(created: datetime, origin: str, owner: UUID) -> UUID:
            pid, cid = uuid7(), uuid7()
            title = rnd.choice(["Engineer", "Senior engineer", "Analyst", "Associate",
                                "Specialist", "Consultant", "Lead"])
            profiles.append({"id": pid, "t": t, "n": f"{rnd.choice(FIRST)} {rnd.choice(LAST)}",
                             "ti": title, "co": rnd.choice(COMPANIES),
                             "exp": rnd.randint(6, 180), "at": created,
                             "fresh": created + timedelta(days=rnd.randint(0, 60))})
            candidates.append({"id": cid, "t": t, "p": pid, "u": owner, "o": origin,
                               "at": created})
            return cid

        for (title, unit, team, openings, status, opened, closed, is_campus,
             size) in JOBS:
            jid = job_ids[title] = uuid7()
            owner = rnd.choice(crew[team])
            version = campus if is_campus else versions[0]
            q("INSERT INTO workspace.jobs (id, tenant_id, title, work_mode, openings, status,"
              " bu_id, team_id, owner_id, process_version_id, created_by, created_at,"
              " updated_at, closed_at, exp_min, exp_max) VALUES (:id, :t, :ti, :wm, :o, :st,"
              " :bu, :tm, :ow, :v, :ow, :at, :at, :cl, :emin, :emax)",
              id=jid, t=t, ti=title, wm=rnd.choice(["onsite", "hybrid", "remote"]), o=openings,
              st=status, bu=units[unit], tm=teams[team], ow=owner, v=version, at=_at(opened),
              cl=_at(closed) if closed else None, emin=0 if is_campus else 2,
              emax=1 if is_campus else 8)
            place = s.execute(text(
                "SELECT geonames_id FROM taxonomy.places WHERE name = :n AND country_code = :c"
                " ORDER BY population DESC LIMIT 1"),
                {"n": CITY[title][0], "c": CITY[title][1]}).scalar()
            if place:  # skipped when the cities aren't loaded (load_places)
                q("INSERT INTO workspace.job_locations (tenant_id, job_id, place_id, position)"
                  " VALUES (:t, :j, :p, 0)", t=t, j=jid, p=place)
            steps = [x for x in flow[version] if x.type != "rejected"]
            rejected = next((x for x in flow[version] if x.type == "rejected"), None)
            end_days = closed if closed else (20 if status == "on_hold" else 0)
            for _ in range(size):
                source = rnd.choices([x for x, _ in SOURCES], [w for _, w in SOURCES])[0]
                added = _at(rnd.uniform(end_days + 1, opened - 1))
                by = owner if rnd.random() < 0.7 else rnd.choice(people)
                cid = person(added - timedelta(days=rnd.randint(0, 120)) if source == "bank"
                             else added, source, by)
                eid = uuid7()
                at, i, outcome = added, 0, "active"
                path: list[tuple[Any, datetime]] = [(steps[0], at)]
                while True:
                    lo, hi = DWELL.get(steps[i].type, (1, 6))
                    nxt = at + timedelta(days=rnd.uniform(lo, hi) if hi else 0)
                    if steps[i].type == "hired":
                        if len(hired_in.get(jid, [])) >= openings:  # the job is full: they
                            path.pop()  # stayed at the offer and turned it down
                            outcome = "withdrawn"
                        else:
                            outcome = "hired"
                        break
                    if nxt > NOW - timedelta(days=end_days):
                        break  # still here today (or when the job stopped)
                    if status == "open" and at > NOW - timedelta(days=45) and rnd.random() < 0.2:
                        break  # waiting on someone: still here, some past the time limit
                    boost = 0.15 if source == "referral" else 0
                    full = len(hired_in.get(jid, [])) >= openings
                    if i + 1 < len(steps) and steps[i + 1].type == "offer" and full:
                        boost = -1.0  # the openings are filled: no more offers
                    if rnd.random() < GO_ON.get(steps[i].type, 0.5) + boost and i + 1 < len(steps):
                        i, at = i + 1, nxt
                        path.append((steps[i], at))
                        continue
                    if rnd.random() < 0.85 and rejected is not None:
                        path.append((rejected, nxt))
                        outcome = "rejected"
                    else:
                        outcome = "withdrawn"
                    break
                if outcome == "active" and status != "open":
                    outcome = "withdrawn"  # the job stopped; they left the pipeline
                last_stage, last_at = path[-1]
                entries.append({"id": eid, "t": t, "j": jid, "c": cid, "st": last_stage.id,
                                "ss": last_stage.status_id, "o": outcome, "src": source,
                                "by": by, "at": added, "ent": last_at, "act": last_at})
                prev = None
                for stage, when in path:
                    moves.append({"t": t, "e": eid, "fs": prev.id if prev else None,
                                  "fss": prev.status_id if prev else None, "ts": stage.id,
                                  "tss": stage.status_id, "by": by if prev is None
                                  else (owner if rnd.random() < 0.75 else rnd.choice(people)),
                                  "at": when})
                    prev = stage
                if outcome == "hired":
                    hired_in.setdefault(jid, []).append((eid, cid))

        for _ in range(240):  # people in the bank who aren't in any pipeline
            person(_at(rnd.uniform(0, 190)), rnd.choice(["bank", "sourcing", "careers",
                                                          "excel"]), rnd.choice(people))
        s.execute(text(
            "INSERT INTO bank.profiles (id, tenant_id, full_name, current_title, current_company,"
            " total_experience_months, provenance, last_refreshed_at, created_at, updated_at)"
            " VALUES (:id, :t, :n, :ti, :co, :exp, CAST('{\"source\": \"demo\"}' AS jsonb),"
            " :fresh, :at, :at)"), profiles)
        s.execute(text(
            "INSERT INTO bank.candidates (id, tenant_id, profile_id, owner_id, origin,"
            " created_by, created_at, updated_at) VALUES (:id, :t, :p, :u, :o, :u, :at, :at)"),
            candidates)
        s.execute(text(
            "INSERT INTO workspace.pipeline_entries (id, tenant_id, job_id, candidate_id,"
            " stage_id, status_id, outcome, source, added_by, added_at, stage_entered_at,"
            " last_activity_at) VALUES (:id, :t, :j, :c, :st, :ss, :o, :src, :by, :at, :ent,"
            " :act)"), entries)
        s.execute(text(
            "INSERT INTO workspace.stage_moves (tenant_id, pipeline_entry_id, from_stage_id,"
            " from_status_id, to_stage_id, to_status_id, moved_by, moved_at) VALUES (:t, :e,"
            " :fs, :fss, :ts, :tss, :by, :at)"), moves)

        # Sourcing: a few finished runs per job; people added from the bank or a run were
        # accepted from one, with a score; others found were left or turned down.
        by_job: dict[UUID, list[dict[str, Any]]] = {}
        for e in entries:
            by_job.setdefault(e["j"], []).append(e)
        profile_of = {c["id"]: c["p"] for c in candidates}
        spare = [c["id"] for c in candidates[-240:]]
        matches = []
        for title, jid in job_ids.items():
            brief = uuid7()
            q("INSERT INTO sourcing.briefs (id, tenant_id, job_id, version, content_hash,"
              " content, created_at) VALUES (:id, :t, :j, 1, :h, CAST(:c AS jsonb), :at)",
              id=brief, t=t, j=jid, h=hashlib.sha256(title.encode()).digest(),
              c=json.dumps({"title": title}), at=_at(170))
            mine = sorted((e for e in by_job.get(jid, []) if e["src"] in ("bank", "sourcing")),
                          key=lambda e: e["at"])
            runs = []
            for k in range(max(1, len(mine) // 25)):
                started = mine[k * 25]["at"] - timedelta(hours=2) if mine else _at(30)
                rid = uuid7()
                runs.append((rid, started))
                q("INSERT INTO sourcing.runs (id, tenant_id, job_id, brief_id, depth,"
                  " requested_count, connectors, status, started_by, created_at, started_at,"
                  " finished_at) VALUES (:id, :t, :j, :b, 'standard', 50, :cn, 'completed',"
                  " :u, :at, :at, :fin)", id=rid, t=t, j=jid, b=brief,
                  cn=["bank", "github"], u=rnd.choice(people), at=started,
                  fin=started + timedelta(minutes=rnd.randint(3, 12)))
            for n, e in enumerate(mine):
                rid, started = runs[min(n // 25, len(runs) - 1)]
                score = max(35, min(98, round(rnd.gauss(72, 11))))
                matches.append(_match(t, rid, profile_of[e["c"]], e["c"], n, score, "accepted",
                                      e["by"], e["at"], e["id"]))
            for rid, started in runs:
                for n, cid in enumerate(rnd.sample(spare, rnd.randint(15, 30))):
                    score = max(10, min(90, round(rnd.gauss(52, 14))))
                    decision = rnd.choice(["pending", "rejected", "rejected", "saved"])
                    matches.append(_match(t, rid, profile_of[cid], cid, 100 + n, score,
                                          decision, None if decision == "pending"
                                          else rnd.choice(people),
                                          None if decision == "pending"
                                          else started + timedelta(days=1), None))
        s.execute(text(
            "INSERT INTO sourcing.matches (id, tenant_id, run_id, profile_id, candidate_id,"
            " rank, final_score, feature_score, features, source_connectors, decision,"
            " decision_reason, decided_by, decided_at, pipeline_entry_id) VALUES (:id, :t, :r,"
            " :p, :c, :rank, :f, :f, CAST(:feat AS jsonb), :cn, :d, :dr, :by, :at, :e)"),
            matches)

        for n, (name, kind, titles) in enumerate(EVENTS):
            ev = uuid7()
            q("INSERT INTO workspace.events (id, tenant_id, name, type, start_date, end_date,"
              " owner_id, status, created_by, created_at) VALUES (:id, :t, :n, :k, :sd, :ed,"
              " :u, 'active', :u, :at)", id=ev, t=t, n=name, k=kind,
              sd=(NOW - timedelta(days=90 - 30 * n)).date(),
              ed=(NOW + timedelta(days=30 + 15 * n)).date(), u=people[3], at=_at(100))
            for pos, title in enumerate(titles):
                q("INSERT INTO workspace.event_jobs (tenant_id, event_id, job_id, position)"
                  " VALUES (:t, :e, :j, :p)", t=t, e=ev, j=job_ids[title], p=pos)
    print(f"Added {len(job_ids)} jobs, {len(candidates)} candidates, {len(entries)} pipeline"
          f" entries, {len(moves)} stage moves and {len(matches)} sourcing matches.")


def _match(t: UUID, run: UUID, profile: UUID, candidate: UUID, rank: int, score: int,
           decision: str, by: UUID | None, at: datetime | None,
           entry: UUID | None) -> dict[str, Any]:
    f = round(score / 100, 2)
    return {"id": uuid7(), "t": t, "r": run, "p": profile, "c": candidate, "rank": rank + 1,
            "f": score, "cn": ["bank"], "d": decision, "by": by, "at": at, "e": entry,
            "dr": "missing_skill" if decision == "rejected" else None,
            "feat": json.dumps({"must_have": f, "title": f, "experience": 0.6, "semantic": f,
                                "nice_to_have": 0.5, "location": 0.8, "recency": 0.7})}


if __name__ == "__main__":
    main()
