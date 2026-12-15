import pytest
from sqlalchemy import text

from src.common import engine


@pytest.fixture(scope="session")
def db():
    """Postgres warehouse built by `python -m src.pipeline`; tests that need it skip when it is down."""
    try:
        eng = engine()
        with eng.connect() as c:
            c.execute(text("select 1 from dw.fact_orders limit 1"))
        return eng
    except Exception as e:  # noqa: BLE001
        pytest.skip(f"warehouse not available: {e}")


def scalar(eng, sql):
    with eng.connect() as c:
        return c.execute(text(sql)).scalar()
