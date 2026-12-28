"""The model agents: what each one receives. Used by run_agent.py (alone) and orchestrate.py (team)."""
from common import call_model, data, hard_checks, scenario, validate


def calendar(sid):
    scn = scenario(sid)
    start, end = validate.d_of(scn["trip"]["start_date"]), validate.d_of(scn["trip"]["end_date"])
    days = data("rules")["days"]
    out = []
    while start <= end:
        out.append({"date": str(start), "day": validate.dow(start), "day_he": days[validate.dow(start)]})
        start += validate.dt.timedelta(days=1)
    return out


def destination_logistics(sid, extra=None, cache=None):
    scn = scenario(sid)
    allowed = scn["destinations_allowed"]
    payload = {"mode": "options", "scenario": scn, "calendar": calendar(sid), "rules": data("rules"),
               "transport": [t for t in data("transport") if t["city"] in allowed],
               "hotels": [h for h in data("hotels") if h["city"] in allowed]}
    payload.update(extra or {})
    return call_model("destination-logistics", payload, cache)


def itinerary(sid, choice, extra=None, cache=None):
    city = choice["destination"]
    transport = [t for t in data("transport") if t["city"] == city]
    tmap = {t["id"]: t for t in transport}
    rules = data("rules")
    info, timing = rules["destinations"][city], rules["timing"]
    used = [tmap[t["transport_id"]] for t in choice.get("transport", []) if t.get("transport_id") in tmap]
    clock = lambda m: f"{m // 60:02d}:{m % 60:02d}"
    windows = {}
    arrivals = [validate.tmin(t["arrive"]) + info["transfer_min"] for t in used if t["direction"] == "outbound"]
    departures = [validate.tmin(t["depart"]) - info["transfer_min"]
                  - timing["flight_checkin_buffer_min" if t["mode"] == "flight" else "bus_buffer_min"]
                  for t in used if t["direction"] == "return"]
    if arrivals:
        windows["first_day_earliest_start"] = clock(max(arrivals))
    if departures:
        windows["last_day_latest_end"] = clock(min(departures))
    payload = {"scenario": scenario(sid), "calendar": calendar(sid), "windows": windows, "rules": rules,
               "choice": choice, "transport": transport,
               "activities": [a for a in data("activities") if a["city"] == city]}
    payload.update(extra or {})
    return call_model("itinerary", payload, cache)


def critic(sid, plan, budget_report, relax=(), extra=None, cache=None):
    tool = hard_checks(sid, plan, relax)
    city = plan["destination"]
    payload = {"scenario": scenario(sid), "calendar": calendar(sid), "plan": plan, "tool_result": tool,
               "budget_report": budget_report, "rules": data("rules"),
               "hotels": [h for h in data("hotels") if h["city"] == city],
               "activities": [a for a in data("activities") if a["city"] == city]}
    payload.update(extra or {})
    out, model = call_model("critic", payload, cache)
    # The veto on tool failures is enforced here, not left to the model.
    issues = [{"source": "tool", "problem": f} for f in tool["failures"]]
    issues += [dict(i, source="model") for i in out.get("issues", [])]
    action = "veto" if issues or out.get("action") == "veto" else "approve"
    return {"agent": "critic", "action": action, "tool_result": tool, "issues": issues,
            "summary": out.get("summary")}, model


def travel_agent(payload, cache=None):
    return call_model("travel-agent", payload, cache)
