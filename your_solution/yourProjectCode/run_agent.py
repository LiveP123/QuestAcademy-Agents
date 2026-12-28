"""
Run one agent alone on its test_input.json and write test_output.json.
Usage (from repo root):  py your_solution/yourProjectCode/run_agent.py <agent-folder-name>
Exit code 3 means the Gemini quota is exhausted.
"""
import datetime as dt, json, sys

import budget
from common import AGENTS, QuotaExhausted, call_model, data, hard_checks, load_json, scenario


def destination_logistics(p):
    scn = scenario(p["scenario_id"])
    rules = data("rules")
    allowed = scn["destinations_allowed"]
    return call_model("destination-logistics", {
        "scenario": scn, "rules": rules,
        "transport": [t for t in data("transport") if t["city"] in allowed],
        "hotels": [h for h in data("hotels") if h["city"] in allowed],
    })


def itinerary(p):
    return call_model("itinerary", {
        "scenario": scenario(p["scenario_id"]), "rules": data("rules"), "choice": p["choice"],
        "transport": [t for t in data("transport") if t["city"] == p["choice"]["destination"]],
        "activities": [a for a in data("activities") if a["city"] == p["choice"]["destination"]],
    })


def critic(p):
    sid, plan = p["scenario_id"], p["plan"]
    tool = hard_checks(sid, plan)
    city = plan["destination"]
    out, model = call_model("critic", {
        "scenario": scenario(sid), "plan": plan, "tool_result": tool,
        "budget_report": p.get("budget_report"), "rules": data("rules"),
        "hotels": [h for h in data("hotels") if h["city"] == city],
        "activities": [a for a in data("activities") if a["city"] == city],
    })
    # The veto on tool failures is enforced here, not left to the model.
    issues = [{"source": "tool", "problem": f} for f in tool["failures"]]
    issues += [dict(i, source="model") for i in out.get("issues", [])]
    action = "veto" if issues or out.get("action") == "veto" else "approve"
    return {"agent": "critic", "action": action, "tool_result": tool, "issues": issues,
            "summary": out.get("summary")}, model


def travel_agent(p):
    return call_model("travel-agent", p)


RUNNERS = {
    "budget": lambda p: (budget.run(p), None),
    "destination-logistics": destination_logistics,
    "itinerary": itinerary,
    "critic": critic,
    "travel-agent": travel_agent,
}


def main():
    if len(sys.argv) != 2 or sys.argv[1] not in RUNNERS:
        sys.exit("usage: run_agent.py " + "|".join(RUNNERS))
    name = sys.argv[1]
    try:
        out, model = RUNNERS[name](load_json(AGENTS / name / "test_input.json"))
    except QuotaExhausted as e:
        print(f"{name}: QUOTA EXHAUSTED. {str(e)[:400]}")
        sys.exit(3)
    out["_run"] = {"model": model or "python (no model)",
                   "at": dt.datetime.now().astimezone().isoformat(timespec="seconds")}
    (AGENTS / name / "test_output.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{name}: ok")


if __name__ == "__main__":
    main()
