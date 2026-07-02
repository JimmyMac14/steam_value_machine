import pytest

from steam_value.taste import (
    fit_taste_weights,
    predict_rating,
    taste_multiplier,
)


def game(name, rating, tags):
    return {"appid": hash(name) % 10**6, "name": name, "rating": rating,
            "tags": tags}


ROGUELIKE_LOVER = [
    game("Slay the Spire", 9, ["Roguelike", "Deckbuilder", "Strategy"]),
    game("Hades", 9, ["Roguelike", "Action", "Indie"]),
    game("Dead Cells", 8, ["Roguelike", "Action", "Platformer"]),
    game("FIFA 23", 2, ["Sports", "Football", "Multiplayer"]),
    game("NBA 2K23", 1, ["Sports", "Basketball", "Multiplayer"]),
    game("Rocket League", 3, ["Sports", "Multiplayer", "Racing"]),
]


class TestFit:
    def test_empty_ratings_neutral(self):
        w = fit_taste_weights([])
        assert w["intercept"] == 5.0
        assert w["tags"] == {}

    def test_rare_tags_dropped(self):
        w = fit_taste_weights(ROGUELIKE_LOVER)
        # Appears once each -> not features
        assert "Deckbuilder" not in w["tags"]
        assert "Basketball" not in w["tags"]
        # Appears in >= 2 rated games -> kept
        assert "Roguelike" in w["tags"]
        assert "Sports" in w["tags"]

    def test_learns_preference_direction(self):
        w = fit_taste_weights(ROGUELIKE_LOVER)
        assert w["tags"]["Roguelike"] > 0
        assert w["tags"]["Sports"] < 0

    def test_prediction_separates_genres(self):
        w = fit_taste_weights(ROGUELIKE_LOVER)
        rogue = predict_rating(["Roguelike", "Action"], w)
        sports = predict_rating(["Sports", "Multiplayer"], w)
        assert rogue > 6
        assert sports < 4

    def test_stronger_regularization_shrinks_weights(self):
        loose = fit_taste_weights(ROGUELIKE_LOVER, lam=0.1)
        tight = fit_taste_weights(ROGUELIKE_LOVER, lam=100.0)
        assert abs(tight["tags"]["Roguelike"]) < abs(loose["tags"]["Roguelike"])

    def test_single_game_does_not_crash(self):
        w = fit_taste_weights([game("Hades", 9, ["Roguelike", "Action"])])
        assert w["tags"] == {}  # no tag appears twice
        assert w["intercept"] == pytest.approx(9.0)


class TestTasteMultiplier:
    def test_no_weights_neutral(self):
        assert taste_multiplier(["Roguelike"], None) == 1.0

    def test_bounds(self):
        w = {"intercept": 5.0, "tags": {"Roguelike": 50.0, "Sports": -50.0}}
        assert taste_multiplier(["Roguelike"], w) == 2.0
        assert taste_multiplier(["Sports"], w) == 0.4

    def test_unknown_tags_use_intercept(self):
        w = fit_taste_weights(ROGUELIKE_LOVER)
        t = taste_multiplier(["Farming Sim", "Cozy"], w)
        assert t == pytest.approx(
            max(0.4, min(2.0, w["intercept"] / 5.0)))
