"""
Stage 1 runner: one agent (Gemini), one prompt, one scenario at a time.
Reads GEMINI_API_KEY and GEMINI_MODEL from .env (never hard-coded).
Usage (from repo root):  python3 your_solution/yourProjectCode/run_stage1.py s2
Output goes to your_solution/stage1-single-agent/runs/ (NOT to outputs/).
"""
import json, os, sys, time, pathlib

from google import genai
from google.genai import errors

ROOT = pathlib.Path(__file__).resolve().parents[2]
DATA = ROOT / "instructions_and_data"


def load_env(path):
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())


def generate_with_retry(client, **kwargs):
    """Up to 5 attempts on 503 / 429, with growing waits between them."""
    waits = [30, 60, 120, 240]
    for attempt in range(len(waits) + 1):
        try:
            return client.models.generate_content(**kwargs)
        except errors.APIError as e:
            if e.code not in (429, 503) or attempt == len(waits):
                raise
            print(f"error {e.code}, attempt {attempt + 1}/5 failed; retrying in {waits[attempt]}s", flush=True)
            time.sleep(waits[attempt])


def main():
    if len(sys.argv) != 2:
        sys.exit("usage: run_stage1.py s1|s2|s3|s4")
    sid = sys.argv[1]
    load_env(pathlib.Path(__file__).resolve().parent / ".env")
    key = os.environ.get("GEMINI_API_KEY")
    model = os.environ.get("GEMINI_MODEL")
    if not key or not model:
        sys.exit("set GEMINI_API_KEY and GEMINI_MODEL in .env first")

    prompt = (ROOT / "your_solution/stage1-single-agent/prompt.md").read_text(encoding="utf-8")
    agent_prompt = prompt.split("## הפרומפט המלא של הסוכן", 1)[1].split("## על אילו תרחישים", 1)[0].strip()

    def read(p):
        return (DATA / p).read_text(encoding="utf-8")

    context = "\n\n".join([
        "## scenario\n" + read(f"scenarios/{sid}.json"),
        "## transport.json\n" + read("data/transport.json"),
        "## hotels.json\n" + read("data/hotels.json"),
        "## activities.json\n" + read("data/activities.json"),
        "## rules.json\n" + read("data/rules.json"),
        "## trip_plan schema\n" + read("output-format/trip_plan.schema.json"),
        "## example output (different scenario, format only)\n" + read("output-format/example_trip_plan.json"),
    ])

    client = genai.Client(api_key=key)
    resp = generate_with_retry(
        client,
        model=model,
        contents=agent_prompt + "\n\n" + context,
        config={"response_mime_type": "application/json", "temperature": 0},
    )
    text = resp.text

    out_dir = ROOT / "your_solution/stage1-single-agent/runs"
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"raw_{sid}.json"
    out.write_text(text, encoding="utf-8")
    try:
        json.loads(text)
        print(f"ok: {out.relative_to(ROOT)} (valid JSON)")
    except json.JSONDecodeError as e:
        print(f"saved {out.relative_to(ROOT)} but it is NOT valid JSON: {e}")


if __name__ == "__main__":
    main()
