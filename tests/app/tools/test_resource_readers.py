# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

import os
import time

import pytest

from app.tools.resource_readers import create_subfolder_safe, find_cdk_application_path


class TestCreateSubfolderSafeP:
    def test_create_first_subfolder(self, tmp_path, monkeypatch):
        """Test that a subfolder is created with the correct name."""
        # Allowlist the tmp dir so it passes resolve_within_base containment.
        monkeypatch.setenv("MDAA_OUTPUT_DIR", str(tmp_path))
        parent_folder = str(tmp_path)
        result = create_subfolder_safe(parent_folder)
        assert os.path.exists(result)
        # Check the folder name matches the timestamp pattern
        folder_name = os.path.basename(result)
        assert len(folder_name) >= 13  # YYYYMMDD-HHMM is 13 chars
        assert folder_name.count("-") == 1

    def test_rejects_parent_outside_allowed_dirs(self, tmp_path, monkeypatch):
        """Containment (CWE-22): a parent_folder outside the allowed dirs is refused."""
        monkeypatch.setenv("MDAA_OUTPUT_DIR", str(tmp_path / "allowed"))
        monkeypatch.delenv("MDAA_ALLOWED_CONFIG_DIRS", raising=False)
        with pytest.raises(ValueError):
            create_subfolder_safe(str(tmp_path / "evil-outside-base"))

    def test_create_subfolder_with_existing_name(self, tmp_path, monkeypatch):
        """Test that a counter is appended if the timestamp name exists."""
        monkeypatch.setenv("MDAA_OUTPUT_DIR", str(tmp_path))
        parent_folder = str(tmp_path)
        # Mock the time.strftime to ensure a known timestamp
        timestamp = "20230101-1200"
        original_strftime = time.strftime
        time.strftime = lambda fmt: timestamp

        try:
            # Create first folder
            path1 = create_subfolder_safe(parent_folder)
            assert os.path.exists(path1)
            # Try to create another with same timestamp
            path2 = create_subfolder_safe(parent_folder)
            assert os.path.exists(path2)
            assert path1 != path2
            # Check counter is appended
            folder_name = os.path.basename(path2)
            assert "_1" in folder_name or "_2" in folder_name
        finally:
            time.strftime = original_strftime

    def test_create_multiple_subfolders(self, tmp_path, monkeypatch):
        """Test multiple folders are created with unique names."""
        monkeypatch.setenv("MDAA_OUTPUT_DIR", str(tmp_path))
        parent_folder = str(tmp_path)
        paths = []
        for _ in range(3):
            paths.append(create_subfolder_safe(parent_folder))
            assert os.path.exists(paths[-1])
        # All paths are unique
        assert len(paths) == len(set(paths))


class TestFindCDKApplicationPath:
    def test_find_cdk_application_path(self, mocker):
        # Arrange
        mocker.patch(
            "os.walk",
            return_value=[
                ("/repo/project1", ["node_modules"], ["package.json"]),
                ("/repo/project2", [], ["package.json"]),
                ("/repo/random_folder", [], ["otherfile.json"]),
            ],
        )

        # Mock open and json.load
        def mock_open_func(file_path, *args, **kwargs):
            if file_path.endswith("package.json"):
                parent_dir = os.path.basename(os.path.dirname(file_path))
                package_data = f'{{"name": "{parent_dir}"}}'
                return mocker.mock_open(read_data=package_data)(file_path, *args, **kwargs)
            raise FileNotFoundError

        mocker.patch("builtins.open", mock_open_func)
        # Act
        result = find_cdk_application_path("/repo", "project2")
        # Assert
        assert result == "/repo/project2"

    def test_find_cdk_application_path_with_invalid_json(self, mocker):
        # Arrange
        mocker.patch(
            "os.walk",
            return_value=[
                ("/repo/project_bad_json", [], ["package.json"]),
            ],
        )
        # Mock open to return invalid JSON
        mocker.patch("builtins.open", mocker.mock_open(read_data="not a json"))
        # Act
        result = find_cdk_application_path("/repo", "project_bad_json")
        # Assert
        assert result is None  # Should skip the bad JSON and return None

    @pytest.mark.parametrize("bad_module_path", ["../../etc", "a/../../b", "/etc/passwd"])
    def test_rejects_traversal_module_path(self, bad_module_path):
        """Containment (CWE-22): absolute or '..' module_path is refused."""
        with pytest.raises(ValueError):
            find_cdk_application_path("/repo", bad_module_path)
