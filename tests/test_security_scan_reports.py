"""Security findings must survive normalization; raw secrets must not reach artifacts."""

import json
import subprocess

import pytest

from scripts import run_security_scans as scan


def test_advisory_aliases_deduplicate_without_losing_fix_versions():
    raw = {
        "dependencies": [
            {
                "name": "example",
                "version": "1",
                "vulns": [
                    {"id": "PYSEC-1", "aliases": ["CVE-2026-1111", "GHSA-aaaa-bbbb-cccc"], "fix_versions": ["2"]},
                    {"id": "GHSA-aaaa-bbbb-cccc", "aliases": ["CVE-2026-1111"], "fix_versions": ["2.0"]},
                ],
            }
        ]
    }
    report = scan.dependency_report(
        raw, 1, [{"name": "example", "version": "1"}], [{"name": "example", "version": "1"}]
    )
    assert report["status"] == "FINDINGS"
    assert report["raw_advisory_records"] == 2
    assert report["unique_package_advisories"] == 1
    vulnerability = report["dependencies"][0]["vulnerabilities"][0]
    assert vulnerability["id"] == "CVE-2026-1111" and vulnerability["fix_versions"] == ["2", "2.0"]


@pytest.mark.parametrize("problem", ["changed", "missing", "skipped"])
def test_partial_environment_coverage_is_not_reported_as_clean(problem):
    before = [{"name": "example", "version": "1"}]
    after = before if problem != "changed" else [{"name": "example", "version": "2"}]
    packages = [{"name": "example", "version": "1", "vulns": []}]
    if problem == "missing":
        before = before + [{"name": "missing", "version": "1"}]
        after = before
    elif problem == "skipped":
        packages[0]["skip_reason"] = "private exception details must not be copied"
    report = scan.dependency_report({"dependencies": packages}, 0, before, after)
    assert report["status"] == "INCOMPLETE"
    assert report["coverage_complete"] is False
    assert "private exception" not in json.dumps(report)


@pytest.mark.parametrize(
    ("raw", "code"),
    [({}, 0), ({"dependencies": []}, 0), ({"dependencies": [{"name": "example", "version": "1", "vulns": []}]}, 2)],
)
def test_audit_tool_error_or_empty_inventory_is_not_clean(raw, code):
    with pytest.raises(ValueError):
        scan.dependency_report(raw, code, [], [])


def raw_finding():
    return {
        "File": "tests/example.py",
        "RuleID": "generic-api-key",
        "StartLine": 3,
        "EndLine": 3,
        "Commit": "a" * 40,
        "Secret": "never publish this value",
        "Match": "never publish this match",
        "Line": "never publish this line",
        "Author": "private author",
        "Email": "private email",
        "Message": "private commit body",
    }


def test_secret_report_only_keeps_location_rule_and_commit():
    result = scan.sanitized_findings([raw_finding()], 10)
    assert result["status"] == "FINDINGS"
    assert result["finding_count"] == 1
    item = result["findings"][0]
    assert set(item) == {"file", "rule_id", "start_line", "end_line", "commit", "reference", "review_status"}
    assert "private" not in json.dumps(result) and "never publish" not in json.dumps(result)


@pytest.mark.parametrize(("rows", "code"), [([], 1), ([], 10), ([raw_finding()], 0), ([raw_finding()], 2)])
def test_gitleaks_errors_or_inconsistent_results_never_pass(rows, code):
    with pytest.raises(ValueError):
        scan.sanitized_findings(rows, code)


@pytest.mark.parametrize("path", ["../outside.py", "/outside.py", "C:/outside.py"])
def test_secret_report_rejects_unexpected_external_paths(path):
    raw = raw_finding() | {"File": path}
    with pytest.raises(ValueError):
        scan.sanitized_findings([raw], 10)


def test_severity_comes_from_advisory_metadata_not_an_invented_default():
    packages, _ = scan.normalize_dependencies(
        {
            "dependencies": [
                {"name": "example", "version": "1", "vulns": [{"id": "GHSA-aaaa-bbbb-cccc", "fix_versions": []}]}
            ]
        }
    )
    scan.enrich_severity(
        packages,
        fetch=lambda _: {
            "database_specific": {"severity": "HIGH"},
            "severity": [{"type": "CVSS_V3", "score": "CVSS:3.1/unit"}],
        },
    )
    assert packages[0]["vulnerabilities"][0]["severity"] == "HIGH"

    def failed(_):
        raise OSError("private network exception")

    packages[0]["vulnerabilities"][0]["severity"] = "UNKNOWN"
    scan.enrich_severity(packages, fetch=failed)
    assert packages[0]["vulnerabilities"][0]["severity"] == "UNKNOWN"
    assert "private network" not in json.dumps(packages)


def test_gitleaks_invocation_scans_all_refs_and_disables_project_suppression(monkeypatch, tmp_path):
    report = tmp_path / "report.json"
    calls = []

    def command(args, **kwargs):
        calls.append([str(value) for value in args])
        report.write_text("[]", encoding="utf-8")
        return subprocess.CompletedProcess(args, 0, "", "potentially sensitive stderr")

    monkeypatch.setattr(scan, "command", command)
    result = scan.scan_secrets("gitleaks", "git", scan.ROOT, report, tmp_path / "empty-ignore")
    assert result["status"] == "PASS"
    assert "--log-opts=--all --full-history -m" in calls[0]
    assert "--redact=100" in calls[0] and "--ignore-gitleaks-allow" in calls[0]
    assert "--exit-code=10" in calls[0]
    assert "sensitive" not in json.dumps(result)


@pytest.mark.parametrize("extra", ["", " another_key=unreviewed"])
def test_location_review_does_not_suppress_raw_findings_or_hide_extra_fields(monkeypatch, extra):
    raw = raw_finding() | {"File": "eval/pilot/backend_events.txt", "StartLine": 1, "EndLine": 1}
    report = scan.sanitized_findings([raw], 10)
    line = (
        "2026-12-06 07:11:39,707 INFO ai20k.api api error ticket=00000000-0000-0000-0000-000000000001 status=403 code=forbidden"
        + extra
    )
    monkeypatch.setattr(scan, "command", lambda *args: subprocess.CompletedProcess(args, 0, line, ""))
    review = scan.review_history_locations(report["findings"])
    assert review["entries"][0]["classification"] == ("NEEDS_REVIEW" if extra else "TICKET_IDENTIFIER")
    assert report["finding_count"] == 1 and report["findings"][0]["review_status"] == "NEEDS_REVIEW"


def test_cli_refuses_existing_artifact_without_running_tools(tmp_path, monkeypatch):
    tool = tmp_path / "tool.exe"
    tool.write_text("not executed")
    (tmp_path / "dependency_audit.json").write_text("keep")
    monkeypatch.setattr(scan, "command", lambda *args: pytest.fail("Must not execute tools"))
    with pytest.raises(SystemExit) as error:
        scan.main(["--audit-python", str(tool), "--gitleaks", str(tool), "--output-dir", str(tmp_path)])
    assert error.value.code == 2
    assert (tmp_path / "dependency_audit.json").read_text() == "keep"
