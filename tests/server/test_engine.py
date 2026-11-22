"""Part 5: engine - hand evaluation (--debug-eval-hand) and seeded shuffling (--debug-print-deck)."""
import pytest

RANKS = "23456789TJQKA"
SUITS = "SHDC"


@pytest.fixture
def score(run_server):
    """Returns (score, category name) of the comma separated cards."""

    def evaluate(cards):
        r = run_server("--debug-eval-hand", cards)
        assert r.returncode == 0, r.stderr
        value, name = r.stdout.strip().split(" ", 1)
        return int(value), name

    return evaluate


@pytest.mark.parametrize("cards, category", [
    ("AS,KS,QS,JS,TS", "straight flush"),   # royal flush
    ("5H,4H,3H,2H,AH", "straight flush"),   # wheel
    ("9C,9D,9H,9S,2D", "four of a kind"),
    ("3C,3D,3H,KS,KD", "full house"),
    ("2H,7H,9H,JH,KH", "flush"),
    ("9C,TD,JH,QS,KD", "straight"),
    ("AC,2D,3H,4S,5D", "straight"),         # wheel, the ace is low
    ("QC,KD,AH,2S,3D", "high card"),        # no wrap-around straight
    ("7C,7D,7H,KS,2D", "three of a kind"),
    ("KC,KD,7H,7S,AD", "two pair"),
    ("AC,AD,7H,4S,2D", "pair"),
    ("AC,QD,7H,4S,2D", "high card"),
])
def test_category(score, cards, category):
    assert score(cards)[1] == category


@pytest.mark.parametrize("better, worse", [
    ("AC,AD,KH,4S,2D", "AH,AS,QH,4C,2C"),   # pair, kicker decides
    ("KC,KD,7H,7S,AD", "KH,KS,7C,7D,QC"),   # two pair, kicker decides
    ("KC,KD,3H,3S,2D", "KH,KS,2C,2H,AC"),   # two pair, the second pair before the kicker
    ("4C,4D,4H,2S,2D", "3C,3D,3H,AS,AD"),   # full house, the three cards decide
    ("AH,JH,9H,5H,3H", "AD,JD,9D,5D,2D"),   # flush, the last card decides
    ("2C,3D,4H,5S,6D", "AC,2D,3H,4S,5D"),   # 6-high straight beats the wheel
    ("2H,3H,4H,5H,6H", "AS,2S,3S,4S,5S"),   # also for a straight flush
    ("AS,KS,QS,JS,TS", "AC,AD,AH,AS,KD"),   # straight flush beats four of a kind
    ("2C,2D,3H,4S,5D", "AC,KD,QH,JS,9D"),   # any pair beats a high card
])
def test_better_hand_has_higher_score(score, better, worse):
    assert score(better)[0] > score(worse)[0]


@pytest.mark.parametrize("a, b", [
    ("AC,KD,QH,JS,9D", "AD,KC,QS,JH,9C"),                     # suits do not matter
    ("2C,3D,AS,KS,QS,JS,TS", "4H,5H,AS,KS,QS,JS,TS"),         # the board plays
    ("AC,AD,AH,KC,KD,KH,QS", "AS,AD,AH,KS,KD,2C,3C"),         # two threes -> AAA KK
    ("AC,AD,KC,KD,QC,QD,2S", "AH,AS,KH,KS,QH,3C,4C"),         # three pairs -> AA KK Q
])
def test_equal_hands_tie(score, a, b):
    assert score(a)[0] == score(b)[0]


@pytest.mark.parametrize("cards, category", [
    ("9S,TS,JD,QS,KS,2S,8H", "flush"),                        # flush beats the straight
    ("4C,5D,6H,7S,8D,9C,2H", "straight"),
    ("AS,KS,QS,JS,TS,AC,AD", "straight flush"),               # beats three aces
    ("2C,2D,2H,2S,AC,AD,AH", "four of a kind"),               # beats the full house
])
def test_best_five_of_seven(score, cards, category):
    assert score(cards)[1] == category


def test_highest_straight_of_six_in_a_row(score):
    assert score("4C,5D,6H,7S,8D,9C,2H")[0] > score("4C,5D,6H,7S,8D,2C,2H")[0]


@pytest.mark.parametrize("cards", [
    "AS,KS,QS,JS",                  # too few
    "AS,KS,QS,JS,TS,9S,8S,7S",      # too many
    "AS,AS,QS,JS,TS",               # duplicate
    "1S,KS,QS,JS,TS",               # unknown rank
    "AX,KS,QS,JS,TS",               # unknown suit
    "as,KS,QS,JS,TS",               # lower case
    "AS,,KS,QS,JS",                 # empty card
    "AS;KS;QS;JS;TS",               # wrong separator
])
def test_invalid_cards_fail(run_server, cards):
    r = run_server("--debug-eval-hand", cards)
    assert r.returncode != 0
    assert "[ERROR]" in r.stderr


def deck(run_server, *args):
    r = run_server("--debug-print-deck", *args)
    assert r.returncode == 0, r.stderr
    return r.stdout.strip().split(",")


def test_deck_has_all_cards(run_server):
    cards = deck(run_server, "--seed", "7")
    assert sorted(cards) == sorted(r + s for r in RANKS for s in SUITS)


def test_same_seed_same_deck(run_server):
    assert deck(run_server, "--seed", "7") == deck(run_server, "--seed", "7")
    assert deck(run_server, "--seed", "7") != deck(run_server, "--seed", "8")


def test_without_seed_decks_differ(run_server):
    assert deck(run_server) != deck(run_server)
