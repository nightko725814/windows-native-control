# Publishing a release

Write every public release title and all release notes **in English only**. The Markdown file in `releases/` is the source for the GitHub Release body. Do not maintain a separate translated changelog.

## Checklist

1. Work in the public checkout. Bring in only reviewed, general-purpose code. Never copy a private development directory, task history, screenshots, terminal output, or real user interactions into this repository.
2. On Windows, run `tools/test_offline.py`, `tools/check_tools.py`, and `tools/benchmark.py` with the project interpreter. Test changed behavior separately. Record the environment, denominators, failures, and untested areas. Report human assistance separately from independent agent results.
3. Choose an unused `X.Y.Z` or `X.Y.Z-rN` version. Update `VERSION` and add `releases/<version>.md` using the English template below. Keep the [English README](../README.md) and [Simplified Chinese README](../README.zh-CN.md) in sync. The language switch belongs at the top of both files.
4. Run `python tools/check_release.py` and `git diff --cached --check`. The checker validates the version, required English headings, and common privacy and language mistakes. It cannot certify English prose or detect every disclosure. Read the entire staged diff and commit message before pushing the version and notes together to `main`.
5. The [workflow](../.github/workflows/release.yml) checks changes to `VERSION` or `releases/*.md` on `main`. For a new version it creates the tag `v<version>` at the pushed commit and uses the corresponding Markdown file as the release body. GitHub source archives contain all tracked files at the tag.
6. Verify the public body against the reviewed file and the tag against the intended commit before announcing publication.

The workflow starts on GitHub after a push. It does not monitor the local desktop or upload local changes. If a run fails, inspect the tag and release first, then retry the workflow from `main` if appropriate. Existing releases are skipped, not updated automatically. Never move an existing release tag.

## Release note template

```markdown
# Native Control X.Y.Z · Short summary

## What's New
Describe user-visible changes and compatibility.

## Strengths
Explain what the design improves and which evidence supports that claim.

## Validation
Give the environment, test scope, denominators, results, failures, and untested areas. Use public aggregates only.

## Areas for Continued Improvement
Explain where the current behavior can fail and how to evaluate the next change.

## Installation and Upgrades
Describe dependency changes, configuration migration, rollback, and links to setup instructions.
```
