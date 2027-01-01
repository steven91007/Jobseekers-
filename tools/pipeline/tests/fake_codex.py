#!/usr/bin/env python3
"""Stand-in for `codex exec` in tests: checks the flags, logs the call, answers per job from title markers."""
import json, os, re, sys

args = sys.argv[1:]
assert args[0] == "exec", args
assert args[args.index("--sandbox") + 1] == "read-only", args
schema = json.load(open(args[args.index("--output-schema") + 1]))
assert schema["properties"]["jobs"]["items"]["required"]
out = args[args.index("-o") + 1]
prompt = sys.stdin.read()
if "verdict" in schema["properties"]["jobs"]["items"]["properties"]:  # german_gate.py
    if os.environ.get("FAKE_CODEX_FAIL"):
        sys.exit(2)
    gate = []
    for jid, body in re.findall(r"### Job id=(\S+)\n(.*?)(?=\n### Job id=|\Z)", prompt, re.S):
        jd = body.split("JD text:\n", 1)[1]
        forced = os.environ.get("FAKE_GATE_VERDICT")
        need = re.search(r"^.*(?:Fluent in German|Verhandlungssicheres Deutsch).*$", jd, re.M)
        plus = re.search(r"^.*German is a plus.*$", jd, re.M)
        if forced:
            quote = (need or plus).group(0) if (need or plus) else ""
            gate.append({"id": jid, "verdict": forced, "quote": quote, "why": "fake"})
        elif need:
            gate.append({"id": jid, "verdict": "required", "quote": need.group(0), "why": "fake"})
        elif plus:
            gate.append({"id": jid, "verdict": "preferred", "quote": plus.group(0), "why": "fake"})
        else:
            gate.append({"id": jid, "verdict": "none", "quote": "", "why": "fake"})
    json.dump({"jobs": gate}, open(out, "w"), ensure_ascii=False)
    sys.exit(0)
log = os.environ.get("FAKE_CODEX_LOG")
if log:
    with open(log, "a") as f:
        f.write(json.dumps({"n_jobs": prompt.count("### Job id="), "has_profile": "# Candidate profile" in prompt,
                            "has_cards": "DT1" in prompt}) + "\n")
if os.environ.get("FAKE_CODEX_FAIL"):
    sys.exit(2)
jobs = []
for jid, body in re.findall(r"### Job id=(\S+)\n(.*?)(?=\n### Job id=|\Z)", prompt, re.S):
    title = re.search(r"Title: (.*)", body).group(1).strip()
    j = {"id": jid, "company": "Fixture Labs", "title": title or "AI Agent Engineer", "type": "AI agent", "score": 9, "reasons": ["LangGraph agent(DT1)對應", "FastAPI 服務(PS)"],
         "location": {"city": "Berlin", "country": "德國", "mode": "Hybrid"}, "min_years": 4,
         "level_excluded": False}
    if "Staff" in title:
        j.update(level_excluded=True, score=8)
    if "Deutsch" in title:
        j.update(score=7)
    if "Vision" in title:
        j.update(type="ML learning", score=6, location={"city": "", "country": "荷蘭", "mode": "Remote"})
    if "Skip" in title:
        continue
    jobs.append(j)
json.dump({"jobs": jobs}, open(out, "w"), ensure_ascii=False)
