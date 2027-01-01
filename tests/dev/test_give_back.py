""""Give back" means repay, but only for money."""
import pytest

from app.clauses import find_clauses
from app.models import Document


@pytest.mark.parametrize("text, found", [
    ("If you resign within 12 months, you will have to give back the joining bonus.", True),
    ("If you leave within one year, you must give the joining bonus back.", True),
    ("The training cost must be given back if you leave before 18 months.", True),
    ("You must give back your laptop and ID card when you resign.", False),
    ("You will not have to give back the joining bonus if you leave.", False),
    ("The company will give back the deposit amount when you leave.", False),
])
def test_give_back(text, found):
    hits = find_clauses(Document(pages=[text], tables=[]))
    assert any(hit.type == "bond" for hit in hits) is found
