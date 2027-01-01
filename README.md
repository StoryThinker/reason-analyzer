# Reason Analyzer

**From the Center for Story Thinking · [storythinking.org](https://storythinking.org)**

The Reason Analyzer reads a document, a web page, or a meeting transcript and shows you **which claims come with a
reason, which ones don't, and what kind of reason each one uses.** It gives you a clear PDF report.

It does not decide who is right. It never judges whether a claim is true. It only looks at *how* each claim is
supported, so it works the same way on any topic and any point of view.

The Reason Analyzer is part of **Story Thinking**, a model of how people and organizations think through change,
originated by John Lewis, Ed.D. You can read more at [storythinking.org](https://storythinking.org), 
[explanationage.com/story-thinking](https://explanationage.com/story-thinking) and in the book
[*Story Thinking* (2019)](https://www.amazon.com/dp/1088545858/).

---

## Try it in a Codespace

You can try the page in a GitHub Codespace. Nothing to install on your own computer.

1. On this repository's page on GitHub, click the green **Code** button.
2. Choose **Codespaces**, then **Create codespace on main**.
3. Wait about a minute. The page opens on its own.

A codespace shuts off on its own when you leave it idle. Open it again and the page starts again.

If the page doesn't open by itself, click the Ports tab at the bottom, then the globe icon next to port 8765.

To start the page again, open the **Terminal** menu, choose **Run Task**, then **Restart Reason Analyzer**.

## Run it on your own computer

You need **Python 3.10 or newer**.

1. Install poppler so the analyzer can read PDFs.
   - macOS: `brew install poppler`
   - Ubuntu or Debian: `sudo apt install poppler-utils`
   - Windows: install poppler and add its "bin" folder to your PATH
2. Install the program: `python3 -m pip install -r requirements.txt`
3. Start it: `python3 app.py`

Your browser opens a page at `http://127.0.0.1:8765`. On that page:

1. **Choose a file** (.pdf, .docx, .txt, .md, .vtt or .srt), **paste a web page or YouTube address**, or **paste text or a transcript**. A Clear button empties the paste box.
2. A **Grok API key** is optional. Leave it blank for the free explicit-reason report.
3. Click **Analyze**. The page shows each step while it works, then lets you view the PDF report and download it.

If poppler is missing, the page says so in plain language and shows how to install it. A web address, a Word file (.docx), or a text file (.txt) works without poppler.

Reports are saved in the `outputs/` folder. To use another port: `python3 app.py --port 9000`.

## What's a key? How do I get one?

A Grok key is like a password that lets the program use Grok. Charges go to whoever owns the key. A short article usually costs well under a dollar.

Keep the key private. Never share it, and never put it in a file you upload. The page uses it only for this run and does not save it.

1. Go to [console.x.ai](https://console.x.ai) and sign in.
2. Add a small amount of credit.
3. Open the API Keys page and create a key.
4. Copy the key and paste it into the box on the page.

Without a key, the analyzer still works. You get a free quick look.

---

## What you get

- **Supported vs. orphaned.** A *supported* assertion has a reason connected to it, with a bridge word such as
  "because" or "so that", or a nearby sentence that gives the reason. An *orphaned* assertion is stated with no reason.
- **The type of each reason**, from the 11 types below.
- **An argument map**: each claim, its bridge word, its reason, and a short note on why that type was chosen.
- **A report summary** with key insights and a few questions that invite deeper thinking.
- Every count comes from one list of sentences, so the totals always add up, and the report checks that they do.

Example: AI-judged report of President Kennedy's 1962 Rice University "We choose to go to the Moon" speech (public domain). The report is [`examples/jfk_rice_moon_speech_judged_reason_report.pdf`](examples/jfk_rice_moon_speech_judged_reason_report.pdf).

## The 11 types of reason

| # | Type | What the reason is doing |
|---|---|---|
| 1 | Reaction | Instinctive, habitual, or emotional responses |
| 2 | Citation | The claim rests on a source's authority or findings, and no other reason is stated |
| 3 | Association | A link or analogy, including inspired by, modeled on, or like another design |
| 4 | Definition | A built-in property, capability, or purpose that the claim follows from |
| 5 | Deduction | Drawing specific conclusions from premises |
| 6 | Abduction | Working backward from a belief to find supporting evidence |
| 7 | Succession | Progression of stages in sequence, process, or cycle |
| 8 | Inspection | Analysis through direct observation, factors, and benchmarks against what is actually happening |
| 9 | Induction | Patterns from several instances or data to form hypotheses, tests, and generalizations |
| 10 | Motivation | Goals, desires, and obligations of a person or an AI acting as an agent |
| 11 | Narration | Story-driven, transformational, project-based thinking |

The descriptions are the logic. The keywords in [`reason_types.py`](reason_types.py) are only examples.

## Two kinds of report

1. **Explicit-reason report (free, not sent to AI).** A fast look at the explicit reasons: the ones
   signaled by clear bridge words and reason words that readers can readily spot. The analyzer uses word rules only
   (bridge words and keyword hints), so its accuracy and quality are much lower than an AI-judged report, with a higher
   rate of orphans (assertions where no explicit reason was found, making them appear unsupported). It does not find
   implied reasons. When a reason is found but no type's words are in it, the type is shown as **Undetermined**.
   The report cover says **EXPLICIT-REASON REPORT**.
2. **Judged report (uses your Grok API key).** Every sentence is read in context, along with the judging rules in
   [`REVIEW_GUIDE.md`](REVIEW_GUIDE.md), and sent to Grok to decide whether it is an assertion, whether it is
   supported, and which type its reason is. The analyzer then checks each answer, recounts everything, and builds the
   report. The report cover says **AI-JUDGED REPORT**.

## Choosing a model

The page starts on **grok-4.3** with thinking effort **low**. That is the fast setting: one model, no second look, and a shorter wait.

**grok-4.7** gives the best quality. A full paper on grok-4.7 takes about 6 minutes or more. To use it, open Model on the page and type `grok-4.7`, or change the one line `PAGE_DEFAULT_MODEL = "grok-4.3"` in `app.py` to `"grok-4.7"`.

Thinking effort stays on low unless you choose medium or high. The second look at orphans stays off unless you check it, and that second look always uses grok-4.7.

A YouTube link can be pasted in the address box. The analyzer reads the English captions. If YouTube will not share them, click Show transcript on the video, copy the text, and paste it into the paste box. You can leave the YouTube address in place when you paste, so the report can show the video title and the source link. Copied transcript lines are cleaned before they are read. Regular documents still show page and paragraph as p. N ¶ N. A video or pasted transcript shows the time, such as 01:24.

## Using a Grok API key

- Get a key from xAI at [console.x.ai](https://console.x.ai).
- **Each person pays for their own use.** The cost goes to your own xAI account. Nobody else is billed, including the
  Center for Story Thinking. A short article usually costs well under a dollar; check your usage at [console.x.ai](https://console.x.ai). A long paper costs more, because the
  judging rules are sent along with each batch of about 18 sentences. Several batches run at once.
- The page defaults to `grok-4.3`. You can type another name under Model, pass `--model`, or set `XAI_MODEL`. See Choosing a model above.
- On the page, next to Model, Thinking effort starts at low. Choose medium or high before Analyze if you want the model to think longer. If that model refuses the higher setting, the run uses low, and the report says which effort was used.
- "Second look at orphans" starts unchecked. Leave it unchecked to judge with only the model you named. Check it for a second look with grok-4.7. The first pass runs several batches at once, and the second look uses its own slots so it does not hold up the first pass.
- Your key is used only for that run. It is never saved to a file and never written to a log.

## Privacy

- **Without a key**, nothing is sent to AI. The uploaded file is read so the report can be made. (When you paste a web
  address, the analyzer downloads that page.)
- **With a key**, the sentences of your document, together with the judging rules, are sent to xAI's Grok API to be
  judged. xAI's own terms and privacy policy apply to that data. Please don't send documents you aren't allowed to share.
- Your files and reports stay in the `uploads/`, `outputs/` and `reports/` folders until you delete them.

## Limits

- **AI judging can make mistakes.** It follows the rules in [`REVIEW_GUIDE.md`](REVIEW_GUIDE.md), but two runs on the
  same text can differ a little, and close calls between types are a matter of judgment. Treat the report as a careful
  second opinion, not a final verdict. The PDF report shows every claim with its reason and the note on why it was
  judged that way, so you can check each decision.
- When a Grok answer is incomplete or not in the right format, the batch is asked once more. Any sentence still without
  a valid decision keeps its first guess, and the report says how many.
- Pages built mostly with scripts or images may give little readable text. If that happens, save the page as a PDF and
  analyze the PDF.
- Scanned PDFs without a text layer can't be read.

## Run it from the command line

```bash
# Explicit-reason report (no key needed)
python3 reason_analyzer.py my_document.pdf
python3 reason_analyzer.py https://example.com/article

# Judged report (needs a Grok API key)
export XAI_API_KEY=your-key            # Windows PowerShell:  $env:XAI_API_KEY="your-key"
python3 reason_analyzer.py my_document.pdf --judge

# Judge an earlier first-guess run
python3 reason_analyzer.py judge reports/my_document/my_document_analysis.json

# Judge by hand instead: write decision files as REVIEW_GUIDE.md explains, then
python3 reason_analyzer.py merge reports/my_document/my_document_analysis.json reports/my_document/review/decisions
```

Results go to `reports/<name>/`. Use `-o FOLDER` to choose another folder. `python3 reason_analyzer.py --help` lists
every option.

The command line option `--csv` also writes a sentence-by-sentence spreadsheet (`<name>_sentences.csv`).

## What's in this folder

| File | What it does |
|---|---|
| `app.py` | The browser page |
| `reason_analyzer.py` | The command line (analyze, judge, merge) |
| `pipeline.py` | One run from start to finish: read, first guess, AI judging, report |
| `ai_judge.py` | AI judging with the Grok API, including checking the answers |
| `REVIEW_GUIDE.md` | The judging rules, used by people and by AI judging |
| `reason_types.py` | The 11 types, their descriptions, keywords and bridge words |
| `analyzer_core.py`, `pdf_extract.py`, `html_extract.py`, `prefilter.py` | Reading files and finding sentences |
| `review.py`, `reasoning_profile.py`, `report_pdf.py`, `source_meta.py` | Applying decisions, the summary, and the PDF report |
| `tests/test_ai_judge_mock.py` | An offline test of AI judging (no key needed) |
| `examples/` | One AI-judged example report of a public-domain speech |

To try the offline test: `python3 tests/test_ai_judge_mock.py`

## Credit

The Reason Analyzer and Story Thinking are the work of **John Lewis, Ed.D.**, Center for Story Thinking and Explanation
Age LLC.

- Center for Story Thinking: [storythinking.org](https://storythinking.org)
- Story Thinking framework: [explanationage.com/story-thinking](https://explanationage.com/story-thinking)
- Book: *Story Thinking* (2019), [amazon.com/dp/1088545858](https://www.amazon.com/dp/1088545858/)

The example reports analyze published works by other authors. Those works belong to their authors. The reports show
how their claims are supported and do not judge whether the claims are right.

## License

Copyright (C) 2026 John Lewis, Ed.D. (Explanation Age LLC).

This program is free software: you can redistribute it and/or modify it under the terms of the GNU General Public License version 3 (GPL-3.0). See [`LICENSE`](LICENSE).
