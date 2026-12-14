"""Judge how an atomic test went from its output, not only from its exit code.

Invoke-AtomicTest reports the exit code of the process it starts. A PowerShell executor keeps going after
a non-terminating error (a failed download, an unknown cmdlet) and still exits 0, and a shell command
whose last line works hides the failures before it. So each test's output is read for error records,
and a test that exited 0 but printed errors is reported as "errors", not as a success.
"""

from __future__ import annotations

import re
from typing import Any, Optional

# Outcomes from best to worst; a technique run takes the worst outcome of its tests.
OUTCOMES = ("succeeded", "errors", "not_run", "failed", "timed_out")

_MAX_ISSUES = 50
_MAX_MESSAGE = 500

_EXECUTING = re.compile(r"^Executing test: (T\d{4}(?:\.\d{3})?-\d+)\b.*$", re.MULTILINE)
_DONE = re.compile(r"^Done executing test: ", re.MULTILINE)
_EXIT_CODE = re.compile(r"^Exit code: (-?\d+)\s*$", re.MULTILINE)
_TIMED_OUT = re.compile(r"Process Timed out after|timed out after \d+ seconds", re.IGNORECASE)

# A PowerShell error record as the console prints it:
#   <message, possibly wrapped over several lines>
#   At line:4778 char:1                      (or "At C:\path\file.ps1:12 char:3")
#   + <code>
#   + ~~~~~
#       + CategoryInfo          : NotSpecified: (:) [], MethodInvocationException
#       + FullyQualifiedErrorId : WebException
_AT_LINE = re.compile(r"^At (?:line:\d+|.+:\d+) char:\d+\s*$")
_ERROR_ID = re.compile(r"^\s*\+ FullyQualifiedErrorId : (.+?)\s*$")
_CATEGORY = re.compile(r"^\s*\+ CategoryInfo\s*: (.+?)\s*$")
_MESSAGE_START = re.compile(
    r"^(?:Exception |[\w.\-\\]+ : |The term |Cannot |Access |Unable |Could not |You cannot |Method invocation |"
    r"Missing |Unexpected |The (?:specified|system|path|file) )"
)

# One-line failures of cmd.exe, sh, bash, Python, and PowerShell 7.
_LINE_ERRORS = [
    re.compile(r"^.+: command not found\s*$"),
    re.compile(r"^.+: No such file or directory\s*$"),
    re.compile(r"^.+: Permission denied\s*$"),
    re.compile(r"^.+: Operation not permitted\s*$"),
    re.compile(r"^.*is not recognized as an internal or external command.*$"),
    re.compile(r"^The system cannot find the (?:file|path) specified\.?\s*$"),
    re.compile(r"^Access is denied\.?\s*$"),
    re.compile(r"^Traceback \(most recent call last\):\s*$"),
    re.compile(r"^(?:\w+Error|\w+Exception): .+$"),
    # PowerShell 7 prints an error on one line: "Get-Item: Cannot find path ...".
    re.compile(r"^[A-Z][a-z]+-[A-Za-z0-9]+ ?: .+$"),
]

# What Invoke-AtomicTest -GetPrereqs prints when a prerequisite could not be put in place.
_PREREQ_FAILED = re.compile(r"^\s*(?:Failed to meet prereq|Prerequisites not met)\s*:?\s*(.*?)\s*$", re.MULTILINE)


def assess(result: dict[str, Any]) -> dict[str, Any]:
    """Add outcome, issues, and a per-test outcome to a normalized result of the role."""
    stdout = result.get("stdout") or ""
    stderr = result.get("stderr") or ""
    sections = _sections(stdout)
    tests = result.get("tests") or []

    issues: list[dict[str, Any]] = []
    for test_id, text in sections:
        issues.extend(_issues(text, "execution", test_id))
    if not sections:
        issues.extend(_issues(stdout, "execution", None))
    issues.extend(_issues(stderr, "execution", None))
    prereqs = result.get("prereqs") or {}
    issues.extend(_prerequisite_issues(prereqs))
    issues.extend(_issues(prereqs.get("stderr") or "", "prerequisites", None))
    cleanup = result.get("cleanup") or {}
    issues.extend(_issues(_join(cleanup.get("stdout"), cleanup.get("stderr")), "cleanup", None))
    issues = _merge(issues)

    exit_codes = {test_id: _exit_code(text) for test_id, text in sections}
    timed_out_ids = {test_id for test_id, text in sections if _TIMED_OUT.search(text)}
    run = _run_outcome(result)
    for test in tests:
        test_id = _test_id(test)
        outcome = _test_outcome(test, test_id, issues, exit_codes, timed_out_ids)
        # A run Ansible stopped or that failed as a whole takes its tests with it.
        test["outcome"] = worst([outcome, run]) if run else outcome

    result["issues"] = issues[:_MAX_ISSUES]
    result["outcome"] = _outcome(result, sections, tests, issues, timed_out_ids)
    result["success"] = result["outcome"] == "succeeded"
    return result


def worst(outcomes: list[str]) -> str:
    return max(outcomes, key=OUTCOMES.index) if outcomes else "not_run"


def _outcome(
    result: dict[str, Any],
    sections: list[tuple[str, str]],
    tests: list[dict[str, Any]],
    issues: list[dict[str, Any]],
    timed_out_ids: set[str],
) -> str:
    if timed_out_ids:
        return "timed_out"
    run = _run_outcome(result)
    if run:
        return run
    if tests:
        return worst([test["outcome"] for test in tests])
    if not sections:
        # Invoke-AtomicTest ran nothing: no test fits the platform, or the guid was not found.
        return "not_run"
    if any(code not in (None, 0) for code in (_exit_code(text) for _, text in sections)):
        return "failed"
    if any(issue["source"] in ("execution", "prerequisites") for issue in issues):
        return "errors"
    return "succeeded"


def _run_outcome(result: dict[str, Any]) -> Optional[str]:
    if result.get("timed_out"):
        return "timed_out"
    if result.get("failed") or result.get("return_code") not in (0, None):
        return "failed"
    return None


def _test_outcome(
    test: dict[str, Any],
    test_id: Optional[str],
    issues: list[dict[str, Any]],
    exit_codes: dict[str, Optional[int]],
    timed_out_ids: set[str],
) -> str:
    if test_id in timed_out_ids:
        return "timed_out"
    code = _int(test.get("exit_code"))
    if code is None and test_id:
        code = exit_codes.get(test_id)
    if code not in (None, 0):
        return "failed"
    counted = [
        issue for issue in issues
        if issue["source"] in ("execution", "prerequisites") and issue["test"] in (None, test_id)
    ]
    return "errors" if counted else "succeeded"


def _sections(stdout: str) -> list[tuple[str, str]]:
    """The output of each test, from its "Executing test:" line to its "Done executing test:" line."""
    starts = list(_EXECUTING.finditer(stdout))
    sections = []
    for index, start in enumerate(starts):
        end = starts[index + 1].start() if index + 1 < len(starts) else len(stdout)
        text = stdout[start.end():end]
        done = _DONE.search(text)
        sections.append((start.group(1), text[: done.start()] if done else text))
    return sections


def _issues(text: str, source: str, test_id: Optional[str]) -> list[dict[str, Any]]:
    if not text.strip():
        return []
    lines = text.splitlines()
    issues = []
    used: set[int] = set()
    for index, line in enumerate(lines):
        match = _ERROR_ID.match(line)
        if not match:
            continue
        at = _record_start(lines, index)
        if at is None:
            continue
        message_lines = _message(lines, at)
        category = next((m.group(1) for m in map(_CATEGORY.match, lines[at:index]) if m), None)
        used.update(range(at - len(message_lines), index + 1))
        issues.append(_issue(source, test_id, " ".join(message_lines), match.group(1), category))
    for index, line in enumerate(lines):
        if index in used:
            continue
        stripped = line.strip()
        if any(pattern.match(stripped) for pattern in _LINE_ERRORS):
            issues.append(_issue(source, test_id, stripped, None, None))
    return issues


def _record_start(lines: list[str], error_id_index: int) -> Optional[int]:
    """The "At line:" line of the error record that ends at error_id_index."""
    for index in range(error_id_index - 1, max(-1, error_id_index - 12), -1):
        if _AT_LINE.match(lines[index].strip()):
            return index
        if not lines[index].lstrip().startswith("+"):
            return None
    return None


def _message(lines: list[str], at_index: int) -> list[str]:
    """The message lines above "At line:", back to a blank line, the previous record, or ordinary output."""
    collected: list[str] = []
    for index in range(at_index - 1, max(-1, at_index - 12), -1):
        line = lines[index]
        if not line.strip() or line.lstrip().startswith("+") or _EXECUTING.match(line):
            break
        collected.insert(0, line.strip())
        if _MESSAGE_START.match(line.strip()):
            break
    starts = [i for i, line in enumerate(collected) if _MESSAGE_START.match(line)]
    return collected[starts[-1]:] if starts else collected


def _prerequisite_issues(prereqs: dict[str, Any]) -> list[dict[str, Any]]:
    text = prereqs.get("stdout") or ""
    return [
        _issue("prerequisites", None, f"Prerequisite not met: {match.group(1)}".rstrip(": "), None, None)
        for match in _PREREQ_FAILED.finditer(text)
    ]


def _issue(source: str, test_id: Optional[str], message: str, error_id: Optional[str], category: Optional[str]) -> dict[str, Any]:
    message = " ".join(message.split())
    if len(message) > _MAX_MESSAGE:
        message = message[: _MAX_MESSAGE - 1] + "…"
    return {"source": source, "test": test_id, "message": message, "error_id": error_id, "category": category, "count": 1}


def _merge(issues: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The same error printed again and again is one issue with a count."""
    merged: dict[tuple[Any, ...], dict[str, Any]] = {}
    for issue in issues:
        key = (issue["source"], issue["test"], issue["message"], issue["error_id"])
        if key in merged:
            merged[key]["count"] += 1
        else:
            merged[key] = issue
    return list(merged.values())


def _exit_code(text: str) -> Optional[int]:
    codes = _EXIT_CODE.findall(text)
    return int(codes[-1]) if codes else None


def _test_id(test: dict[str, Any]) -> Optional[str]:
    technique, number = test.get("technique"), test.get("test_number")
    return f"{technique}-{number}" if technique and number else None


def _int(value: Any) -> Optional[int]:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return None


def _join(*parts: Any) -> str:
    return "\n".join(part for part in parts if isinstance(part, str) and part.strip())
