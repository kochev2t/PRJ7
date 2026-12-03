import pytest

from vk_bot.db import Database
from vk_bot.repository import Repository
from vk_bot.seed import seed_database


@pytest.mark.asyncio
async def test_seed_is_idempotent(tmp_path):
    root = __import__("pathlib").Path(__file__).parents[1]
    db = Database(tmp_path / "test.db", root / "db" / "schema.sql")
    await seed_database(db, root / "data" / "menu.json")
    await seed_database(db, root / "data" / "menu.json")
    repo = Repository(db)
    assert await repo.count_categories() == 5
    assert len(await repo.categories()) == 5
    product = (await repo.product_summaries(1))[0]
    assert product.min_price_rub > 0
