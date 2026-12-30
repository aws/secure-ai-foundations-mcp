# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""Tests for log-injection hardening in app.utils.logging_config."""

import logging

from loguru import logger

from app.utils.logging_config import (
    _escape_control_chars,
    _StdlibRedactionFilter,
    configure_mdaa_logging,
)


class TestControlCharacterEscaping:
    """Verify embedded CR/LF cannot forge a fake separate log line (CWE-117)."""

    def test_escape_control_chars_handles_newline_and_cr(self):
        text = "line one\nFAKE_LOG_LINE: auth_failure\r\nline two"
        escaped = _escape_control_chars(text)
        assert "\n" not in escaped
        assert "\r" not in escaped
        assert "\\n" in escaped
        assert "\\r" in escaped
        assert "FAKE_LOG_LINE: auth_failure" in escaped

    def test_file_sink_writes_one_physical_line_per_call(self, tmp_path, monkeypatch):
        monkeypatch.setenv("MDAA_LOG_DIR", str(tmp_path))
        monkeypatch.setenv("MDAA_LOG_LEVEL", "INFO")
        try:
            configure_mdaa_logging("test-component")
            injected = "normal message\nFAKE: WARNING | forged.module:x:1 | injected line"
            logger.info(injected)
        finally:
            logger.remove()

        log_file = tmp_path / "test-component.log"
        content = log_file.read_text()
        lines = [line for line in content.splitlines() if line]
        # Exactly one physical line was written for this single log call.
        assert len(lines) == 1
        assert "\\n" in lines[0]
        assert "FAKE: WARNING" in lines[0]

    def test_stdlib_redaction_filter_escapes_embedded_newline(self):
        record = logging.LogRecord(
            name="test",
            level=logging.INFO,
            pathname=__file__,
            lineno=1,
            msg="first line\nFAKE: forged second line",
            args=None,
            exc_info=None,
        )
        assert _StdlibRedactionFilter().filter(record) is True
        assert "\n" not in record.msg
        assert "\\n" in record.msg
        assert "FAKE: forged second line" in record.msg
