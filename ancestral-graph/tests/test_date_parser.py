"""Tests for ancestral_graph.date_parser — date normalization."""

from ancestral_graph.date_parser import parse_date


class TestFullDates:
    """'3 June 1911' -> ('1911-06-03', '3 June 1911')"""

    def test_day_month_year(self):
        assert parse_date("3 June 1911") == ("1911-06-03", "3 June 1911")

    def test_day_month_year_padded(self):
        assert parse_date("15 November 1978") == ("1978-11-15", "15 November 1978")

    def test_day_abbreviated_month_year(self):
        assert parse_date("12 Sep 1845") == ("1845-09-12", "12 Sep 1845")

    def test_day_jan(self):
        assert parse_date("1 Jan 1800") == ("1800-01-01", "1 Jan 1800")

    def test_day_feb(self):
        assert parse_date("28 Feb 1900") == ("1900-02-28", "28 Feb 1900")

    def test_day_mar(self):
        assert parse_date("5 Mar 1855") == ("1855-03-05", "5 Mar 1855")

    def test_day_apr(self):
        assert parse_date("10 Apr 1920") == ("1920-04-10", "10 Apr 1920")

    def test_day_jul(self):
        assert parse_date("4 Jul 1776") == ("1776-07-04", "4 Jul 1776")

    def test_day_aug(self):
        assert parse_date("19 Aug 1862") == ("1862-08-19", "19 Aug 1862")

    def test_day_oct(self):
        assert parse_date("31 Oct 1890") == ("1890-10-31", "31 Oct 1890")

    def test_day_nov(self):
        assert parse_date("11 Nov 1918") == ("1918-11-11", "11 Nov 1918")

    def test_day_dec(self):
        assert parse_date("25 Dec 1870") == ("1870-12-25", "25 Dec 1870")


class TestYearOnly:
    """'1818' -> ('1818', '1818')"""

    def test_four_digit_year(self):
        assert parse_date("1818") == ("1818", "1818")

    def test_another_year(self):
        assert parse_date("1650") == ("1650", "1650")


class TestApproximate:
    """'abt 1790' -> ('abt 1790', 'abt 1790')"""

    def test_abt_lowercase(self):
        assert parse_date("abt 1790") == ("abt 1790", "abt 1790")

    def test_abt_capitalized(self):
        assert parse_date("Abt 1790") == ("abt 1790", "Abt 1790")

    def test_about(self):
        assert parse_date("about 1790") == ("abt 1790", "about 1790")

    def test_circa(self):
        assert parse_date("circa 1790") == ("abt 1790", "circa 1790")

    def test_abt_with_full_date(self):
        # Some records have "abt 3 June 1911"
        result = parse_date("abt 3 June 1911")
        assert result[0] == "abt 1911-06-03"
        assert result[1] == "abt 3 June 1911"


class TestMonthYear:
    """'February 1880' -> ('1880-02', 'February 1880')"""

    def test_full_month_year(self):
        assert parse_date("February 1880") == ("1880-02", "February 1880")

    def test_abbreviated_month_year(self):
        assert parse_date("Sep 1845") == ("1845-09", "Sep 1845")

    def test_january_year(self):
        assert parse_date("January 1750") == ("1750-01", "January 1750")

    def test_december_year(self):
        assert parse_date("December 1899") == ("1899-12", "December 1899")


class TestLiving:
    """'Living' -> (None, 'Living')"""

    def test_living(self):
        assert parse_date("Living") == (None, "Living")

    def test_living_lowercase(self):
        assert parse_date("living") == (None, "living")


class TestEdgeCases:
    def test_empty_string(self):
        assert parse_date("") == (None, "")

    def test_none(self):
        assert parse_date(None) == (None, None)

    def test_whitespace_stripped(self):
        assert parse_date("  1818  ") == ("1818", "1818")

    def test_unknown(self):
        assert parse_date("Unknown") == (None, "Unknown")

    def test_before_year(self):
        assert parse_date("bef 1800") == ("bef 1800", "bef 1800")

    def test_after_year(self):
        assert parse_date("aft 1800") == ("aft 1800", "aft 1800")


class TestGedcomDateForms:
    """GEDCOM 5.5.1 date formats: ranges, EST, CAL."""

    def test_bet_and_years(self):
        assert parse_date("BET 1840 AND 1850") == (
            "bet 1840 and 1850",
            "BET 1840 AND 1850",
        )

    def test_between_full_dates(self):
        assert parse_date("BET 1 JAN 1874 AND 16 JAN 1874") == (
            "bet 1874-01-01 and 1874-01-16",
            "BET 1 JAN 1874 AND 16 JAN 1874",
        )

    def test_from_to_years(self):
        assert parse_date("FROM 1522 TO 1534") == (
            "from 1522 to 1534",
            "FROM 1522 TO 1534",
        )

    def test_from_to_full_dates(self):
        assert parse_date("FROM 3 Mar 1800 TO 15 Jun 1850") == (
            "from 1800-03-03 to 1850-06-15",
            "FROM 3 Mar 1800 TO 15 Jun 1850",
        )

    def test_est_year(self):
        assert parse_date("EST 1790") == ("est 1790", "EST 1790")

    def test_cal_year(self):
        assert parse_date("CAL 1800") == ("cal 1800", "CAL 1800")

    def test_gedcom_abt_full_date(self):
        assert parse_date("ABT 15 JAN 1923") == (
            "abt 1923-01-15",
            "ABT 15 JAN 1923",
        )


class TestInvalidDates:
    """Invalid calendar dates should return None normalized."""

    def test_day_32(self):
        assert parse_date("32 Jun 1900") == (None, "32 Jun 1900")

    def test_day_0(self):
        assert parse_date("0 Jan 1800") == (None, "0 Jan 1800")

    def test_feb_30(self):
        assert parse_date("30 Feb 1900") == (None, "30 Feb 1900")

    def test_feb_29_non_leap(self):
        assert parse_date("29 Feb 1900") == (None, "29 Feb 1900")

    def test_feb_29_leap_year(self):
        assert parse_date("29 Feb 2000") == ("2000-02-29", "29 Feb 2000")

    def test_apr_31(self):
        assert parse_date("31 Apr 1850") == (None, "31 Apr 1850")

    def test_invalid_day_with_prefix(self):
        assert parse_date("ABT 32 JAN 1800") == (None, "ABT 32 JAN 1800")

    def test_invalid_day_in_bet_range(self):
        assert parse_date("BET 30 FEB 1800 AND 1810") == (
            None,
            "BET 30 FEB 1800 AND 1810",
        )

    def test_invalid_day_in_from_range(self):
        assert parse_date("FROM 31 Apr 1800 TO 1810") == (
            None,
            "FROM 31 Apr 1800 TO 1810",
        )
