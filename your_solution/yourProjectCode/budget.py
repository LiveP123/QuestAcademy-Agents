"""The budget agent. Pure Python, no model: all sums come from validate.compute."""
import copy, itertools

from common import scenario, validate, world


def unknown_ids(w, plan):
    """An unknown id would silently cost nothing, so it is a violation."""
    unknown = [t.get("transport_id") for t in plan.get("transport", []) if t.get("transport_id") not in w.transport]
    unknown += [h.get("hotel_id") for h in plan.get("lodging", []) if h.get("hotel_id") not in w.hotels]
    unknown += [i.get("activity_id") for d in plan.get("days", []) for i in d.get("items", [])
                if i.get("activity_id") not in w.acts]
    return unknown


def run(payload):
    sid, relax = payload["scenario_id"], payload.get("relax", [])
    scn, w = scenario(sid), world()
    plan = copy.deepcopy(payload["plan"])
    plan["_relax"] = relax
    violations = []
    try:
        violations += [f"מזהה שלא קיים בנתונים: {i}" for i in unknown_ids(w, plan)]
        total, per_person = validate.compute(w, scn, plan, [])
        if total is None:
            raise ValueError("יעד לא מוכר")
    except (KeyError, TypeError, ValueError, AttributeError) as e:
        return {"agent": "budget", "action": "veto", "total": None,
                "violations": violations + [f"אי אפשר לתמחר את התוכנית: {e}"]}
    total = round(total)
    check = "budget" not in relax
    if check and total > scn["group_budget_ils"]:
        violations.append(f"העלות הקבוצתית {total} חורגת מהתקציב {scn['group_budget_ils']}")
    travelers = []
    for t in scn["travelers"]:
        if t["id"] not in per_person:
            continue
        cost, cap = round(per_person[t["id"]]), t["personal_budget_ils"]
        if check and cap is not None and cost > cap:
            violations.append(f"העלות של {t['name']} ({cost}) חורגת מהתקרה האישית ({cap})")
        travelers.append({"traveler_id": t["id"], "cost": cost, "cap": cap,
                          "remaining": None if cap is None else cap - cost})

    requested = payload.get("options", [])
    if requested == "auto":  # one more activity for each traveler who has a cap
        requested = [{"traveler_id": t["id"], "activity_id": a["id"]}
                     for t in scn["travelers"] if t["personal_budget_ils"] is not None and t["id"] in per_person
                     for a in w.acts.values() if a["city"] == plan["destination"]]
    options = []
    for o in requested:
        tid, act = o["traveler_id"], w.acts[o["activity_id"]]
        new_cost = round(per_person[tid]) + act["price_pp"]
        cap = next(t["personal_budget_ils"] for t in scn["travelers"] if t["id"] == tid)
        options.append({"traveler_id": tid, "activity_id": act["id"], "price": act["price_pp"],
                        "traveler_total": new_cost, "group_total": total + act["price_pp"],
                        "fits": (cap is None or new_cost <= cap)
                        and total + act["price_pp"] <= scn["group_budget_ils"]})

    # What each activity costs and how much is over. Which to give up is not the budget agent's call.
    activity_costs = []
    for day in plan.get("days", []):
        for item in day.get("items", []):
            act = w.acts.get(item.get("activity_id"))
            if not act:
                continue
            who = [i for i in item.get("traveler_ids", []) if i in per_person]
            activity_costs.append({"date": day.get("date"), "start": item.get("start"), "activity_id": act["id"],
                                   "price_pp": act["price_pp"], "per_traveler": {i: act["price_pp"] for i in who},
                                   "group_cost": act["price_pp"] * len(who)})
    cut = {"group": 0, "travelers": {}}
    if check:
        cut["group"] = max(0, total - scn["group_budget_ils"])
        cut["travelers"] = {t["traveler_id"]: t["cost"] - t["cap"] for t in travelers
                            if t["cap"] is not None and t["cost"] > t["cap"]}

    return {"agent": "budget", "action": "veto" if violations else "approve",
            "activity_costs": activity_costs, "amount_to_cut": cut,
            "total": total, "group_budget": scn["group_budget_ils"],
            "group_remaining": scn["group_budget_ils"] - total,
            "by_category": plan["_computed"]["by_category"],
            "travelers": travelers, "options": options, "violations": violations}


def _partitions(ids):
    """All ways to split travelers into rooms of one or two."""
    if not ids:
        yield []
        return
    first, rest = ids[0], ids[1:]
    for p in _partitions(rest):
        yield [(first,)] + p
    for i, other in enumerate(rest):
        for p in _partitions(rest[:i] + rest[i + 1:]):
            yield [(first, other)] + p


def cheapest(sid, dest, relax=(), excluded=()):
    """The cheapest legal trip to dest with no activities. Proves whether dest is possible at all."""
    scn, w = scenario(sid), world()
    info = w.rules["destinations"][dest]
    start, end = validate.d_of(scn["trip"]["start_date"]), validate.d_of(scn["trip"]["end_date"])
    nights = (end - start).days
    people = [t for t in scn["travelers"] if t["id"] not in excluded]
    reasons = []

    if scn.get("abroad_only") and not info["abroad"] and "abroad_only" not in relax:
        reasons.append(f"{info['name']}: ההנהלה דורשת יעד בחו\"ל")
    rule = info.get("passport")
    if rule and "passport" not in relax:
        need = end
        if rule["type"] == "schengen":
            need = validate.add_months(end, rule["min_validity_months_after_departure"])
        for t in people:
            if validate.d_of(t["passport_expires"]) < need:
                reasons.append(f"{info['name']}: הדרכון של {t['name']} תקף עד {t['passport_expires']}, "
                               f"ונדרש תוקף עד {need}")

    legs = {}
    for direction, date in (("outbound", start), ("return", end)):
        found = [t for t in w.transport.values() if t["city"] == dest and t["direction"] == direction
                 and validate.dow(date) in t["days"]]
        legs[direction] = min(found, key=lambda t: t["price_pp"]) if found else None
        if not found:
            reasons.append(f"{info['name']}: אין תחבורה בתאריך {date}")

    per_person_fixed = sum(t["price_pp"] for t in legs.values() if t)
    per_person_fixed += sum(w.rules["documents"][d]["fee_pp_ils"] for d in info["documents"])
    per_person_fixed += info["local_transport_pp_per_day"] * (nights + 1)

    best, best_any = None, None  # best respects the personal caps, best_any only the steps
    ids = [t["id"] for t in people]
    tmap = {t["id"]: t for t in people}
    for partition in _partitions(ids):
        choices = []
        for occupants in partition:
            rt = "double" if len(occupants) == 2 else "single"
            rooms = [(h["id"], rt, occupants, h["room_price_per_night"][rt] * nights)
                     for h in w.hotels.values() if h["city"] == dest
                     and all(tmap[i]["max_steps"] is None or h["steps"] <= tmap[i]["max_steps"] for i in occupants)]
            # a lone traveler may also take a double room if it is cheaper
            if len(occupants) == 1:
                rooms += [(h["id"], "double", occupants, h["room_price_per_night"]["double"] * nights)
                          for h in w.hotels.values() if h["city"] == dest
                          and (tmap[occupants[0]]["max_steps"] is None
                               or h["steps"] <= tmap[occupants[0]]["max_steps"])]
            choices.append(rooms)
        for combo in itertools.product(*choices):
            total = per_person_fixed * len(ids) + sum(r[3] for r in combo)
            caps_ok = all(tmap[i]["personal_budget_ils"] is None
                          or per_person_fixed + r[3] / len(r[2]) <= tmap[i]["personal_budget_ils"]
                          for r in combo for i in r[2])
            if best_any is None or total < best_any[0]:
                best_any = (total, combo)
            if caps_ok and (best is None or total < best[0]):
                best = (total, combo)

    if best_any is None:
        reasons.append(f"{info['name']}: אין מלון שמתאים למגבלות המדרגות")
    elif "budget" not in relax:
        if best_any[0] > scn["group_budget_ils"]:
            reasons.append(f"{info['name']}: העלות המינימלית (תחבורה, לינה, מסמכים ותחבורה מקומית, בלי פעילויות) "
                           f"היא {round(best_any[0])} ש\"ח, מעל התקציב {scn['group_budget_ils']}")
        if best is None:
            for t in people:
                cap = t["personal_budget_ils"]
                if cap is not None:
                    reasons.append(f"{info['name']}: אין צירוף לינה שבו {t['name']} נשאר/ת בתקרה של {cap} ש\"ח")
        elif best[0] > scn["group_budget_ils"] >= best_any[0]:
            reasons.append(f"{info['name']}: אי אפשר לעמוד גם בתקרה האישית וגם בתקציב הקבוצתי")

    chosen = best_any if "budget" in relax else best
    result = {"destination": dest, "possible": not reasons, "reasons": reasons,
              "min_total": None if chosen is None else round(chosen[0])}
    if chosen:
        result["cheapest"] = {
            "transport_ids": [t["id"] for t in legs.values() if t],
            "rooms": [{"hotel_id": r[0], "room_type": r[1], "traveler_ids": list(r[2])} for r in chosen[1]]}
    return result


def relaxations(sid):
    """Which single relaxations (or pairs, if fewer than two singles work) make the trip possible."""
    scn = scenario(sid)
    keys = ["budget", "everyone_travels", "abroad_only", "passport"]
    found = []
    for size in (1, 2):
        for relax in itertools.combinations(keys, size):
            drops = [(t["id"],) for t in scn["travelers"]] if "everyone_travels" in relax else [()]
            for dest in scn["destinations_allowed"]:
                options = [(cheapest(sid, dest, relax, d), d) for d in drops]
                options = [(c, d) for c, d in options if c["possible"]]
                if not options:
                    continue
                c, d = min(options, key=lambda x: x[0]["min_total"])
                if size == 2 and any(set(f["relaxes"]) <= set(relax) and f["destination"] == dest for f in found):
                    continue
                found.append({"relaxes": list(relax), "destination": dest, "excluded": list(d),
                              "min_total": c["min_total"], "cheapest": c["cheapest"]})
        # passport means travelling without a valid passport: offer it only if nothing else is left
        legal = [f for f in found if "passport" not in f["relaxes"]]
        if len(legal) >= 2:
            return legal
    return found
