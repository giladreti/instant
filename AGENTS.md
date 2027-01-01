# For agents

- **Editing footage** (reviewing, reframing, cutting, grading, rendering a clip or photo): follow [.claude/skills/edit-clip/SKILL.md](.claude/skills/edit-clip/SKILL.md).
- **Changing the program:** what the SDK does is in `docs/sdk/`, our own methods in `docs/own/`. Without options that say otherwise, `--plain` gives the SDK's picture, pixel for pixel; keep it so. `tools/run_tests.py` runs the tests
  that a change can touch, `--all` everything. The other tools: [tools/README.md](tools/README.md). What is open is in `TODO.md`.
- Clips, frames, SDK files and networks do not belong in git, and clips are never changed.
