# Documentation update bundle — merge instructions

This ZIP is a **drop-in documentation update** for the existing `hackfusion-grievance-platform` repository. It contains documentation and project-level AI/security instructions only; it does not contain or overwrite application source code, downloaded challenge datasets, environment secrets, or the separate private `Evaluation` folder.

## Apply the update

1. Make sure the repository is committed or back it up before replacing documentation.
2. Extract this ZIP directly into the root of your existing `hackfusion-grievance-platform` folder (the folder containing `backend`, `frontend`, `contracts`, `data`, `docs` and `scripts`).
3. Allow the extractor/editor to merge folders and replace the listed files when prompted.
4. Confirm that the folder names under `docs/planning` match the structure shown in your VS Code screenshot.
5. Review `docs/planning/README.md` and `docs/planning/decision-log.md` as the current status/decision index.
6. Check `git status`, then commit the documentation update.

Suggested commands from the repository root:

```bash
git status
git add AGENTS.md README.md SECURITY.md UPDATE-INSTRUCTIONS.md docs
git commit -m "docs: approve implementation roadmap and close planning"
git push
```

## Approval state captured in this bundle

- Stages 0–6 are approved.
- Stage 6 approval is DEC-033, dated 25 November 2026. Implementation is authorised to begin at M0 using the POC-first M0–M8 roadmap.
- Supabase Auth is approved as the identity provider; the user-facing sign-in method remains undecided (DEC-032).
- Maharashtra department-specific working-day SLA convention is approved (DEC-027).
- LangGraph is the sole orchestration runtime; selected LangChain components are permitted without a second agent loop (DEC-028).
- Stage 5 security/evaluation gates apply throughout implementation.
- Production deployment is not authorised by this planning approval.

## Important

The bundle does not claim that the architecture POCs have passed or that any application feature has been implemented. The first development work is M0, including the POCs and reproducible local toolchain. Do not copy any hidden/private evaluation fixtures into this repository.
