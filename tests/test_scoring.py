import pytest

from steam_value.scoring import (
    Review,
    effective_hours,
    engagement_multiplier,
    median_reviewer_hours,
    memorability_multiplier,
    review_score_multiplier,
    value_score,
)


def make_review(text="fine game", voted_up=True, playtime_minutes=600.0):
    return Review(text=text, voted_up=voted_up, playtime_minutes=playtime_minutes)


class TestEffectiveHours:
    def test_zero_and_negative(self):
        assert effective_hours(0) == 0.0
        assert effective_hours(-5) == 0.0

    def test_full_credit_below_25(self):
        assert effective_hours(10) == 10.0
        assert effective_hours(25) == 25.0

    def test_half_credit_25_to_100(self):
        assert effective_hours(50) == pytest.approx(25 + 0.5 * 25)
        assert effective_hours(100) == pytest.approx(25 + 0.5 * 75)  # 62.5

    def test_quarter_credit_beyond_100(self):
        assert effective_hours(200) == pytest.approx(62.5 + 0.25 * 100)

    def test_cap_at_120(self):
        # 62.5 + 0.25 * (h - 100) = 120  =>  h = 330
        assert effective_hours(330) == pytest.approx(120.0)
        assert effective_hours(5000) == 120.0

    def test_monotonic(self):
        samples = [effective_hours(h) for h in range(0, 500, 7)]
        assert samples == sorted(samples)

    def test_max_hours_truncates_before_curve(self):
        # A 250h grind credited as if you stop at 40h: 25 + 0.5 * 15
        assert effective_hours(250, max_hours=40) == pytest.approx(32.5)
        assert effective_hours(250, max_hours=40) == effective_hours(40)

    def test_max_hours_no_effect_on_short_games(self):
        assert effective_hours(10, max_hours=40) == effective_hours(10)

    def test_max_hours_none_is_default(self):
        assert effective_hours(250, max_hours=None) == effective_hours(250)


class TestEngagement:
    def test_empty_reviews_neutral(self):
        assert engagement_multiplier([]) == 1.0

    def test_baseline_is_neutral(self):
        # 70% positive, no engagement phrases, no bounces -> exactly 1.0
        reviews = [make_review(voted_up=i < 7) for i in range(10)]
        assert engagement_multiplier(reviews) == pytest.approx(1.0)

    def test_engagement_phrases_raise_e(self):
        plain = [make_review("it is a game") for _ in range(10)]
        hooked = [make_review("I was hooked, just one more run") for _ in range(10)]
        assert engagement_multiplier(hooked) > engagement_multiplier(plain)

    def test_bounce_rate_lowers_e(self):
        stayed = [make_review(playtime_minutes=600) for _ in range(10)]
        bounced = [make_review(playtime_minutes=30) for _ in range(10)]
        assert engagement_multiplier(bounced) < engagement_multiplier(stayed)

    def test_bounds(self):
        worst = [make_review("bad", voted_up=False, playtime_minutes=5)
                 for _ in range(20)]
        best = [make_review("hooked, couldn't put it down, one more turn")
                for _ in range(20)]
        assert engagement_multiplier(worst) == 0.5
        assert engagement_multiplier(best) <= 3.0


class TestMemorability:
    def test_empty_reviews_neutral(self):
        assert memorability_multiplier([]) == 1.0

    def test_retro_phrases_raise_m(self):
        plain = [make_review("decent shooter") for _ in range(10)]
        retro = [make_review("an absolute masterpiece, still think about it "
                             "months later") for _ in range(10)]
        assert memorability_multiplier(retro) > memorability_multiplier(plain)

    def test_essay_length_raises_m(self):
        one_liners = [make_review("good") for _ in range(10)]
        essays = [make_review("word " * 250) for _ in range(10)]
        assert memorability_multiplier(essays) > memorability_multiplier(one_liners)

    def test_bounds(self):
        slop = [make_review("ok", playtime_minutes=10) for _ in range(10)]
        legend = [make_review("masterpiece, stuck with me years later. "
                              + "word " * 300) for _ in range(10)]
        assert memorability_multiplier(slop) >= 1.0
        assert memorability_multiplier(legend) <= 2.0


class TestReviewScoreMultiplier:
    def test_no_reviews_neutral(self):
        assert review_score_multiplier(0, 0) == 1.0

    def test_eighty_percent_is_neutral(self):
        assert review_score_multiplier(8000, 10000) == pytest.approx(1.0, abs=0.01)

    def test_overwhelmingly_positive_boosts(self):
        assert review_score_multiplier(97000, 100000) == pytest.approx(1.25, abs=0.01)

    def test_mixed_reviews_penalize(self):
        assert review_score_multiplier(5500, 10000) < 0.7

    def test_bounds(self):
        assert review_score_multiplier(100000, 100000) <= 1.3
        assert review_score_multiplier(0, 100000) == 0.6

    def test_small_samples_shrink_toward_neutral(self):
        # 10/10 positive should score well below 97k/100k positive
        small = review_score_multiplier(10, 10)
        large = review_score_multiplier(97000, 100000)
        assert small < large
        assert small > 1.0


class TestMedianReviewerHours:
    def test_empty(self):
        assert median_reviewer_hours([]) == 0.0

    def test_ignores_zero_playtime(self):
        reviews = [make_review(playtime_minutes=0),
                   make_review(playtime_minutes=120)]
        assert median_reviewer_hours(reviews) == pytest.approx(2.0)

    def test_median_in_hours(self):
        reviews = [make_review(playtime_minutes=m) for m in (60, 120, 600)]
        assert median_reviewer_hours(reviews) == pytest.approx(2.0)


class TestValueScore:
    def test_fair_deal_definition(self):
        # 20 ordinary hours (all full-credit) at $20, all multipliers 1 -> 1.0
        assert value_score(20, 1.0, 1.0, 1.0, 20.0) == pytest.approx(1.0)

    def test_half_price_doubles_score(self):
        full = value_score(30, 1.2, 1.1, 1.0, 40.0)
        sale = value_score(30, 1.2, 1.1, 1.0, 20.0)
        assert sale == pytest.approx(2 * full)

    def test_free_game_price_floor(self):
        assert value_score(10, 1.0, 1.0, 1.0, 0.0) == pytest.approx(10 / 0.99)

    def test_max_hours_devalues_long_games(self):
        marathon = value_score(250, 1.0, 1.0, 1.0, 20.0)
        budgeted = value_score(250, 1.0, 1.0, 1.0, 20.0, max_hours=20)
        assert budgeted == pytest.approx(1.0)  # 20 full-credit hours at $20
        assert budgeted < marathon
