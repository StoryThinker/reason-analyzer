"""Outline, orphan recheck, About-box wording, contents links, and orphan intros. No network.

    python3 tests/test_map_recheck_links.py
"""
import base64, json, os, re, shutil, subprocess, sys, tempfile, zlib
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import ai_judge as AJ
import pipeline as PL
import reason_analyzer as RA
import report_pdf as RP
import app as APP


OUTLINE = "Main claims and where later evidence sits. Token EVIDENCE-LOC."


def orphan_section_is_linked(path):
    """The contents row for Orphaned assertions has an internal link to that section's page."""
    raw = open(path, "rb").read()
    contents_obj = None
    for m in re.finditer(rb"(\d+) 0 obj\n<<\n/Filter \[ /ASCII85Decode /FlateDecode \] /Length (\d+)\n>>\nstream\n", raw):
        data = raw[m.end():m.end() + int(m.group(2))]
        try:
            text = zlib.decompress(base64.a85decode(data, adobe=True))
        except Exception:
            continue
        if b"(Orphaned assertions)" in text and b"(SECTION" in text:
            contents_obj = int(m.group(1))
            break
    assert contents_obj, "orphan section was not drawn"
    at = raw.find(f"/Contents {contents_obj} 0 R".encode())
    assert at > 0
    nums = re.findall(rb"(\d+) 0 obj", raw[max(0, at - 400):at])
    page = int(nums[-1])
    assert re.search(rb"/Dest \[ %d 0 R" % page, raw), page
    assert len(re.findall(rb"/Dest \[ \d+ 0 R", raw)) >= 8


def header_links_to_first_page(path):
    """Every page after page 1 has an internal link on the header that jumps back to page 1."""
    raw = open(path, "rb").read()
    cover_contents = None
    for m in re.finditer(rb"(\d+) 0 obj\n<<\n/Filter \[ /ASCII85Decode /FlateDecode \] /Length (\d+)\n>>\nstream\n", raw):
        data = raw[m.end():m.end() + int(m.group(2))]
        try:
            text = zlib.decompress(base64.a85decode(data, adobe=True))
        except Exception:
            continue
        if b"(Critical Thinking Report)" in text and b"(CONTENTS)" in text:
            cover_contents = int(m.group(1))
            break
    assert cover_contents, "page 1 was not drawn"
    at = raw.find(f"/Contents {cover_contents} 0 R".encode())
    assert at > 0
    page = int(re.findall(rb"(\d+) 0 obj", raw[max(0, at - 400):at])[-1])
    hits = len(re.findall(rb"/Dest \[ %d 0 R" % page, raw))
    n_pages = len(re.findall(rb"/Type /Page\b", raw))
    assert n_pages >= 2, n_pages
    assert hits >= n_pages - 1, (hits, n_pages, page)


def _msg(payload):
    return payload["messages"][-1]["content"]


def check_rules_and_wording():
    os.environ.pop("XAI_RECHECK_MODEL", None)
    prompt = AJ.system_prompt()
    for phrase in ("Document outline", "Theorize", "Recognize (off by default)", "p. N"):
        assert phrase in prompt, phrase
    assert AJ.choose_recheck_model("grok-4.3") == "grok-4.7"
    assert AJ.choose_recheck_model("grok-4.7") == "grok-4.7"
    assert AJ.choose_recheck_model("grok-4.3", "grok-4") == "grok-4"
    sm = {"assertions": 100, "supported": 91, "orphaned": 9}
    filled = RP.fill_counts("({supportedPct}) supported and ({orphanedPct}) orphaned, plus (91) and (9).", sm)
    assert "(91%)" in filled and "(9%)" in filled, filled
    assert "(91)" not in filled.replace("(91%)", "")
    assert "sid" not in RP.reader_text("See the sids and sid 4.").lower()
    assert "argument map" in RP.reader_text("See the sids.").lower()
    doc = RP.orphan_intro(False, "document", 2, 8)
    talk = RP.orphan_intro(True, "transcript", 4, 15)
    assert "specialists" in doc and "depends on the audience" in doc
    assert "same field" in talk and "listeners" in talk
    low = RP.orphan_share_note(2, 8, False)
    mid = RP.orphan_share_note(4, 15, False)
    high = RP.orphan_share_note(6, 25, False)
    talk_low = RP.orphan_share_note(1, 5, True)
    talk_mid = RP.orphan_share_note(3, 12, True)
    talk_high = RP.orphan_share_note(6, 25, True)
    assert low == ("This text has 2 orphans (8% of its assertions). For readers who already know the field, "
                   "that is usually fine; for newer readers, the claims below are the ones most worth supporting.")
    assert "4 orphans (15% of its assertions)" in mid and "new or disputed" in mid
    assert "6 orphans (25% of its assertions)" in high and "most important claims below" in high
    assert talk_low.startswith("This conversation has 1 orphan (5% of its assertions).")
    assert "listeners" in talk_low and "readers" not in talk_low
    assert "Listeners who share the background" in talk_mid and "readers" not in talk_mid.lower()
    assert "unless listeners already share the background" in talk_high
    for note in (low, mid, high, talk_low, talk_mid, talk_high):
        assert "At this share" not in note
    assert "At this share" not in RP.orphan_intro(False, "document", 2, 8)
    assert "At this share" not in RP.orphan_intro(True, "transcript", 4, 15)
    assert "8% of its assertions" in RP.orphan_intro(False, "document", 2, 8)
    assert RP.page1_orphan_line(False).startswith("Orphaned assertions were stated")
    assert "same field" in RP.page1_orphan_line(True)
    kept = AJ.accept_recheck({"s": "S", "sid": 1}, {"sid": 1, "s": "O"})
    assert kept is None
    turned = AJ.accept_recheck({"s": "O", "sid": 2}, {"sid": 2, "s": "S", "t": "Definition", "r": "later evidence", "w": "p. 4 ¶ 2"})
    assert turned and turned["s"] == "S" and "p. 4" in turned["w"]
    assert AJ.accept_recheck({"s": "O", "sid": 3}, {"sid": 3, "s": "S"}) is None
    assert AJ.accept_recheck({"s": "O", "sid": 4}, {"sid": 4, "s": "X"})["s"] == "X"
    assert RP.SHOW_TIE_BREAK is False and RP.SHOW_THINKING_SITS is False and APP.SHOW_CSV_DOWNLOAD is False


def _first_pass(user, analysis_path):
    m = re.search(r"these sentence ids: ([\d, ]+)\.", user)
    sids = [int(x) for x in m.group(1).split(",") if x.strip()] if m else []
    with open(analysis_path, encoding="utf-8") as f:
        by = {r["sid"]: r for r in json.load(f)["records"]}
    out = []
    for s in sids:
        r = by[s]
        if r["status"] == "argument":
            out.append({"sid": s, "s": "S", "t": "Definition", "k": "", "w": "Test.", "a": r.get("assertion") or r["text"], "r": r.get("reason") or "a stated reason"})
        elif r["status"] == "reason":
            out.append({"sid": s, "s": "R", "of": r.get("reasonOf") or sids[0]})
        else:
            out.append({"sid": s, "s": "O", "n": "No reason is attached."})
    return out


def check_judged_flow():
    tmp = tempfile.mkdtemp(prefix="ra_map_")
    src = os.path.join(tmp, "sample_meeting.txt")
    shutil.copy(os.path.join(HERE, "sample_meeting.txt"), src)
    analysis = os.path.join(tmp, "out", "sample_meeting_analysis.json")
    seen = {"outline": 0, "batches": [], "recheck": []}

    def send(payload):
        user = _msg(payload)
        if "Write a short document outline." in user:
            seen["outline"] += 1
            return {"choices": [{"message": {"content": json.dumps({"outline": OUTLINE})}}]}
        if "Recheck these orphaned assertions." in user:
            seen["recheck"].append(user)
            sids = [int(s) for s in re.findall(r"^\[(\d+)\] ", user, re.M)]
            dec = []
            for i, s in enumerate(sids):
                if i == 0:
                    dec.append({"sid": s, "s": "S", "t": "Motivation", "r": "a goal stated later in the document",
                                "w": "Supported at p. 1 ¶ 1", "a": "The claim"})
                else:
                    dec.append({"sid": s, "s": "O", "n": "No reason is attached."})
            return {"choices": [{"message": {"content": json.dumps({"decisions": dec})}}]}
        if "Assertions in order" in user:
            ans = {"overall": {"signals": {k: {"v": "partly", "ex": "shown in the text"} for k in ("1", "2", "3R", "4R", "5", "6")},
                               "assessment": "OVERALLPCT ({supportedPct}) and ({orphanedPct}). See the sids.",
                               "strength": "Clear claims.", "suggestions": ["Add a reason where one is missing."],
                               "questions": ["What would change this?"]}}
            return {"choices": [{"message": {"content": json.dumps(ans)}}]}
        seen["batches"].append(user)
        return {"choices": [{"message": {"content": json.dumps({"decisions": _first_pass(user, analysis)})}}]}

    res = PL.run(src, outdir=os.path.join(tmp, "out"), api_key="xai-test", model="grok-4.3",
                 progress=lambda m: None, transport=send)
    assert res["judged"] is True, res
    assert seen["outline"] == 1
    assert seen["batches"], "no judging batches"
    assert all("EVIDENCE-LOC" in u for u in seen["batches"]), "outline was not passed to a batch"
    with open(analysis, encoding="utf-8") as f:
        recs = json.load(f)["records"]
    explicit = [r["sid"] for r in recs if r.get("status") == "argument" and r.get("explicit")]
    id_lines = [ln for u in seen["batches"] for ln in u.splitlines() if "these sentence ids:" in ln]
    assert explicit and id_lines
    assert any(re.search(rf"\b{sid}\b", ln) for sid in explicit for ln in id_lines), (explicit, id_lines)
    assert seen["recheck"], "orphans were not rechecked"
    re_sids = [int(s) for u in seen["recheck"] for s in re.findall(r"^\[(\d+)\] ", u, re.M)]
    orphan_ids = {r["sid"] for r in recs if r["status"] == "orphan"}
    supported_ids = {r["sid"] for r in recs if r["status"] == "argument"}
    assert re_sids and set(re_sids) <= orphan_ids, (re_sids, orphan_ids)
    assert not (set(re_sids) & supported_ids)
    assert (json.load(open(analysis, encoding="utf-8"))["meta"].get("paperMap") or {}).get("text", "").find("EVIDENCE-LOC") >= 0
    text = subprocess.check_output(["pdftotext", "-layout", res["pdf"], "-"], text=True)
    flat = re.sub(r"\s+", " ", text)
    assert "using Grok (grok-4.3)" in flat
    assert "rechecked by Grok (grok-4.7)" in flat
    assert "now have a reason" in flat
    assert "The report shows" in flat
    assert "short outline of the document was made first" in flat
    assert "same field" in flat
    assert re.search(r"\bsids?\b", flat, re.I) is None, "internal id leaked into the report"
    assert "At this share" not in flat
    assert "of its assertions" in flat
    header_links_to_first_page(res["pdf"])
    assert re.search(r"OVERALLPCT \(\d+%\)", flat), flat[flat.find("OVERALLPCT"):flat.find("OVERALLPCT") + 80]
    orphan_section_is_linked(res["pdf"])
    # a second judging reuses the saved outline
    PL.judge_existing(analysis, api_key="xai-test", model="grok-4.3", progress=lambda m: None, transport=send)
    assert seen["outline"] == 1, seen["outline"]

    def fail_recheck(payload):
        user = _msg(payload)
        if "Recheck these orphaned assertions." in user:
            raise AJ.JudgeError("Your xAI account is out of credit. Add credit at console.x.ai and try again.", code=402)
        return send(payload)

    res2 = PL.run(src, outdir=os.path.join(tmp, "fallback"), api_key="xai-test", model="grok-4.3",
                  progress=lambda m: None, transport=fail_recheck)
    assert res2["judged"] is True
    text2 = re.sub(r"\s+", " ", subprocess.check_output(["pdftotext", "-layout", res2["pdf"], "-"], text=True))
    assert "did not finish" in text2
    assert "first-pass orphans were kept" in text2


def check_document_links():
    tmp = tempfile.mkdtemp(prefix="ra_doc_")
    src = os.path.join(tmp, "note.txt")
    with open(src, "w", encoding="utf-8") as f:
        f.write("The reading room should stay open on Sundays because neighbors asked for a quiet place.\n\n"
                "Rain is common in April.\n\n"
                "This plan is worth trying.\n")
    _result, out = RA.analyze(src, os.path.join(tmp, "out"), review=False, write_pdf=True, quiet=True)
    text = re.sub(r"\s+", " ", subprocess.check_output(["pdftotext", "-layout", out["pdf"], "-"], text=True))
    assert "writing for specialists" in text
    assert "depends on the audience" in text
    assert "At this share" not in text
    assert "of its assertions" in text
    header_links_to_first_page(out["pdf"])
    orphan_section_is_linked(out["pdf"])


def main():
    check_rules_and_wording()
    check_document_links()
    check_judged_flow()
    print("OK: outline reaches each batch, only orphans are rechecked, the report names both models, and contents links exist.")


if __name__ == "__main__":
    main()
