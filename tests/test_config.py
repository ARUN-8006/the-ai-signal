import pytest

from ai_signal.config import Settings


@pytest.mark.parametrize(
    "field,value",
    [
        ("max_concurrency", 0),
        ("max_concurrency", -1),
        ("max_concurrency", True),
        ("timeout_seconds", 0),
        ("timeout_seconds", -1),
        ("timeout_seconds", True),
    ],
)
def test_settings_reject_non_positive_integer_limits(field, value):
    with pytest.raises(ValueError, match=field):
        Settings(**{field: value})


@pytest.mark.parametrize(
    "value",
    [-0.1, float("nan"), float("inf"), float("-inf"), True],
)
def test_settings_reject_invalid_crawler_interval(value):
    with pytest.raises(ValueError, match="crawler_min_interval"):
        Settings(crawler_min_interval=value)


def test_settings_accept_zero_crawler_interval():
    settings = Settings(crawler_min_interval=0)

    assert settings.crawler_min_interval == 0


def test_settings_accept_valid_positive_limits():
    settings = Settings(max_concurrency=4, timeout_seconds=15)

    assert settings.max_concurrency == 4
    assert settings.timeout_seconds == 15
