"""Shared helpers: data loading, the validator's checks, and the Gemini call with retries."""
import copy, hashlib, importlib.util, json, os, pathlib, re, sys, time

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


UNMET = r"לא (נענה|נענתה|סופק|סופקה)"
MET = r"(?<!לא )(סופק|סופקה|נענה|נענתה)"


def wish_checks(sid, plan, relax=()):
    """Wishes checked in code. They are not hard constraints and never make a trip infeasible."""
    scn, w, out = scenario(sid), world(), []
    stays = plan.get("lodging") or []
    items = [i for d in plan.get("days") or [] for i in d.get("items") or []
             if isinstance(i, dict) and i.get("activity_id") in w.acts]

    def notes_of(tid):
        return [" ".join(str(x.get(k, "")) for k in ("issue", "decision", "reason"))
                for x in plan.get("tradeoffs") or [] if isinstance(x, dict) and x.get("traveler_id") == tid]

    def priced(candidate):
        p, fails = copy.deepcopy(candidate), []
        p["_relax"] = list(relax)
        try:
            total, per_person = validate.compute(w, scn, p, fails)
        except (KeyError, TypeError, ValueError, AttributeError):
            return None, {}, ["schema"]
        return total, per_person, [f for f in fails if "budget.total" not in f]

    total, per_person, fails_now = priced(plan)
    for t in scn["travelers"]:
        tid, name = t["id"], t["name"]
        mine = [w.acts[i["activity_id"]] for i in items if tid in i.get("traveler_ids", [])]
        notes = notes_of(tid)

        if "שקט" in t["wishes"]:
            loud = {a["id"]: a["category"] != "food" for a in mine if not a["quiet"]}
            for n, stay in enumerate(stays):
                h = w.hotels.get(stay.get("hotel_id"))
                for k, room in enumerate(stay.get("rooms", [])):
                    if not h or h["quiet"] or tid not in room.get("traveler_ids", []):
                        continue
                    loud[h["id"]] = False
                    if not any(q["city"] == h["city"] and q["quiet"] for q in w.hotels.values()):
                        if not any(h["id"] in n and re.search(UNMET, n) for n in notes):
                            out.append(f"wish: אין ביעד {h['city']} אף מלון שקט. לרשום ב-tradeoffs של {tid} "
                                       f"שהשקט לא נענה ב-{h['id']} כי אין מלון שקט")
                        continue
                    for quiet in (q for q in w.hotels.values() if q["city"] == h["city"] and q["quiet"]):
                        moved = copy.deepcopy(plan)
                        moved["lodging"][n]["rooms"].pop(k)
                        moved["lodging"].append(dict(moved["lodging"][n], hotel_id=quiet["id"], rooms=[room]))
                        if not set(priced(moved)[2]) - set(fails_now):
                            out.append(f"wish: {name} ביקשה/ביקש שקט ושוהה ב-{h['id']} שאינו שקט. אפשר להעביר את "
                                       f"החדר שלה/ו ל-{quiet['id']} בלי לשבור אילוץ (תיקון לינה)")
                            break
            for item_id, avoidable in sorted(loud.items()):
                if avoidable:
                    out.append(f"wish: {name} ביקשה/ביקש שקט ומשובצת/משובץ ל-{item_id} (quiet: false). "
                               f"להוציא את {tid} מהפעילות (זמן חופשי או פעילות שקטה אינם שוברים אילוץ)")
                elif item_id not in w.hotels or any(q["city"] == w.hotels[item_id]["city"] and q["quiet"]
                                                    for q in w.hotels.values()):
                    if any(item_id in n and re.search(UNMET, n) for n in notes):
                        continue
                    out.append(f"wish: חסר ב-tradeoffs של {tid} רישום ש{item_id} אינו שקט, "
                               f"עם המילים \"לא נענה\", המזהה והסיבה")
            for n in notes:
                if "שקט" not in n:
                    continue
                if loud and re.search(MET, n):
                    out.append(f"wish: tradeoff של {tid} טוען שרצון השקט סופק, אבל {', '.join(sorted(loud))} אינם שקטים")
                absent = [i for i, a in w.acts.items() if i in n and not a["quiet"] and i not in loud]
                # only when the note rests on nothing the traveler actually has
                if absent and not any(i in n for i in loud) and re.search(UNMET, n):
                    out.append(f"wish: tradeoff של {tid} טוען שהשקט לא נענה בגלל {', '.join(absent)}, "
                               f"אבל {tid} לא משתתף/ת שם. למחוק או לתקן")

        if "חיי לילה" in t["wishes"] and total is not None and tid in per_person:
            if not any(a["category"] == "nightlife" for a in mine):
                cap = t["personal_budget_ils"]
                fits = [a["id"] for a in w.acts.values()
                        if a["city"] == plan.get("destination") and a["category"] == "nightlife"
                        and (t["max_steps"] is None or a["steps"] <= t["max_steps"])
                        and ("budget" in relax or (total + a["price_pp"] <= scn["group_budget_ils"]
                             and (cap is None or per_person[tid] + a["price_pp"] <= cap)))]
                if fits:
                    out.append(f"wish: {name} ביקש/ה חיי לילה ואין לו/ה אף פעילות כזו, אף ש-{', '.join(fits)} "
                               f"נכנסות בתקציב. להוסיף את {tid} לפחות לערב אחד")
    return out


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
