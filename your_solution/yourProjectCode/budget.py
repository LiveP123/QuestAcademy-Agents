"""The budget agent. Pure Python, no model: all sums come from validate.compute."""
import copy

from common import scenario, validate, world


def check_ids(w, plan):
    """An unknown id would silently cost nothing, so refuse it."""
    unknown = [t["transport_id"] for t in plan["transport"] if t["transport_id"] not in w.transport]
    unknown += [h["hotel_id"] for h in plan["lodging"] if h["hotel_id"] not in w.hotels]
    unknown += [i["activity_id"] for d in plan["days"] for i in d["items"] if i["activity_id"] not in w.acts]
    if unknown:
        raise ValueError(f"unknown ids: {unknown}")


def run(payload):
    sid = payload["scenario_id"]
    scn, w = scenario(sid), world()
    plan = copy.deepcopy(payload["plan"])
    check_ids(w, plan)
    total, per_person = validate.compute(w, scn, plan, [])
    total = round(total)

    violations = []
    if total > scn["group_budget_ils"]:
        violations.append(f"העלות הקבוצתית {total} חורגת מהתקציב {scn['group_budget_ils']}")
    travelers = []
    for t in scn["travelers"]:
        if t["id"] not in per_person:
            continue
        cost, cap = round(per_person[t["id"]]), t["personal_budget_ils"]
        if cap is not None and cost > cap:
            violations.append(f"העלות של {t['name']} ({cost}) חורגת מהתקרה האישית ({cap})")
        travelers.append({"traveler_id": t["id"], "cost": cost, "cap": cap,
                          "remaining": None if cap is None else cap - cost})

    options = []
    for o in payload.get("options", []):
        tid, act = o["traveler_id"], w.acts[o["activity_id"]]
        new_cost = round(per_person[tid]) + act["price_pp"]
        cap = next(t["personal_budget_ils"] for t in scn["travelers"] if t["id"] == tid)
        options.append({"traveler_id": tid, "activity_id": act["id"], "price": act["price_pp"],
                        "traveler_total": new_cost, "group_total": total + act["price_pp"],
                        "fits": (cap is None or new_cost <= cap)
                        and total + act["price_pp"] <= scn["group_budget_ils"]})

    return {"agent": "budget", "action": "veto" if violations else "approve",
            "total": total, "group_budget": scn["group_budget_ils"],
            "group_remaining": scn["group_budget_ils"] - total,
            "by_category": plan["_computed"]["by_category"],
            "travelers": travelers, "options": options, "violations": violations}
