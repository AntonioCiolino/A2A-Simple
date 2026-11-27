"""grocery_price: fake price table. Unit tests, then the A2A contract."""
import pytest
from src.agents import Rejected
from src.agents.internal.grocery_price import agent as grocery_price  # the module, to reach its tables and helpers
from src.agents.testkit import check_contract, run


@pytest.mark.parametrize("item", list(grocery_price.PRICES))
def test_every_item_has_a_price(item):
    assert run(grocery_price, f"price of {item}") == f"{item} costs ${grocery_price.PRICES[item]:.2f}"


def test_case_and_phrasing_do_not_matter():
    assert run(grocery_price, "HOW MUCH IS A LOAF OF BREAD?") == "bread costs $2.50"


def test_unknown_item_is_rejected_and_lists_what_it_knows():
    with pytest.raises(Rejected) as e:
        run(grocery_price, "price of unobtainium")
    assert all(item in str(e.value) for item in grocery_price.PRICES)


async def test_a2a_contract(db_path):
    r = await check_contract(grocery_price, db_path, "price of milk")
    assert r["text"] == "milk costs $1.20"


async def test_a2a_unknown_item_is_rejected(db_path):
    await check_contract(grocery_price, db_path, "price of gold", "rejected")
