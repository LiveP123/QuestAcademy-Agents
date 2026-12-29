"""
Stage 4: the full team loop. All messages go through the travel agent and into the trace.
Usage (from repo root):  py your_solution/yourProjectCode/orchestrate.py s2
Model answers are cached in yourProjectCode/cache/<scenario>/, so a rerun continues where it stopped.
Exit code 3 means the Gemini quota is exhausted.
"""
import json, pathlib, re, sys

import agents, budget
from common import HERE, ROOT, QuotaExhausted, data, hard_checks, scenario, wish_checks

MAX_ROUNDS = 3
OUTPUTS = ROOT / "your_solution/outputs"
OWNERS = {"destination-logistics": "destination_logistics", "itinerary": "itinerary"}


class Run:
    def __init__(self, sid):
        self.sid, self.scn = sid, scenario(sid)
        self.cache = HERE / "cache" / sid
        self.trace = []
        self.comparison = []  # the budget agent's price per destination

    def log(self, agent, action, summary, round_no, **extra):
        if not 1 <= round_no <= MAX_ROUNDS:
            raise RuntimeError(f"round {round_no} is over the limit of {MAX_ROUNDS}")
        self.trace.append(dict(step=len(self.trace) + 1, agent=agent, action=action,
                               summary=str(summary), round=round_no, **extra))
        print(f"[{self.sid}] {round_no} {agent} {action}: {str(summary)[:150]}", flush=True)


def documents_for(dest, traveler_ids):
    return [{"doc_id": d, "traveler_ids": list(traveler_ids)}
            for d in data("rules")["destinations"][dest]["documents"]]


def compare(run):
    """Destination agent offers a package per destination; the budget agent prices every one."""
    run.log("travel_agent", "propose", "פותח משימה ומבקש השוואה של כל היעדים המותרים", 1, to="destination_logistics")
    out, _ = agents.destination_logistics(run.sid, cache=run.cache)
    options = {o.get("destination"): o for o in out.get("options", [])}
    missing = [d for d in run.scn["destinations_allowed"] if d not in options]
    if missing:
        raise RuntimeError(f"destination agent skipped {missing}")
    run.log("destination_logistics", "propose",
            "חבילה לכל יעד: " + "; ".join(f"{d}: {options[d].get('assessment', '')}"
                                          for d in run.scn["destinations_allowed"]), 1, to="travel_agent")
    run.log("travel_agent", "propose", "מבקש תמחור לכל היעדים בהשוואה", 1, to="budget")
    priced = []
    for dest in run.scn["destinations_allowed"]:
        o = options[dest]
        ids = [t["id"] for t in run.scn["travelers"]]
        report = budget.run({"scenario_id": run.sid, "plan": {
            "destination": dest, "transport": o.get("transport", []), "lodging": o.get("lodging", []),
            "days": [], "documents": documents_for(dest, ids)}})
        floor = budget.cheapest(run.sid, dest)
        priced.append({"destination": dest, "option_base_total": report.get("total"),
                       "option_violations": report["violations"],
                       "legal_and_affordable": floor["possible"], "why_not": floor["reasons"],
                       "min_base_total": floor["min_total"], "cheapest": floor.get("cheapest")})
    text = "; ".join(f"{p['destination']}: בסיס {p['option_base_total']}, מינימום אפשרי {p['min_base_total']}"
                     + ("" if p["legal_and_affordable"] else " (לא אפשרי: " + ", ".join(p["why_not"]) + ")")
                     for p in priced)
    run.log("budget", "propose", text, 1, to="travel_agent")
    run.comparison = [{k: p[k] for k in ("destination", "option_base_total", "min_base_total",
                                         "legal_and_affordable", "why_not")} for p in priced]
    return out, priced


def base_failures(sid, choice, relax):
    """Hard constraints that transport, lodging and documents break on their own, with no activities."""
    fails = hard_checks(sid, dict(choice, days=[]), relax)["failures"]
    return [f for f in fails if "budget.total" not in f]


def revise_choice(run, choice, draft, context, requests, relax, round_no, extra):
    """Ask for a fix. A fix that breaks a hard constraint is rejected and sent back once with the reason."""
    shape = lambda f: re.sub(r"\d+", "", f)  # the same failure with a different amount is not a new one
    known = {shape(f) for f in base_failures(run.sid, choice, relax)}
    payload = dict(context, mode="revise", fixed_destination=choice["destination"], previous=choice,
                   requests=requests)
    for attempt in (1, 2):
        out, _ = agents.destination_logistics(run.sid, payload, cache=run.cache)
        revised = as_choice(out, choice["destination"], context["traveler_ids"])
        run.log("destination_logistics", "revise", out.get("summary", "עדכן תחבורה ולינה"),
                round_no, to="travel_agent", **extra)
        if revised["destination"] != choice["destination"]:
            reasons = [f"היעד נקבע כבר ל-{choice['destination']} ואסור להעביר ל-{revised['destination']}"]
        else:
            reasons = [f for f in base_failures(run.sid, revised, relax) if shape(f) not in known]
        if not reasons:
            return revised, out.get("tradeoffs", draft)
        run.log("travel_agent", "revise", "התיקון נדחה והבחירה הקודמת נשארת: " + " | ".join(reasons),
                round_no, **({"to": "destination_logistics"} if attempt == 1 else {}), **extra)
        payload = dict(payload, rejected_revision=revised, rejection_reasons=reasons)
    return choice, draft


def team_loop(run, choice, draft, relax=(), alt=None):
    """Build a plan in up to MAX_ROUNDS rounds. Returns (plan, open critic issues) or (None, failures)."""
    extra = {} if alt is None else {"alternative": alt}
    ids = choice["traveler_ids"]
    context = {"relaxes": list(relax), "traveler_ids": ids, "comparison_prices": run.comparison}
    best, previous, requests, failures = None, None, {}, []
    for round_no in range(1, MAX_ROUNDS + 1):
        if requests.get("destination-logistics"):
            choice, draft = revise_choice(run, choice, draft, context, requests["destination-logistics"],
                                          relax, round_no, extra)

        # budget room for activities, from the budget agent
        base = budget.run({"scenario_id": run.sid, "relax": list(relax),
                           "plan": dict(choice, days=[]), "options": []})
        feedback = None
        if previous:  # the previous activities priced against the current transport and lodging
            priced = budget.run({"scenario_id": run.sid, "relax": list(relax),
                                 "plan": dict(choice, days=previous["days"])})
            feedback = {k: priced.get(k) for k in ("total", "group_budget", "violations",
                                                   "amount_to_cut", "activity_costs")}
        out, _ = agents.itinerary(run.sid, choice, dict(
            context, draft_tradeoffs=draft, budget_before_activities=base, budget_feedback=feedback,
            wish_feedback=wish_checks(run.sid, dict(choice, **previous), relax) if previous else [],
            previous=previous, requests=requests.get("itinerary", [])), cache=run.cache)
        previous = {"days": objects(out.get("days")), "tradeoffs": objects(out.get("tradeoffs"))}
        run.log("itinerary", "revise" if round_no > 1 else "propose", out.get("summary", "הציע מסלול"),
                round_no, to="travel_agent", **extra)

        plan = dict(choice, days=previous["days"], tradeoffs=previous["tradeoffs"])
        report = budget.run({"scenario_id": run.sid, "relax": list(relax), "plan": plan, "options": "auto"})
        plan["budget"] = {"total": report.get("total"), "by_category": report.get("by_category", {})}
        summary = "; ".join(report["violations"]) or f"בתקציב: {report['total']} ש\"ח"
        cut = report.get("amount_to_cut") or {}
        if cut.get("group") or cut.get("travelers"):
            summary += f". להוריד לפחות: לקבוצה {cut['group']}" + "".join(
                f", ל-{i} {v}" for i, v in cut["travelers"].items()) + ". צורף פירוט עלות לכל פעילות"
        run.log("budget", report["action"], summary, round_no,
                to="travel_agent", **extra)

        review, _ = agents.critic(run.sid, plan, report, relax, extra=context, cache=run.cache)
        run.log("critic", review["action"],
                review["summary"] or "; ".join(i["problem"] for i in review["issues"]) or "אין ליקויים",
                round_no, to="travel_agent", **extra)

        failures = review["tool_result"]["failures"] + report["violations"]
        if not failures:
            best = (plan, [] if review["action"] == "approve" else review["issues"])
            if review["action"] == "approve":
                return best
        if round_no == MAX_ROUNDS:
            break

        route, _ = agents.travel_agent({
            "mode": "route", "round": round_no, "scenario": run.scn, **context,
            "budget": {"action": report["action"], "violations": report["violations"]},
            "critic": {"action": review["action"], "issues": review["issues"]}}, cache=run.cache)
        requests = {}
        for m in objects(route.get("messages")):
            to = str(m.get("to", "")).replace("_", "-")  # both spellings appear in the prompts
            if to in OWNERS:
                requests.setdefault(to, []).append(str(m.get("request", "")))
        if not requests:  # a veto is never dropped
            requests = {"itinerary": [i["problem"] for i in review["issues"]] + report["violations"]}
        for target, texts in requests.items():
            run.log("travel_agent", "revise", " | ".join(texts), round_no + 1, to=OWNERS[target], **extra)
    return best if best else (None, failures)


def objects(value):
    """The dicts of a model-made list; anything else is dropped."""
    return [x for x in value if isinstance(x, dict)] if isinstance(value, list) else []


def as_choice(out, dest, ids):
    p = out.get("proposal", out)
    return {"destination": p.get("destination", dest), "traveler_ids": list(ids),
            "transport": p.get("transport", []), "lodging": p.get("lodging", []),
            "documents": p.get("documents", [])}


def finish(run, plan, issues, **extra):
    """Critic issues still open after the last round are shown, not hidden."""
    for i in issues:
        plan["tradeoffs"].append({"issue": i["problem"], "decision": "לא טופל בתוך 3 סבבים, נשאר פתוח לבדיקה",
                                  "reason": "הערה של סוכן המבקר. האילוצים הקשיחים נבדקו ועומדים"})
    return plan


def solve_feasible(run, options_out, priced):
    ids = [t["id"] for t in run.scn["travelers"]]
    possible = [p["destination"] for p in priced if p["legal_and_affordable"]]
    run.log("travel_agent", "propose", "מעביר את המחירים לבחירת יעד", 1, to="destination_logistics")
    request = {"mode": "choose", "your_options": options_out.get("options"), "budget_prices": priced}
    out, _ = agents.destination_logistics(run.sid, request, cache=run.cache)
    choice = as_choice(out, None, ids)
    if choice["destination"] not in possible:
        problem = f"{choice['destination']} אינו אפשרי. בחר יעד מתוך: {', '.join(possible)}"
        run.log("travel_agent", "revise", problem, 2, to="destination_logistics")
        out, _ = agents.destination_logistics(run.sid, dict(request, requests=[problem]), cache=run.cache)
        choice = as_choice(out, None, ids)
    if choice["destination"] not in possible:
        raise RuntimeError(f"destination agent chose {choice['destination']}, possible: {possible}")
    run.log("destination_logistics", "propose", out.get("summary", choice["destination"]), 1, to="travel_agent")
    run.log("travel_agent", "propose", "מבקש מסלול ליעד ולתחבורה שנבחרו", 1, to="itinerary")
    plan, issues = team_loop(run, choice, out.get("tradeoffs", []))
    if plan is None:
        raise RuntimeError(f"no valid plan after {MAX_ROUNDS} rounds, though one exists: {issues}")
    finish(run, plan, issues)
    last = run.trace[-1]["round"]
    run.log("travel_agent", "approve",
            "התוכנית מוכנה" + (f". {len(issues)} הערות מבקר נשארו פתוחות ונרשמו ב-tradeoffs" if issues else ""), last)
    return {"scenario_id": run.sid, "status": "feasible", **plan}


CITIES = {"ETH": "אילת", "ATH": "אתונה", "LON": "לונדון"}
MODES = {"bus": "באוטובוס", "flight": "בטיסה"}


def question_for_noa(scn, violated, alternatives):
    """One question for Noa, filled from a template by each alternative's relaxes, names and total."""
    world_, options = budget.world(), []
    for alt in alternatives:
        relax, total = alt["relaxes"], alt["budget"]["total"]
        out = [t["name"] for t in scn["travelers"] if t["id"] not in alt["traveler_ids"]]
        modes = sorted({world_.transport[t["transport_id"]]["mode"] for t in alt["transport"]})
        text = " ".join([CITIES[alt["destination"]], " ו".join(MODES[m] for m in modes),
                         "בלי " + " ובלי ".join(out) if out else "עם כולם"])
        gives_up = []
        if "abroad_only" in relax:
            gives_up.append('בוויתור על יעד בחו"ל')
        if "budget" in relax:
            over = total - scn["group_budget_ils"]
            gives_up.append(f'בחריגה של {over:,} ש"ח מתקציב הקבוצה' if over > 0 else "בחריגה מתקרה אישית")
        if "passport" in relax:
            gives_up.append("בתנאי שיוסדר תוקף הדרכון הנדרש")
        options.append(", ".join([text] + gives_up) + f' ({total:,} ש"ח)')
    return f"אי אפשר לקיים את כל האילוצים ({'; '.join(violated)}). מה לבחור: {', או '.join(options)}?"


def solve_infeasible(run, priced):
    violated = [r for p in priced for r in p["why_not"]]
    possible = budget.relaxations(run.sid)
    run.log("budget", "veto", "אין יעד שעומד בכל האילוצים: " + "; ".join(violated), 1, to="travel_agent")
    pick, _ = agents.travel_agent({"mode": "escalate", "scenario": run.scn, "violated_constraints": violated,
                                   "possible_relaxations": [dict(p, index=i) for i, p in enumerate(possible)]},
                                  cache=run.cache)
    chosen = []
    for i in pick.get("chosen", []):
        if isinstance(i, int) and 0 <= i < len(possible) and possible[i] not in chosen:
            chosen.append(possible[i])
    if len(chosen) < 2:
        raise RuntimeError(f"travel agent chose fewer than 2 alternatives: {pick}")
    run.log("travel_agent", "escalate", pick.get("summary", "אי אפשר לעמוד בכל האילוצים; בונה חלופות"), 1)

    alternatives, notes = [], []
    for n, option in enumerate(chosen, 1):
        ids = [t["id"] for t in run.scn["travelers"] if t["id"] not in option["excluded"]]
        run.log("travel_agent", "propose", f"חלופה {n}: {option['destination']}, משחררת {option['relaxes']}",
                1, to="destination_logistics", alternative=n)
        context = {"relaxes": option["relaxes"], "traveler_ids": ids}
        out, _ = agents.destination_logistics(run.sid, dict(context, mode="alternative", alternative=option),
                                              cache=run.cache)
        choice = as_choice(out, option["destination"], ids)
        run.log("destination_logistics", "propose", out.get("summary", option["destination"]), 1,
                to="travel_agent", alternative=n)
        plan, issues = team_loop(run, choice, out.get("tradeoffs", []), option["relaxes"], alt=n)
        if plan is None:
            raise RuntimeError(f"alternative {n} failed after {MAX_ROUNDS} rounds: {issues}")
        finish(run, plan, issues)
        alternatives.append({"relaxes": option["relaxes"], **plan})
        notes.append({"alternative": n, "relaxes": option["relaxes"], "destination": plan["destination"],
                      "traveler_ids": ids, "total": plan["budget"]["total"]})

    question = question_for_noa(run.scn, violated, alternatives)
    run.log("travel_agent", "escalate", question, 1, to="noa")
    return {"scenario_id": run.sid, "status": "infeasible", "violated_constraints": violated,
            "question_for_human": question, "alternatives": alternatives}


def main():
    if len(sys.argv) not in (2, 3):
        sys.exit("usage: orchestrate.py s1|s2|s3|s4 [output folder]")
    run = Run(sys.argv[1])
    try:
        options_out, priced = compare(run)
        if any(p["legal_and_affordable"] for p in priced):
            plan = solve_feasible(run, options_out, priced)
        else:
            plan = solve_infeasible(run, priced)
    except QuotaExhausted as e:
        print(f"{run.sid}: QUOTA EXHAUSTED. {str(e)[:400]}")
        sys.exit(3)
    out_dir = pathlib.Path(sys.argv[2]) if len(sys.argv) == 3 else OUTPUTS
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, obj in (("trip_plan", plan), ("trace", run.trace)):
        (out_dir / f"{name}_{run.sid}.json").write_text(
            json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{run.sid}: wrote {plan['status']}")


if __name__ == "__main__":
    main()
