# Public repository conventions

- Keep README.md in English by default. Link to README.zh-CN.md at the top and keep the two guides in sync.
- Write all public release titles and notes in English only. Follow docs/releases.md for each formal iteration: update VERSION, add the corresponding release note, update affected docs, push, and verify the GitHub Release.
- Use “Strengths” and “Areas for Continued Improvement” in English. Use “优势” and “需要持续改进的地方” in the Chinese README. Distinguish synthetic tests from live tasks, components from end-to-end results, and observed facts from pending checks. Never count a person's work as agent success.
- Publish only general-purpose code, synthetic examples, and de-identified aggregate results. Never include user actions, private paths, window contents, session logs, screenshots, credentials, or machine identifiers. Inspect the staged diff instead of syncing a local workspace.
- Never start desktop control or live input tests automatically. Do not broaden the user's authorization.
