# Subagent orchestration for PDF-score jobs

Use fresh subagents for independent, file-bounded **review and investigation**. Keep global musical
state and shared writes in the main agent. The goal is both parallel wall-clock progress and a small
main context; inheriting the main transcript would defeat the second goal.

## What to delegate

Suitable after `probe`, `score.json` and `audit.json` exist:

- Review disjoint page/system overlays against the model.
- Investigate separate unclassified glyph clusters and propose normalized rules with evidence.
- Resolve a scoped notation question (for example, triplet candidates in named bars).
- Transcribe independent PDFs into separate job directories.
- Review the generated preview on disjoint pages after GP build.

Keep in the main agent:

- Initial source routing, staff-space calibration and renderer-profile decisions.
- Bar numbering, meter/key continuity, cross-system ties and final model edits.
- Shared `score.json`, `toolkit/data/glyph-rules.json` and GP output writes.
- Final tick/GP/GPIF audits and delivery decisions.

Do not split a single shared file between concurrent writers. Do not delegate per-page transcription
as if pages were independent when clef, meter, ties or note spelling cross the boundary.

## File contract

Create one output directory per subagent. Give each a short brief containing:

1. The exact page/system/bar scope and the question to answer.
2. Absolute input paths: PDF, `score.json`, relevant overlays/crops and `toolkit/data/glyph-rules.json` when needed.
3. Read-only inputs and the one output file the agent owns.
4. The output schema below, the completion criterion, and a short-summary limit.
5. Instruction to use the bundled tools rather than rewriting them, and to report uncertainty explicitly.

Suggested review output (`work/review/p00-s00.json`):

```json
{
  "scope": {"page": 0, "system": 0},
  "status": "issues",
  "reviewed_bars": [1, 2, 3, 4],
  "issues": [
    {
      "bar": 4,
      "staff": "bass",
      "event": 1,
      "kind": "ottava-range",
      "evidence": "8 digit and dashed line begin before this note; rest before it carries no ottava",
      "suggested_action": "Confirm the first covered note; do not attach ottava to the rest",
      "confidence": "high"
    }
  ],
  "unverified": []
}
```

Completion means every assigned system/bar has a recorded status, every issue identifies its source
coordinates, and no assigned region is silently skipped. The subagent returns only a short summary
(counts, highest-value findings, output path); the main agent reads the JSON on demand.

## Execution pattern

- Launch independent subagents in the same message so they run concurrently.
- Assign disjoint output paths. Inputs and the shared rule library stay read-only during the run.
- Keep the brief self-contained; do not fork a large main context merely to avoid writing the brief.
- Bound each assignment to a small set of systems or one investigation question.
- When results arrive, verify source evidence before applying edits. A subagent report is a proposal,
  not proof of correctness.
- Apply accepted model/rule changes centrally, then rerun model audit, GP build, `gp_verify` and
  `pdf_gp_audit`. Run `node <skill>/scripts/selfcheck.mjs` after any skill change.
- Summarize which regions were independently reviewed and which remain unverified in the final report.

If the provider throttles concurrent requests, reduce concurrency instead of duplicating calls. If a
subagent fails or returns no artifact, report that region as unreviewed and do only the missing work.
