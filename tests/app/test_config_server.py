# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

import sys
from unittest.mock import MagicMock, patch

import pytest
from fastmcp import FastMCP
from fastmcp.exceptions import ToolError

import app.config_server as config_server
from app.config_server import (
    ServerInitState,
    _require_initialized,
    load_tools,
    run_server,
)
from ingestion.github_sync import GitHubAPIError


class TestRunServerTransportConfig:
    """Test that run_server configures transport modes correctly."""

    @patch("app.config_server.get_repository_location", return_value="/fake/repo")
    @patch("app.config_server.load_or_build_module_index")
    @patch("app.config_server.initialize_schema_manager")
    @patch("app.config_server.load_or_build_capability_mapper")
    @patch("app.config_server.load_or_build_placeholder_mapper")
    @patch("app.config_server.FastMCP")
    def test_http_mode_stateful_sets_stateless_http_false(self, mock_fastmcp_cls, *_):
        """stateless_http=False when --stateful flag is used (for multi-turn interactions)."""
        mock_mcp = MagicMock()
        mock_fastmcp_cls.return_value = mock_mcp

        run_server(mode="http", port=8000, stateful=True)

        run_kwargs = mock_mcp.run.call_args[1]
        assert run_kwargs["stateless_http"] is False

    @patch("app.config_server.get_repository_location", return_value="/fake/repo")
    @patch("app.config_server.load_or_build_module_index")
    @patch("app.config_server.initialize_schema_manager")
    @patch("app.config_server.load_or_build_capability_mapper")
    @patch("app.config_server.load_or_build_placeholder_mapper")
    @patch("app.config_server.FastMCP")
    def test_http_mode_stateless_sets_stateless_http_true(self, mock_fastmcp_cls, *_):
        """stateless_http=True by default (for simple curl testing)."""
        mock_mcp = MagicMock()
        mock_fastmcp_cls.return_value = mock_mcp

        run_server(mode="http", port=8000, stateful=False)

        run_kwargs = mock_mcp.run.call_args[1]
        assert run_kwargs["stateless_http"] is True

    @patch("app.config_server.get_repository_location", return_value="/fake/repo")
    @patch("app.config_server.load_or_build_module_index")
    @patch("app.config_server.initialize_schema_manager")
    @patch("app.config_server.load_or_build_capability_mapper")
    @patch("app.config_server.load_or_build_placeholder_mapper")
    @patch("app.config_server.FastMCP")
    def test_streamable_http_mode_stateful_sets_stateless_http_false(self, mock_fastmcp_cls, *_):
        """stateless_http=False when --stateful flag is used."""
        mock_mcp = MagicMock()
        mock_fastmcp_cls.return_value = mock_mcp

        run_server(mode="streamable-http", port=8000, stateful=True)

        run_kwargs = mock_mcp.run.call_args[1]
        assert run_kwargs["stateless_http"] is False

    @patch("app.config_server.get_repository_location", return_value="/fake/repo")
    @patch("app.config_server.load_or_build_module_index")
    @patch("app.config_server.initialize_schema_manager")
    @patch("app.config_server.load_or_build_capability_mapper")
    @patch("app.config_server.load_or_build_placeholder_mapper")
    @patch("app.config_server.FastMCP")
    def test_stdio_mode_does_not_set_stateless_http(self, mock_fastmcp_cls, *_):
        """stdio mode should not configure stateless_http."""
        mock_mcp = MagicMock()
        mock_fastmcp_cls.return_value = mock_mcp

        run_server(mode="stdio", port=8000, stateful=False)

        run_kwargs = mock_mcp.run.call_args[1]
        assert "stateless_http" not in run_kwargs

    @patch("app.config_server.get_repository_location", return_value="/fake/repo")
    @patch("app.config_server.load_or_build_module_index")
    @patch("app.config_server.initialize_schema_manager")
    @patch("app.config_server.load_or_build_capability_mapper")
    @patch("app.config_server.load_or_build_placeholder_mapper")
    @patch("app.config_server.FastMCP")
    def test_http_mode_runs_with_host_and_port(self, mock_fastmcp_cls, *_):
        mock_mcp = MagicMock()
        mock_fastmcp_cls.return_value = mock_mcp

        run_server(mode="http", port=9090, stateful=False)

        call_kwargs = mock_mcp.run.call_args[1]
        assert call_kwargs["transport"] == "http"
        # Defaults to loopback: no unauthenticated network listener without opt-in.
        assert call_kwargs["host"] == "127.0.0.1"
        assert call_kwargs["port"] == 9090
        assert call_kwargs["stateless_http"] is True
        assert "middleware" in call_kwargs

    @patch("app.config_server.get_repository_location", return_value="/fake/repo")
    @patch("app.config_server.load_or_build_module_index")
    @patch("app.config_server.initialize_schema_manager")
    @patch("app.config_server.load_or_build_capability_mapper")
    @patch("app.config_server.load_or_build_placeholder_mapper")
    @patch("app.config_server.FastMCP")
    def test_streamable_http_mode_runs_with_host_and_port(self, mock_fastmcp_cls, *_):
        mock_mcp = MagicMock()
        mock_fastmcp_cls.return_value = mock_mcp

        run_server(mode="streamable-http", port=8000, stateful=True)

        call_kwargs = mock_mcp.run.call_args[1]
        assert call_kwargs["transport"] == "streamable-http"
        assert call_kwargs["host"] == "127.0.0.1"
        assert call_kwargs["port"] == 8000
        assert call_kwargs["stateless_http"] is False
        assert "middleware" in call_kwargs

    @patch("app.config_server.get_repository_location", return_value="/fake/repo")
    @patch("app.config_server.load_or_build_module_index")
    @patch("app.config_server.initialize_schema_manager")
    @patch("app.config_server.load_or_build_capability_mapper")
    @patch("app.config_server.load_or_build_placeholder_mapper")
    @patch("app.config_server.FastMCP")
    def test_stdio_mode_runs_without_host_and_port(self, mock_fastmcp_cls, *_):
        mock_mcp = MagicMock()
        mock_fastmcp_cls.return_value = mock_mcp

        run_server(mode="stdio", port=8000, stateful=False)

        mock_mcp.run.assert_called_once_with(transport="stdio", show_banner=False)

    def test_supported_modes_excludes_sse(self):
        """SSE transport is deprecated and should not be in SUPPORTED_MODES."""
        from app.utils.utils import SUPPORTED_MODES

        assert "sse" not in SUPPORTED_MODES
        assert "stdio" in SUPPORTED_MODES
        assert "http" in SUPPORTED_MODES
        assert "streamable-http" in SUPPORTED_MODES


class TestRunServerNonLoopbackGate:
    """The server must not expose an unauthenticated non-loopback listener."""

    @patch("app.config_server.get_repository_location", return_value="/fake/repo")
    @patch("app.config_server.load_or_build_module_index")
    @patch("app.config_server.initialize_schema_manager")
    @patch("app.config_server.load_or_build_capability_mapper")
    @patch("app.config_server.load_or_build_placeholder_mapper")
    @patch("app.config_server.FastMCP")
    def test_non_loopback_http_without_opt_in_refuses_to_start(self, mock_fastmcp_cls, *_):
        """Binding 0.0.0.0 without --allow-non-local-http exits before init."""
        mock_mcp = MagicMock()
        mock_fastmcp_cls.return_value = mock_mcp

        with pytest.raises(SystemExit):
            run_server(mode="streamable-http", port=8000, host="0.0.0.0")  # nosec B104

        # Refusal happens before the server ever runs.
        mock_mcp.run.assert_not_called()

    @patch("app.config_server.get_repository_location", return_value="/fake/repo")
    @patch("app.config_server.load_or_build_module_index")
    @patch("app.config_server.initialize_schema_manager")
    @patch("app.config_server.load_or_build_capability_mapper")
    @patch("app.config_server.load_or_build_placeholder_mapper")
    @patch("app.config_server.FastMCP")
    def test_non_loopback_http_with_opt_in_binds(self, mock_fastmcp_cls, *_):
        """--allow-non-local-http permits binding a routable interface (AgentCore)."""
        mock_mcp = MagicMock()
        mock_fastmcp_cls.return_value = mock_mcp

        run_server(
            mode="streamable-http",
            port=8000,
            stateful=True,
            host="0.0.0.0",  # nosec B104
            allow_non_local_http=True,
        )

        call_kwargs = mock_mcp.run.call_args[1]
        assert call_kwargs["host"] == "0.0.0.0"  # nosec B104

    @patch("app.config_server.get_repository_location", return_value="/fake/repo")
    @patch("app.config_server.load_or_build_module_index")
    @patch("app.config_server.initialize_schema_manager")
    @patch("app.config_server.load_or_build_capability_mapper")
    @patch("app.config_server.load_or_build_placeholder_mapper")
    @patch("app.config_server.FastMCP")
    def test_stdio_mode_ignores_non_loopback_host(self, mock_fastmcp_cls, *_):
        """stdio has no listener, so a non-loopback host is irrelevant and allowed."""
        mock_mcp = MagicMock()
        mock_fastmcp_cls.return_value = mock_mcp

        run_server(mode="stdio", port=8000, host="0.0.0.0")  # nosec B104

        mock_mcp.run.assert_called_once_with(transport="stdio", show_banner=False)


class TestMainEnvDrivenBind:
    """main() sources the non-loopback opt-in from env (deployment), not baked CLI flags.

    The container CMD carries no --host/--allow-non-local-http, so the exact image
    binds loopback by default anywhere; only a deployment that sets the env opts in.
    """

    @patch("app.config_server.run_server")
    def test_defaults_to_loopback_without_env(self, mock_run, monkeypatch):
        monkeypatch.delenv("MDAA_HTTP_HOST", raising=False)
        monkeypatch.delenv("MDAA_ALLOW_NON_LOCAL_HTTP", raising=False)
        monkeypatch.setattr(
            sys, "argv", ["prog", "--mode", "streamable-http", "--port", "8000", "--stateful"]
        )
        config_server.main()
        kw = mock_run.call_args.kwargs
        assert kw["host"] == "127.0.0.1"
        assert kw["allow_non_local_http"] is False

    @patch("app.config_server.run_server")
    def test_env_opts_into_non_loopback_bind(self, mock_run, monkeypatch):
        monkeypatch.setenv("MDAA_HTTP_HOST", "0.0.0.0")  # nosec B104
        monkeypatch.setenv("MDAA_ALLOW_NON_LOCAL_HTTP", "true")
        monkeypatch.setattr(
            sys, "argv", ["prog", "--mode", "streamable-http", "--port", "8000", "--stateful"]
        )
        config_server.main()
        kw = mock_run.call_args.kwargs
        assert kw["host"] == "0.0.0.0"  # nosec B104
        assert kw["allow_non_local_http"] is True


class TestServerInitState:
    """The queryable server-state that records startup outcome."""

    def test_all_ok_is_not_degraded(self):
        state = ServerInitState(
            repo_location_ok=True,
            module_index_ok=True,
            schema_manager_ok=True,
            capability_mapper_ok=True,
            placeholder_mapper_ok=True,
        )
        assert state.degraded is False
        assert state.as_dict()["degraded"] is False
        assert state.as_dict()["reasons"] == []

    def test_default_state_is_degraded(self):
        state = ServerInitState()
        assert state.degraded is True

    def test_any_missing_subsystem_is_degraded(self):
        state = ServerInitState(
            repo_location_ok=True,
            module_index_ok=True,
            schema_manager_ok=False,  # schemas failed
            capability_mapper_ok=True,
            placeholder_mapper_ok=True,
        )
        assert state.degraded is True

    def test_as_dict_shape(self):
        state = ServerInitState(repo_location_ok=True, reasons=["boom"])
        d = state.as_dict()
        assert set(d) == {
            "degraded",
            "repo_location_ok",
            "module_index_ok",
            "schema_manager_ok",
            "capability_mapper_ok",
            "placeholder_mapper_ok",
            "reasons",
        }
        assert d["reasons"] == ["boom"]


class TestRequireInitializedGuard:
    """The guard helper the KB-dependent tools call first."""

    def teardown_method(self):
        # Restore a clean healthy state for other tests.
        config_server._INIT_STATE = ServerInitState()

    def test_raises_toolerror_when_degraded(self):
        config_server._INIT_STATE = ServerInitState(reasons=["schemas not loaded"])
        with pytest.raises(ToolError) as exc:
            _require_initialized()
        msg = str(exc.value)
        assert "not fully initialized" in msg
        assert "schemas not loaded" in msg

    def test_passes_when_healthy(self):
        config_server._INIT_STATE = ServerInitState(
            repo_location_ok=True,
            module_index_ok=True,
            schema_manager_ok=True,
            capability_mapper_ok=True,
            placeholder_mapper_ok=True,
        )
        # Should not raise.
        _require_initialized()

    def test_default_reason_when_degraded_without_reasons(self):
        config_server._INIT_STATE = ServerInitState(repo_location_ok=True)
        with pytest.raises(ToolError) as exc:
            _require_initialized()
        assert "unknown initialization failure" in str(exc.value)


class TestRunServerDegradedTracking:
    """run_server must record init failures instead of silently limping."""

    @patch("app.config_server.get_repository_location", side_effect=GitHubAPIError("no network"))
    @patch("app.config_server.FastMCP")
    def test_github_failure_records_degraded_but_still_starts(self, mock_fastmcp_cls, _):
        mock_mcp = MagicMock()
        mock_fastmcp_cls.return_value = mock_mcp

        run_server(mode="stdio", port=8000)

        # Server still started (handshake preserved).
        mock_mcp.run.assert_called_once()
        assert config_server._REPO_LOCATION is None
        state = config_server._INIT_STATE
        assert state.degraded is True
        assert state.repo_location_ok is False
        assert any("repository unavailable" in r for r in state.reasons)

    @patch("app.config_server.get_repository_location", return_value="/fake/repo")
    @patch(
        "app.config_server.load_or_build_module_index",
        side_effect=RuntimeError("index build boom"),
    )
    @patch("app.config_server.initialize_schema_manager")
    @patch("app.config_server.load_or_build_capability_mapper")
    @patch("app.config_server.load_or_build_placeholder_mapper")
    @patch("app.config_server.FastMCP")
    def test_kb_failure_records_degraded_but_still_starts(self, mock_fastmcp_cls, *_):
        mock_mcp = MagicMock()
        mock_fastmcp_cls.return_value = mock_mcp

        run_server(mode="stdio", port=8000)

        mock_mcp.run.assert_called_once()
        state = config_server._INIT_STATE
        assert state.repo_location_ok is True
        assert state.module_index_ok is False
        assert state.degraded is True
        assert any("knowledge base initialization failed" in r for r in state.reasons)

    @patch("app.config_server.get_repository_location", return_value="/fake/repo")
    @patch("app.config_server.load_or_build_module_index")
    @patch("app.config_server.initialize_schema_manager")
    @patch("app.config_server.load_or_build_capability_mapper")
    @patch("app.config_server.load_or_build_placeholder_mapper")
    @patch("app.config_server.FastMCP")
    def test_healthy_start_records_all_ok(self, mock_fastmcp_cls, *_):
        mock_mcp = MagicMock()
        mock_fastmcp_cls.return_value = mock_mcp

        run_server(mode="stdio", port=8000)

        state = config_server._INIT_STATE
        assert state.degraded is False
        assert state.repo_location_ok
        assert state.module_index_ok
        assert state.schema_manager_ok
        assert state.capability_mapper_ok
        assert state.placeholder_mapper_ok
        assert state.reasons == []


class TestGuardedToolBehavior:
    """A KB-dependent tool returns a clean ToolError (not a generic crash)
    when the server is degraded, and reports state via server_status_tool."""

    def teardown_method(self):
        config_server._INIT_STATE = ServerInitState()

    async def _get_tool(self, name):
        mcp = FastMCP(name="test")
        load_tools(mcp)
        return await mcp.get_tool(name)

    @pytest.mark.asyncio
    async def test_guarded_tool_raises_clean_toolerror_when_degraded(self):
        config_server._INIT_STATE = ServerInitState(reasons=["repository unavailable"])
        tool = await self._get_tool("list_modules_tool")
        with pytest.raises(ToolError) as exc:
            await tool.fn(capability="")
        assert "not fully initialized" in str(exc.value)
        assert "repository unavailable" in str(exc.value)

    @pytest.mark.asyncio
    async def test_server_status_tool_reports_state(self):
        config_server._INIT_STATE = ServerInitState(
            repo_location_ok=True, reasons=["schemas not loaded"]
        )
        tool = await self._get_tool("server_status_tool")
        report = await tool.fn()
        assert report["degraded"] is True
        assert report["repo_location_ok"] is True
        assert report["schema_manager_ok"] is False
        assert report["reasons"] == ["schemas not loaded"]

    @pytest.mark.asyncio
    async def test_guarded_tool_proceeds_when_healthy(self):
        config_server._INIT_STATE = ServerInitState(
            repo_location_ok=True,
            module_index_ok=True,
            schema_manager_ok=True,
            capability_mapper_ok=True,
            placeholder_mapper_ok=True,
        )
        tool = await self._get_tool("list_modules_tool")
        with patch(
            "app.config_server.list_modules_fn",
            return_value={"status": "ok", "modules": []},
        ) as mock_list:
            result = await tool.fn(capability="")
        mock_list.assert_called_once()
        assert result["status"] == "ok"
