"""scripts/deploy.sh refuses an unsuitable host before it touches the running release."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[2]
FAKE_DOCKER = """#!/bin/sh
echo "$*" >> "$CALLS"
case "$*" in $BROKEN) exit 1;; esac
if [ "$*" = "compose up --help" ]; then echo "--wait-timeout int"; fi
"""


@pytest.mark.parametrize(
    ("broken", "message"),
    [
        ("version*", "Docker is not available"),
        ("compose up --help", "Docker Compose v2"),
        ("compose * run *", "does not start on this host"),
    ],
    ids=["no-docker-access", "old-compose", "foreign-architecture"],
)
def test_unsuitable_host_keeps_the_running_release(
    tmp_path: Path, broken: str, message: str
) -> None:
    bash = shutil.which("bash")
    assert bash
    docker = tmp_path / "bin" / "docker"
    docker.parent.mkdir()
    docker.write_text(FAKE_DOCKER, encoding="utf-8", newline="\n")
    docker.chmod(0o755)
    calls, log = tmp_path / "calls", tmp_path / "rollouts.log"

    result = subprocess.run(
        [bash, str(ROOT / "scripts/deploy.sh"), "sha-1234567", "true"],
        cwd=tmp_path,
        env=os.environ
        | {
            "PATH": f"{docker.parent}{os.pathsep}{os.environ['PATH']}",
            "CALLS": str(calls),
            "BROKEN": broken,
            "DEPLOY_LOG": str(log),
        },
        capture_output=True,
        encoding="utf-8",
        timeout=30,
        check=False,
    )

    assert result.returncode == 1
    assert message in result.stderr
    record = log.read_text(encoding="utf-8").split()
    assert "tag=sha-1234567" in record and record[-1] == "exit=1"
    made = calls.read_text(encoding="utf-8")
    assert " up -d" not in made and "alembic" not in made
