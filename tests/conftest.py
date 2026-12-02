import pytest


@pytest.fixture(autouse=True)
def isolated_data(tmp_path, monkeypatch):
    """Every test writes to a throwaway data dir — never the real data/."""
    monkeypatch.setenv("LIFEASSIST_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("LIFEASSIST_NO_DOTENV", "1")          # never load the owner's real .env
    monkeypatch.setenv("LIFEASSIST_SECRETS_DIR", str(tmp_path / "secrets"))
    monkeypatch.setenv("LIFEASSIST_TZ", "America/Boise")
    monkeypatch.delenv("PLANNER_WORKBOOK", raising=False)
    yield tmp_path / "data"
