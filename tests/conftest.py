import shutil
from pathlib import Path

import pytest

from mindrepo.store import Repo

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def repo(tmp_path):
    for d in ("memories", "skills", "prompts"):
        shutil.copytree(ROOT / d, tmp_path / d)
    return Repo(tmp_path)


@pytest.fixture
def empty_repo(tmp_path):
    r = Repo(tmp_path)
    r.init()
    return r
