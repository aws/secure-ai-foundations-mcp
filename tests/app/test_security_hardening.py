# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""Tests for hardening."""

import os
import stat
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from fastmcp.exceptions import ToolError
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.responses import PlainTextResponse
from starlette.routing import Route
from starlette.testclient import TestClient

from app.utils import logging_config
from app.utils.rate_limit import RateLimitMiddleware
from app.validation.placeholder_resolver import (
    Placeholder,
    PlaceholderResolver,
    PlaceholderType,
    validate_custom_value,
)

# ----------------------------------------------------------------


def _ph(name, ptype):
    return Placeholder(name=name, placeholder_type=ptype, original_text=f"${{{name}}}")


@pytest.mark.parametrize(
    "ptype,good",
    [
        (PlaceholderType.VPC, "vpc-0abc1234"),
        (PlaceholderType.SUBNET, "subnet-0abc1234,subnet-0def5678"),
        (PlaceholderType.SECURITY_GROUP, "sg-0abc12345678def01"),
        (PlaceholderType.ACCOUNT, "123456789012"),
        (PlaceholderType.REGION, "us-east-1"),
        (PlaceholderType.EMAIL, "a.b@example.com"),
        (PlaceholderType.CIDR, "10.0.0.0/16"),
        (PlaceholderType.ARN, "arn:aws:iam::123456789012:role/my-role"),
        (PlaceholderType.BUCKET, "my-bucket-1"),
    ],
)
def test_custom_value_accepts_own_format(ptype, good):
    assert validate_custom_value(_ph("X", ptype), good) == good


@pytest.mark.parametrize(
    "ptype,bad",
    [
        (PlaceholderType.VPC, "not-a-vpc"),
        (PlaceholderType.VPC, "sg-0abc1234"),  # valid for another parameter
        (PlaceholderType.ACCOUNT, "12345"),
        (PlaceholderType.REGION, "us-east-1; rm"),
        (PlaceholderType.CIDR, "10.0.0.0/99"),
        (PlaceholderType.ARN, "not an arn"),
        (PlaceholderType.EMAIL, "nope"),
        (PlaceholderType.BUCKET, "UPPER_case"),
    ],
)
def test_custom_value_rejects_wrong_format(ptype, bad):
    with pytest.raises(ValueError):
        validate_custom_value(_ph("X", ptype), bad)


@pytest.mark.parametrize("ch", ["\n", "\r", "\0", "\x1b", "\x7f", "\x85", "\u2028"])
def test_custom_value_rejects_control_chars_even_for_generic(ch):
    with pytest.raises(ValueError, match="control"):
        validate_custom_value(_ph("THING", PlaceholderType.GENERIC), f"ok{ch}evil: 1")


def test_custom_value_rejects_non_scalar():
    with pytest.raises(ValueError):
        validate_custom_value(_ph("THING", PlaceholderType.GENERIC), {"a": 1})


def test_resolver_applies_per_parameter_validation():
    r = PlaceholderResolver("myorg")
    ph = _ph("VPC_ID", PlaceholderType.VPC)
    assert r.generate_value(ph, {"VPC_ID": "vpc-0abc1234"}) == "vpc-0abc1234"
    with pytest.raises(ValueError):
        r.generate_value(ph, {"VPC_ID": "subnet-0abc1234"})


# ----------------------------------------------------------------


def test_synth_command_is_pinned_no_install(monkeypatch):
    from app.tools.config_validator import synth_command

    monkeypatch.setenv("MDAA_CLI_VERSION", "2.3.4")
    cmd = synth_command("/x/mdaa.yaml")
    assert cmd[:3] == ["npx", "--no-install", "@aws-mdaa/cli@2.3.4"]
    assert cmd[3:] == ["synth", "-c", "/x/mdaa.yaml"]


@pytest.mark.parametrize("bad", ["latest", "^1.0.0", "1.0.0 --foo", "file:../x", ""])
def test_cli_version_env_must_be_exact_semver(monkeypatch, bad):
    from app.tools.config_validator import DEFAULT_MDAA_CLI_VERSION, get_mdaa_cli_spec

    monkeypatch.setenv("MDAA_CLI_VERSION", bad)
    assert get_mdaa_cli_spec() == f"@aws-mdaa/cli@{DEFAULT_MDAA_CLI_VERSION}"


def test_default_version_matches_makefile():
    import re

    from app.tools.config_validator import DEFAULT_MDAA_CLI_VERSION

    makefile = Path(__file__).resolve().parents[2] / "Makefile"
    m = re.search(r"^MDAA_CLI_VERSION\s*\??=\s*(\S+)", makefile.read_text(), re.M)
    assert m and m.group(1) == DEFAULT_MDAA_CLI_VERSION


def test_validator_synth_runs_in_private_tmp_with_ignore_scripts():
    from app.tools import config_validator

    seen = {}

    def fake_run(cmd, **kw):
        seen.update(kw, cmd=cmd, mode=stat.S_IMODE(os.stat(kw["cwd"]).st_mode))
        return MagicMock(returncode=0, stdout="", stderr="")

    with patch.object(config_validator.subprocess, "run", fake_run):
        out = config_validator._run_mdaa_cli_synth(Path("/tmp/mdaa.yaml"))
    assert out["valid"] is True
    assert seen["cmd"][1] == "--no-install"
    assert seen["env"]["npm_config_ignore_scripts"] == "true"
    assert seen["mode"] == 0o700
    assert Path(seen["cwd"]) != Path.cwd()
    assert not Path(seen["cwd"]).exists()  # cleaned up


def test_diagnoser_synth_uses_pinned_cmd_cwd_and_env():
    from app.tools import config_diagnoser

    captured = {}

    class FakeProc:
        returncode = 0
        pid = 1

        def communicate(self, timeout=None):
            return ("", "")

    def fake_popen(cmd, **kw):
        captured.update(kw, cmd=cmd)
        return FakeProc()

    with patch.object(config_diagnoser.subprocess, "Popen", fake_popen):
        res = config_diagnoser._run_synth(Path("/tmp/mdaa.yaml"), 5)
    assert res["passed"] is True
    assert "--no-install" in captured["cmd"]
    assert captured["cmd"][2].startswith("@aws-mdaa/cli@")
    assert captured["env"]["npm_config_ignore_scripts"] == "true"
    assert captured["cwd"]


# ----------------------------------------------------------------


def _app(verifier):
    mw = [Middleware(RateLimitMiddleware, limit_per_minute=2, jwt_subject_verifier=verifier)]
    return Starlette(routes=[Route("/mcp", lambda r: PlainTextResponse("ok"))], middleware=mw)


def test_rate_limit_keys_on_verified_subject_not_ip():
    verifier = lambda tok: {"a": "alice", "b": "bob"}.get(tok)  # noqa: E731
    client = TestClient(_app(verifier))  # same client IP for every request
    ha, hb = {"Authorization": "Bearer a"}, {"Authorization": "Bearer b"}
    assert [client.get("/mcp", headers=ha).status_code for _ in range(3)] == [200, 200, 429]
    # bob has an independent bucket even though the IP is shared
    assert client.get("/mcp", headers=hb).status_code == 200


def test_rate_limit_falls_back_to_ip_when_token_unverified():
    client = TestClient(_app(lambda tok: None))
    # distinct (forged) tokens must not mint new buckets
    codes = [
        client.get("/mcp", headers={"Authorization": f"Bearer forged{i}"}).status_code
        for i in range(3)
    ]
    assert codes == [200, 200, 429]


def test_rate_limit_without_verifier_ignores_authorization_header():
    client = TestClient(_app(None))
    codes = [
        client.get("/mcp", headers={"Authorization": f"Bearer t{i}"}).status_code for i in range(3)
    ]
    assert codes == [200, 200, 429]


def test_build_verifier_none_without_jwks_url(monkeypatch):
    from app.utils.rate_limit import build_jwt_subject_verifier

    monkeypatch.delenv("MDAA_JWT_JWKS_URL", raising=False)
    assert build_jwt_subject_verifier() is None


def test_verifier_returns_none_on_bad_token(monkeypatch):
    from app.utils.rate_limit import build_jwt_subject_verifier

    monkeypatch.setenv("MDAA_JWT_JWKS_URL", "https://127.0.0.1:9/jwks.json")
    verify = build_jwt_subject_verifier()
    assert verify is not None
    assert verify("not.a.jwt") is None


# ----------------------------------------------------------------

posix_only = pytest.mark.skipif(not hasattr(os, "geteuid"), reason="POSIX permissions")


@posix_only
def test_log_dir_created_0700(tmp_path):
    d = tmp_path / "a" / "logs"
    assert logging_config.resolve_log_dir(str(d)) == d
    assert stat.S_IMODE(os.stat(d).st_mode) == 0o700


@posix_only
def test_log_dir_group_world_writable_is_tightened(tmp_path):
    d = tmp_path / "logs"
    d.mkdir()
    os.chmod(d, 0o777)
    logging_config.resolve_log_dir(str(d))
    assert stat.S_IMODE(os.stat(d).st_mode) == 0o700


@posix_only
def test_log_dir_owned_by_other_uid_refused(tmp_path, monkeypatch):
    d = tmp_path / "logs"
    d.mkdir()
    monkeypatch.setattr(logging_config.os, "geteuid", lambda: os.stat(d).st_uid + 1)
    with pytest.raises(logging_config.LogDirectoryError, match="owned by another"):
        logging_config._check_log_dir(d)


@posix_only
def test_log_dir_symlink_refused(tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "link"
    link.symlink_to(real)
    with pytest.raises(logging_config.LogDirectoryError):
        logging_config._check_log_dir(link)


@posix_only
def test_unusable_user_dir_falls_back_to_per_user_default(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    bad = tmp_path / "bad"
    bad.mkdir()
    monkeypatch.setattr(
        logging_config,
        "_check_log_dir",
        _fail_once(logging_config._check_log_dir, bad),
    )
    result = logging_config.resolve_log_dir(str(bad))
    assert result == tmp_path / ".mdaa-mcp" / "logs"
    assert "Falling back" in capsys.readouterr().err


def _fail_once(real, bad):
    def check(path):
        if path == bad:
            raise logging_config.LogDirectoryError("nope")
        return real(path)

    return check


@posix_only
def test_log_files_are_0600(tmp_path, monkeypatch):
    from loguru import logger

    monkeypatch.setenv("MDAA_LOG_DIR", str(tmp_path / "logs"))
    logging_config.setup_logging("logtest")
    logger.warning("hello")
    logger.complete()
    for name in ("logtest.log", "logtest-security.log", "server.log"):
        mode = stat.S_IMODE(os.stat(tmp_path / "logs" / name).st_mode)
        assert mode == 0o600, name
    logger.remove()
    import logging

    for h in list(logging.getLogger().handlers):
        logging.getLogger().removeHandler(h)
        h.close()


def test_no_log_dir_means_no_file_logging(monkeypatch):
    monkeypatch.delenv("MDAA_LOG_DIR", raising=False)
    assert logging_config.resolve_log_dir(os.environ.get("MDAA_LOG_DIR")) is None


# ----------------------------------------------------------------


def test_tool_error_is_generic_with_correlation_id_and_logs_detail():
    from loguru import logger

    from app.config_server import _tool_error

    sink = []
    hid = logger.add(lambda m: sink.append(m), level="ERROR")
    try:
        err = _tool_error("Failed.", RuntimeError("/secret/path boom"), "op")
    finally:
        logger.remove(hid)
    assert isinstance(err, ToolError)
    assert "secret" not in str(err) and "boom" not in str(err)
    import re

    ref = re.search(r"\(ref: ([0-9a-f]{12})\)", str(err)).group(1)
    assert any(ref in m and "boom" in m for m in map(str, sink))


def test_error_from_result_does_not_return_message():
    from app.config_server import _error_from_result

    err = _error_from_result({"status": "error", "message": "KeyError at /home/u/x.py"})
    assert "/home" not in str(err) and "ref:" in str(err)
