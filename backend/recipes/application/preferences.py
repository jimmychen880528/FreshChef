"""Reading a member's stored ratings as a taste profile (database side of domain.taste)."""
from ..domain.taste import PreferenceReader, RatingPreferences


class StoredPreferences:
    def load(self,session,user_id):
        from ..infrastructure.rating_store import profile_for
        return RatingPreferences(profile_for(session,user_id))


def get_preference_reader()->PreferenceReader:
    return StoredPreferences()
