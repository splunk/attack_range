"""Atomic tests are judged by their output as well as by their exit code."""

from pathlib import Path
from typing import Any

from attack_range_infrastructure.atomic_outcome import assess
from attack_range_infrastructure.simulations import _result_error, _summary

WINPWN = (Path(__file__).parent / "fixtures" / "atomic_winpwn_errors.txt").read_text()


def _run(stdout: str, tests: list[dict[str, Any]] | None = None, **fields: Any) -> dict[str, Any]:
    result: dict[str, Any] = {
        "technique": "T1078.003",
        "guid": "",
        "stdout": stdout,
        "stderr": "",
        "return_code": 0,
        "failed": False,
        "timed_out": False,
        "tests": tests if tests is not None else [{"technique": "T1078.003", "test_number": "6", "exit_code": "0"}],
        "prereqs": {"return_code": 0, "stdout": "", "stderr": "", "skipped": False},
        "cleanup": {"return_code": 0, "stdout": "", "stderr": "", "skipped": False},
    }
    result.update(fields)
    return assess(result)


def _section(body: str, test: str = "T1078.003-6", exit_code: int = 0) -> str:
    return f"Executing test: {test} Name\n{body}\nExit code: {exit_code}\nDone executing test: {test} Name\n"


def test_powershell_errors_with_exit_code_0_are_not_a_success() -> None:
    result = _run(WINPWN)

    assert result["outcome"] == "errors"
    assert result["success"] is False
    assert result["tests"][0]["outcome"] == "errors"
    assert [issue["error_id"] for issue in result["issues"]] == ["WebException", "WebException", "CommandNotFoundException"]
    first, _, last = result["issues"]
    assert first["message"] == (
        'Exception calling "DownloadString" with "1" argument(s): "Could not find a part of the path '
        "'C:\\PowerSharpPack\\master\\PowerSharpBinaries\\Invoke-Certify.ps1'.\""
    )
    assert first["test"] == "T1078.003-6"
    assert last["message"].startswith("Invoke-TheKatz : The term 'Invoke-TheKatz' is not recognized")
    assert last["message"].endswith("verify that the path is correct and try again.")
    assert "Dumping Credentials" not in " ".join(issue["message"] for issue in result["issues"])


def test_clean_output_with_exit_code_0_succeeds() -> None:
    result = _run(_section("Hello from the atomic"))

    assert result["outcome"] == "succeeded"
    assert result["success"] is True
    assert result["issues"] == []


def test_a_non_zero_exit_code_fails() -> None:
    result = _run(_section("boom", exit_code=1), tests=[{"technique": "T1078.003", "test_number": "6", "exit_code": "1"}])

    assert result["outcome"] == "failed"


def test_shell_errors_are_found() -> None:
    body = "sh: 1: mimikatz: command not found\ncat: /etc/shadow: Permission denied\ndone"
    result = _run(_section(body))

    assert result["outcome"] == "errors"
    assert [issue["message"] for issue in result["issues"]] == [
        "sh: 1: mimikatz: command not found",
        "cat: /etc/shadow: Permission denied",
    ]


def test_each_test_is_judged_by_its_own_output() -> None:
    stdout = _section("all good", "T1078.003-1") + _section("'x' is not recognized as an internal or external command,", "T1078.003-2")
    tests = [
        {"technique": "T1078.003", "test_number": "1", "exit_code": "0"},
        {"technique": "T1078.003", "test_number": "2", "exit_code": "0"},
    ]
    result = _run(stdout, tests=tests)

    assert [test["outcome"] for test in result["tests"]] == ["succeeded", "errors"]
    assert result["outcome"] == "errors"
    assert _summary([result])["succeeded"] == 1
    assert _summary([result])["errors"] == 1


def test_the_same_error_printed_again_is_counted_once() -> None:
    result = _run(_section("Access is denied.\nAccess is denied.\nAccess is denied."))

    assert len(result["issues"]) == 1
    assert result["issues"][0]["count"] == 3


def test_a_missing_prerequisite_counts_and_cleanup_errors_do_not() -> None:
    prereqs = {"return_code": 0, "stdout": "Failed to meet prereq: Mimikatz must exist on disk", "stderr": "", "skipped": False}
    with_prereq = _run(_section("ok"), prereqs=prereqs)
    cleanup = {"return_code": 0, "stdout": "Remove-Item: Cannot find path 'C:\\x' because it does not exist.", "stderr": "", "skipped": False}
    with_cleanup = _run(_section("ok"), cleanup=cleanup)

    assert with_prereq["outcome"] == "errors"
    assert with_prereq["issues"][0]["source"] == "prerequisites"
    assert with_cleanup["outcome"] == "succeeded"
    assert with_cleanup["issues"][0]["source"] == "cleanup"


def test_no_test_run_is_reported() -> None:
    result = _run("PathToAtomicsFolder = C:\\AtomicRedTeam\\atomics\n\nFound 0 atomic tests applicable to windows platform", tests=[])

    assert result["outcome"] == "not_run"


def test_a_run_ansible_stopped_takes_its_tests_with_it() -> None:
    result = _run(_section("ok"), timed_out=True, failed=True, return_code=-1)

    assert result["outcome"] == "timed_out"
    assert result["tests"][0]["outcome"] == "timed_out"


def test_the_simulation_error_names_the_first_error() -> None:
    result = _run(WINPWN)

    assert _result_error([result]).startswith('T1078.003 exited 0 but printed errors: Exception calling "DownloadString"')


def test_powershell_7_one_line_errors_are_found() -> None:
    result = _run(_section("Invoke-WebRequest: Response status code does not indicate success: 404 (Not Found)."))

    assert result["outcome"] == "errors"
    assert result["issues"][0]["message"].startswith("Invoke-WebRequest: Response status code")
