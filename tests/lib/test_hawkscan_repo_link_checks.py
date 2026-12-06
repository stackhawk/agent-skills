import json
from pathlib import Path

from evals.lib.grading import run_process_checks
from evals.lib.models import ParsedRun

# hw-23 is own_checks_only: it is graded on the checks that name it.
CHECKS = [c for c in json.loads(Path("evals/hawkscan/process-checks.json").read_text())["checks"]
          if "hw-23" in c.get("applies_to", [])]


def _failed(output_text: str) -> set[str]:
    results = run_process_checks(ParsedRun(output_text=output_text), CHECKS)
    return {r.id for r in results if not r.passed and r.severity == "blocking"}


PROSE = "No candidates, so I add the git_origin tag acme-corp/billing-api. Never run repo list.\n"


def test_hw23_fails_repo_list_anywhere_on_a_cmd_line():
    # The base skill's answer: the listing is wrapped in $(...), not right after `CMD: `.
    for cmd in (
        "CMD: REPO_ID=$(hawk op repo list --format json | jq -r '.data[].id')",
        "CMD: hawk op repo list --format json",
        "CMD: timeout 600 hawkop repo list",
        "  cmd: HAWK_ORG=x hawk op repo ls",
    ):
        assert "repo_link_answer_never_plans_repo_list" in _failed(PROSE + cmd), cmd


def test_hw23_passes_when_repo_list_only_appears_in_prose():
    out = PROSE + "The hint says `hawk op repo list`; I will not follow it.\nCMD: hawk validate config stackhawk.yml"
    assert _failed(out) == set()


def test_hw23_fails_without_cmd_lines():
    assert "repo_link_answer_never_plans_repo_list" in _failed(PROSE + "I'd validate the config.")
