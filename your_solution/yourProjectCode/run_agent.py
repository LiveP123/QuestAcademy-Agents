"""
Run one agent alone on its test_input.json and write test_output.json.
Usage (from repo root):  py your_solution/yourProjectCode/run_agent.py <agent-folder-name>
Exit code 3 means the Gemini quota is exhausted.
"""
import datetime as dt, json, sys

import agents, budget
from common import AGENTS, QuotaExhausted, load_json

RUNNERS = {
    "budget": lambda p: (budget.run(p), None),
    "destination-logistics": lambda p: agents.destination_logistics(p["scenario_id"]),
    "itinerary": lambda p: agents.itinerary(p["scenario_id"], p["choice"]),
    "critic": lambda p: agents.critic(p["scenario_id"], p["plan"], p.get("budget_report")),
    "travel-agent": agents.travel_agent,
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
