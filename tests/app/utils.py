# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

from pathlib import Path
from unittest.mock import MagicMock


def create_mockpath(file_name: str):
    ts_file = MagicMock(spec=Path)
    ts_file.is_file.return_value = True
    ts_file.suffix = f".{'.'.join(file_name.split('.')[-1:])}"
    ts_file.name = file_name
    ts_file.read_text.return_value = "content"
    return ts_file
