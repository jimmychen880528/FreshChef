"""Taste rules the planner applies to a member's ratings (pure)."""


def blocked(profile, key, title):
    return bool(profile and (profile.stars.get(key) in (1, 2)
                             or title.strip() in getattr(profile, "blocked_titles", ())))
