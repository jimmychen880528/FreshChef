"""M6 always honours negative ratings, even with personal ranking off."""
from ...recipes import api as recipes
from ..domain.taste import blocked  # noqa: F401  (re-exported for callers)
from ...recipes.api import PreferenceProfile


class WeeklyProfile(PreferenceProfile):
    def __init__(self, rows, enabled):
        super().__init__((key, stars, fs) for key, stars, fs, _ in rows)
        self.blocked_titles = {title.strip() for _, stars, _, title in rows if stars <= 2}
        self.enabled = enabled

    def score(self, key, fs):
        return super().score(key, fs) if self.enabled else 0


def weekly_profile(session, uid, enabled=True):
    rows = recipes.rating_rows(session, uid)
    return WeeklyProfile(rows, enabled)
