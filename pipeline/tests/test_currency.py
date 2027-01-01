import pytest

from pipeline.editorial.currency import require_dollar_labels
from pipeline.front_page import numbers


REPORT = "Group sales fell by about $1bn. Australian stores lost $860m and New Zealand stores NZ$90m."


@pytest.mark.parametrize("claim", [
    "Woolworths estimates A$1 billion in lost sales", "US$1bn", "AUD 1 billion",
    "A$860 million", "one billion Australian dollars", "a billion US dollars",
    "NZ$1 billion", "NZ$90 billion", "90 million Australian dollars", "$90 million",
])
def test_currency_belongs_to_the_amount_not_the_story_or_country(claim):
    with pytest.raises(ValueError, match="woolworths:"):
        require_dollar_labels("woolworths", REPORT, claim)


def test_valid_expansions_and_plain_english_articles():
    require_dollar_labels("a", REPORT, "A $1 billion estimate", "a $860 million drop", "NZ$90 million",
                          "90 million New Zealand dollars", "a billion dollars")
    require_dollar_labels("b", "1 billion Australian dollars", "A$1bn", "AUD 1,000 million")
    require_dollar_labels("c", "HK$80.80 a share", "80.8 Hong Kong dollars")
    require_dollar_labels("d", "Design software", "The update adds a CAD model.")


@pytest.mark.parametrize("value", ["$1bn", "A$1 billion", "US$80.50", "NZ$90m", "HK$973.1 million"])
def test_figure_picker_preserves_qualifier_and_scale(value):
    assert numbers([dict(id=1, t=f"Sales fell by {value}.")])[0][0] == value
