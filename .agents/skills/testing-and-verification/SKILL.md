---
name: testing-and-verification
description: Use when adding or reviewing tests, quality checks, or completeness verification.
---

# Testing and verification

- Prefer focused, deterministic tests with synthetic data and no paid API requirement.
- Check failure paths and incomplete inputs, not only successful cases.
- Run Ruff lint, Ruff format check, and pytest for Python changes.
- Verify note coverage against supplied sources and make limits visible.
- Report checks actually run; never present unexecuted checks as passing.
