"""Shared helpers: data loading, the validator's checks, and the Gemini call with retries."""
import copy, importlib.util, json, os, pathlib, sys, time

sys.dont_write_bytecode = True  # do not leave __pycache__ next to validate.py

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
DATA = ROOT / "instructions_and_data"
AGENTS = ROOT / "your_solution/stage3-agents"
PROMPT_HEADER = "## הוראות לסוכן (הפרומפט)"

_spec = importlib.util.spec_from_file_location("validate", DATA / "selfValidationTool/validate.py")
validate = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(validate)


class QuotaExhausted(Exception):
    pass


def load_json(path):
    return json.loads(pathlib.Path(path).read_text(encoding="utf-8"))


def scenario(sid):
    return load_json(DATA / f"scenarios/{sid}.json")


def data(name):
    return load_json(DATA / f"data/{name}.json")


def world():
    return validate.World(str(DATA / "data"))


def hard_checks(sid, plan):
    """All hard-constraint checks of validate.py, run on a copy of the plan."""
    fails, warns = validate.check_trip_plan(world(), scenario(sid), copy.deepcopy(plan))
    return {"failures": fails, "warnings": warns}


def load_env():
    path = HERE / ".env"
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())


def agent_prompt(agent):
    text = (AGENTS / agent / "agent.md").read_text(encoding="utf-8")
    return text.split(PROMPT_HEADER, 1)[1].strip()


def call_model(agent, payload):
    """Send the agent's prompt plus payload to GEMINI_MODEL and return (json, model name)."""
    from google import genai
    from google.genai import errors

    load_env()
    key, model = os.environ.get("GEMINI_API_KEY"), os.environ.get("GEMINI_MODEL")
    if not key or not model:
        sys.exit("set GEMINI_API_KEY and GEMINI_MODEL in .env first")
    client = genai.Client(api_key=key)
    contents = agent_prompt(agent) + "\n\n## קלט\n" + json.dumps(payload, ensure_ascii=False, indent=1)
    waits = [30, 60, 120, 240]
    for attempt in range(len(waits) + 1):
        try:
            resp = client.models.generate_content(
                model=model, contents=contents,
                config={"response_mime_type": "application/json", "temperature": 0},
            )
            return json.loads(resp.text), model
        except errors.APIError as e:
            daily = e.code == 429 and "perday" in str(e).lower().replace("_", "").replace(" ", "")
            if e.code not in (429, 503):
                raise
            if daily or attempt == len(waits):
                if e.code == 429:
                    raise QuotaExhausted(str(e))
                raise
            print(f"{agent}: error {e.code}, attempt {attempt + 1}/5; retrying in {waits[attempt]}s", flush=True)
            time.sleep(waits[attempt])
