# Reason Analyzer

**From the Center for Story Thinking · [storythinking.org](https://storythinking.org)**

The Reason Analyzer reads a document, a web page, or a meeting transcript and shows you **which claims come with a
reason, which ones don't, and what kind of reason each one uses.** It gives you a clear PDF report.

It does not decide who is right. It never judges whether a claim is true. It only looks at *how* each claim is
supported, so it works the same way on any topic and any point of view.

The Reason Analyzer is part of **Story Thinking**, a model of how people and organizations think through change,
originated by John Lewis, Ed.D. You can read more at
[explanationage.com/story-thinking](https://explanationage.com/story-thinking) and in the book
[*Story Thinking* (2019)](https://www.amazon.com/dp/1088545858/).

---

## What you get

- **Supported vs. orphaned.** A *supported* assertion has a reason connected to it, with a bridge word such as
  "because" or "so that", or a nearby sentence that gives the reason. An *orphaned* assertion is stated with no reason.
- **The type of each reason**, from the 11 types below.
- **An argument map**: each claim, its bridge word, its reason, and a short note on why that type was chosen.
- **A report summary** with key insights and a few questions that invite deeper thinking.
- Every count comes from one list of sentences, so the totals always add up, and the report checks that they do.

Two example reports are in [`examples/`](examples/).

## The 11 types of reason

| # | Type | What the reason is doing |
|---|---|---|
| 1 | Reaction | Instinctive, habitual, or emotional responses |
| 2 | Citation | Appeals to authority, rules, or established knowledge |
| 3 | Association | Connecting concepts through relationships or analogies |
| 4 | Definition | Label, meaning, or description, including how a thing works or what it is supposed to do |
| 5 | Deduction | Drawing specific conclusions from premises |
| 6 | Abduction | Working backward from a belief to find supporting evidence |
| 7 | Succession | Progression of stages in sequence, process, or cycle |
| 8 | Inspection | Analysis through direct observation, factors, and benchmarks against what is actually happening |
| 9 | Induction | Patterns from several instances or data to form hypotheses, tests, and generalizations |
| 10 | Motivation | Goals, desires, and obligations of a person or an AI acting as an agent |
| 11 | Narration | Story-driven, transformational, project-based thinking |

The descriptions are the logic. The keywords in [`reason_types.py`](reason_types.py) are only examples.

## Two kinds of report

1. **First-guess report (free, nothing leaves your computer).** The analyzer finds the sentences and labels them with
   word rules: bridge words and keyword hints. It's quick, but it misses reasons that are implied rather than stated
   with a bridge word. The report cover says **FIRST-GUESS PASS**.
2. **Judged report (uses your Grok API key).** Every sentence is read in context, along with the judging rules in
   [`REVIEW_GUIDE.md`](REVIEW_GUIDE.md), and sent to Grok to decide whether it is an assertion, whether it is
   supported, and which type its reason is. The analyzer then checks each answer, recounts everything, and builds the
   report. The report cover says **JUDGED REVIEW**.

## Install

You need **Python 3.10 or newer**, and **poppler** to read PDF files.

```bash
# poppler (for PDFs)
#   macOS:          brew install poppler
#   Ubuntu/Debian:  sudo apt install poppler-utils
#   Windows:        install poppler and add its "bin" folder to your PATH

python3 -m pip install -r requirements.txt
```

If poppler is missing, the page says so in plain language and shows how to install it. A web address, a Word file (.docx), or a text file (.txt) works without poppler.

## Run it in your browser

```bash
python3 app.py
```

This opens a page at `http://127.0.0.1:8765` on your own computer. On that page:

1. **Choose a file** (.pdf, .docx, .txt, .md, .vtt or .srt) **or paste a web page address**.
2. Optionally paste your **Grok API key** to get the judged report. Leave it blank for a first-guess report.
3. Click **Analyze**. The page shows each step while it works, then lets you view the PDF report and download it.

Reports are saved in the `outputs/` folder. To use another port: `python3 app.py --port 9000`.

## Try it in a Codespace

You can run the page in a GitHub Codespace without installing anything on your own computer.

1. On this repository's page on GitHub, click the green **Code** button.
2. Choose the **Codespaces** tab, then **Create codespace on main**.
3. Wait until the codespace is ready. It installs poppler (for PDFs) and the Python packages for you, and it forwards port 8765.
4. In the terminal, run `python app.py`.
5. The browser should open on its own. If it does not, click **Open in Browser** on the port 8765 notice.

PDF reading needs the free poppler tool. A new codespace installs it for you. If a PDF tells you poppler is missing, run `sudo apt install poppler-utils` in the terminal and try the PDF again. A web address, a Word file (.docx), or a text file (.txt) works without poppler.

## Run it from the command line

```bash
# First-guess report (no key needed)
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

## Using a Grok API key

- Get a key from xAI at [console.x.ai](https://console.x.ai).
- **Each person pays for their own use.** The cost goes to your own xAI account. Nobody else is billed, including the
  Center for Story Thinking. A short article usually costs well under a dollar; check your usage at [console.x.ai](https://console.x.ai). A long paper costs more, because the
  judging rules are sent along with each batch of about 60 sentences.
- The default model is `grok-4.7`. You can change it on the page (under "Model"), with `--model`, or with the
  `XAI_MODEL` setting. `grok-4.3` costs less and is a good choice for long documents.
- Your key is used only for that run. It is never saved to a file and never written to a log.

## Privacy

- **Without a key**, everything happens on your computer. Your document is not sent anywhere. (When you paste a web
  address, the analyzer downloads that page.)
- **With a key**, the sentences of your document, together with the judging rules, are sent to xAI's Grok API to be
  judged. xAI's own terms and privacy policy apply to that data. Please don't send documents you aren't allowed to share.
- Your files and reports stay in the `uploads/`, `outputs/` and `reports/` folders on your computer until you delete them.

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
| `examples/` | Two judged example reports |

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
