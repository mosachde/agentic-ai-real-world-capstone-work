# Thesis Check: capstone submission

Mohit Sachdeva · CMU Executive Education, *Agentic AI and Applications* · December 2026

Thesis Check is a multi-agent AI system that helps self-directed investors decide on evidence, not emotion. The investor states why they own a stock. Eight agents in a LangGraph workflow turn that reason into testable claims, gather evidence from SEC filings, argue the bull and bear case, fact-check every number, and return a cited verdict: Intact, Weakening or Broken. The investor confirms the claims and approves the verdict.

This folder holds the files for grading. The code, the evaluation and every checkpoint document are in the rest of this repository.

## Files in this folder

| File | What it is |
|---|---|
| [Capstone Final Report - Thesis Check.pdf](Capstone%20Final%20Report%20-%20Thesis%20Check.pdf) | The final report, about 1,300 words, in the ten sections of the 7.1 template: problem and user, goal and scope, architecture, design evolution, implementation, evaluation, safety, limitations and the repository link |
| [Thesis Check - Architecture.png](Thesis%20Check%20-%20Architecture.png) | The final architecture: eight agents, fixed paths and two human checkpoints |
| [Thesis Check - Final Presentation.pptx](Thesis%20Check%20-%20Final%20Presentation.pptx) | The 10-slide presentation; the speaker notes hold the full script, about 9 to 10 minutes |
| [Thesis Check - Final Presentation.pdf](Thesis%20Check%20-%20Final%20Presentation.pdf) | The same 10 slides as a PDF, for viewing without PowerPoint |
| [Thesis Check - Final Presentation (AI narration).mp4](Thesis%20Check%20-%20Final%20Presentation%20%28AI%20narration%29.mp4) | The presentation video, 9 minutes, 1080p: each slide is shown while a computer voice reads its script from the speaker notes |
| [Thesis Check - Final Presentation (AI narration).srt](Thesis%20Check%20-%20Final%20Presentation%20%28AI%20narration%29.srt) | Captions for the video |
| [Video Links for project](Video%20Links%20for%20project) | The video's link, running time and how it was narrated, plus links to two additional explainer videos |
| [Design Decisions - Thesis Check.pdf](Design%20Decisions%20-%20Thesis%20Check.pdf) | The ten main design decisions and the reason for each |
| [STP and Positioning - Thesis Check.pdf](STP%20and%20Positioning%20-%20Thesis%20Check.pdf) | Segmentation, targeting and positioning, written at the start of the program: who the system is for, the primary persona (Priya), and how it differs from existing AI investing tools |

Suggested order: the report, the architecture diagram, then the video. The design decisions and the STP document give background.

## Results in brief

The final evaluation is a scripted suite on dummy data: scripted model answers, synthetic filing passages and NVIDIA's real XBRL figures. All 10 cases match their reference outcome, all 32 checks pass, and all 4 planted faults are caught. The 28 offline tests and the evaluation run in CI on every push. A live evaluation with Claude on real filing text is the next step. Details are in [Evaluation](../README.md#evaluation) in the main README.

## Run it

No API key is needed. From the repository root, with Python 3.12:

```bash
cd code
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python -m demo.offline_demo                          # Priya's thesis, step by step -> Intact
python -m evals.run_evals --mode scripted --gate     # the evaluation and its release gate
python -m pytest -q                                  # 28 offline tests
```

## The rest of the repository

- [README](../README.md): the problem, design, quick start, evaluation and safety
- [code/](../code/): the Thesis Check package, demo, evaluation harness and tests
- [docs/](../docs/): every checkpoint document from 1.1 to 7.1, the full-length report and the design considerations log

Repository: https://github.com/mosachde/agentic-ai-real-world-capstone-work

*An educational decision-support tool, not financial advice.*
