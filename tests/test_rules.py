from datetime import date

from migrate import rules


def test_amounts_in_four_formats():
    assert rules.parse_amount("$14.5M") == 14_500_000
    assert rules.parse_amount("6200000") == 6_200_000
    assert rules.parse_amount("9.80 mil") == 9_800_000
    assert rules.parse_amount("$1,200,000") == 1_200_000
    assert rules.parse_amount("see notes") is None


def test_dates_in_three_formats():
    assert rules.parse_date("3/7/2027") == date(2027, 3, 7)
    assert rules.parse_date("2027-03-07") == date(2027, 3, 7)
    assert rules.parse_date("07-Mar-2027") == date(2027, 3, 7)
    assert rules.parse_date("") is None


def test_emails():
    assert rules.valid_email("a.b@example.mil")
    assert not rules.valid_email("a.b at example.mil")
