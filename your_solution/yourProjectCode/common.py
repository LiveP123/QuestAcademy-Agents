"""Shared helpers: data loading, the validator's checks, and the Gemini call with retries."""
import copy, hashlib, importlib.util, json, os, pathlib, sys, time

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


def hard_checks(sid, plan, relax=()):
    """All hard-constraint checks of validate.py, run on a copy of the plan."""
    scn, w = scenario(sid), world()
    p = copy.deepcopy(plan)
    p["_relax"] = list(relax)
    fails = []
    try:
        validate.compute(w, scn, p, fails)
        warns = validate.soft_checks(w, scn, p)
    except (KeyError, TypeError, ValueError, AttributeError) as e:
        fails.append(f"schema: מבנה התוכנית לא תקין ({type(e).__name__}: {e})")
        warns = []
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


def call_model(agent, payload, cache_dir=None):
    """Send the agent's prompt plus payload to GEMINI_MODEL and return (json, model name).

    With cache_dir, a real answer is saved under a hash of the exact request and reused.
    """
    load_env()
    model = os.environ.get("GEMINI_MODEL")
    contents = agent_prompt(agent) + "\n\n## קלט\n" + json.dumps(payload, ensure_ascii=False, indent=1)
    cache = None
    if cache_dir:
        digest = hashlib.sha256(f"{model}\n{contents}".encode("utf-8")).hexdigest()[:16]
        cache = pathlib.Path(cache_dir) / f"{agent}-{digest}.json"
        if cache.exists():
            saved = load_json(cache)
            return saved["response"], saved["model"]

    import httpx2  # the HTTP library google-genai uses
    from google import genai
    from google.genai import errors

    key = os.environ.get("GEMINI_API_KEY")
    if not key or not model:
        sys.exit("set GEMINI_API_KEY and GEMINI_MODEL in .env first")
    client = genai.Client(api_key=key)
    waits = [30, 60, 120, 240]
    note = ""  # added after an answer that was not valid JSON
    for attempt in range(len(waits) + 1):
        try:
            resp = client.models.generate_content(
                model=model, contents=contents + note,
                config={"response_mime_type": "application/json", "temperature": 0},
            )
            out = json.loads(resp.text)
            break
        except errors.APIError as e:
            daily = e.code == 429 and "perday" in str(e).lower().replace("_", "").replace(" ", "")
            if e.code not in (429, 500, 503, 504):
                raise
            if daily or attempt == len(waits):
                if e.code == 429:
                    raise QuotaExhausted(str(e))
                raise
            print(f"{agent}: error {e.code}, attempt {attempt + 1}/5; retrying in {waits[attempt]}s", flush=True)
            time.sleep(waits[attempt])
        except httpx2.TransportError as e:  # dropped connection or timeout
            if attempt == len(waits):
                raise
            print(f"{agent}: network error ({type(e).__name__}), attempt {attempt + 1}/5; "
                  f"retrying in {waits[attempt]}s", flush=True)
            time.sleep(waits[attempt])
        except json.JSONDecodeError as e:
            # temperature is 0, so the same request would return the same broken answer
            note = (f"\n\nYour previous answer was not valid JSON ({e}). Return valid JSON only. "
                    "Inside strings write ש״ח (not with a double quote) and escape every other double quote.")
            if attempt == len(waits):
                raise
            print(f"{agent}: answer is not valid JSON, attempt {attempt + 1}/5", flush=True)
    if cache:
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps({"agent": agent, "model": model, "payload": payload, "response": out},
                                    ensure_ascii=False, indent=1), encoding="utf-8")
    return out, model
