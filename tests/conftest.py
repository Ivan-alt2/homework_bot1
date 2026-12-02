import os
import pytest
from pathlib import Path

project_root = Path(__file__).parent.parent
homework_file = project_root / "homework.py"

assert homework_file.exists(), (
    "В директории не найден файл homework.py"
)
