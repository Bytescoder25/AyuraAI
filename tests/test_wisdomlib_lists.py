"""WisdomLib: items of a numbered list are not verses."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scrapers"))

from charaka_scraper.spiders.wisdomlib_spider import _continues_a_list  # noqa: E402


def test_list_item_31_continues_the_list():
    previous = "Now the forty Pitta disorders. They are: 1. Heating, 2. Scorching ... 29. Jaundice, 30. Bitter taste."
    assert _continues_a_list("31", "Metallic taste, 32 Fetor Oris, 33 polydypsia, 34. Acoria", previous)


def test_list_starting_at_one_after_an_intro():
    assert _continues_a_list("1", "Inappetence, 2. Torpor 3. Hypersomnia 4. Stiffness",
                             "Now we shall relate the twenty disorders of Kapha:-")


def test_recipe_quantities_are_not_a_list():
    assert not _continues_a_list("12", "Take 13 tolas of ghee and 14 tolas of honey.",
                                 "Boil the herbs in milk until thick.")
