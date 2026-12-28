"""
Infrastructure — DB models.

Import all ORM models here so Alembic can discover them via Base.metadata.
"""
from app.infrastructure.db.models.category import CategoryModel
from app.infrastructure.db.models.movie import MovieModel, movie_category_table
from app.infrastructure.db.models.user import UserModel
from app.infrastructure.db.models.channel import MandatoryChannelModel
from app.infrastructure.db.models.admin_user import AdminUserModel
from app.infrastructure.db.models.broadcast import BroadcastMediaModel, BroadcastModel
from app.infrastructure.db.models.series import SeriesModel, SeasonModel, EpisodeModel, series_category_table
from app.infrastructure.db.models.source import SourceModel
from app.infrastructure.db.models.translation import MovieTranslationModel, EpisodeTranslationModel
from app.infrastructure.db.models.page import PageModel, page_movie_table, page_series_table
from app.infrastructure.db.models.watch_history import WatchHistoryModel
from app.infrastructure.db.models.achievement import UserAchievementModel
from app.infrastructure.db.models.review import ReviewModel

from app.infrastructure.db.models.collection import CollectionModel, CollectionItemModel
from app.infrastructure.db.models.collection_subscription import CollectionSubscriptionModel
from app.infrastructure.db.models.report import ReportModel
from app.infrastructure.db.models.blacklist import BlacklistModel
from app.infrastructure.db.models.series_subscription import SeriesSubscriptionModel
from app.infrastructure.db.models.rejected_item import RejectedItemModel
from app.infrastructure.db.models.seed_candidate import SeedCandidateModel
from app.infrastructure.db.models.content_request import ContentRequestModel
from app.infrastructure.db.models.ingest_item import IngestItemModel
from app.infrastructure.db.models.smm import SmmClipJobModel, SmmSettingsModel
from app.infrastructure.db.models.media_view_event import MediaViewEventModel
from app.infrastructure.db.models.channel_announcement import ChannelAnnouncementModel
from app.infrastructure.db.models.channel_digest import ChannelDigestEntryModel
from app.infrastructure.db.models.support import SupportSettingsModel
from app.infrastructure.db.models.donor_channel import DonorChannelModel
from app.infrastructure.db.models.featured_slot import FeaturedSlotModel
from app.infrastructure.db.models.search_miss import SearchMissLogModel

__all__ = [
    "CategoryModel",
    "MovieModel",
    "movie_category_table",
    "UserModel",
    "MandatoryChannelModel",
    "AdminUserModel",
    "BroadcastModel",
    "BroadcastMediaModel",
    "SeriesModel",
    "SeasonModel",
    "EpisodeModel",
    "series_category_table",
    "SourceModel",
    "MovieTranslationModel",
    "EpisodeTranslationModel",
    "PageModel",
    "page_movie_table",
    "page_series_table",
    "WatchHistoryModel",
    "UserAchievementModel",
    "ReviewModel",
    "CollectionModel",
    "CollectionItemModel",
    "CollectionSubscriptionModel",
    "ReportModel",
    "BlacklistModel",
    "SeriesSubscriptionModel",
    "RejectedItemModel",
    "SeedCandidateModel",
    "ContentRequestModel",
    "IngestItemModel",
    "SmmClipJobModel",
    "SmmSettingsModel",
    "MediaViewEventModel",
    "ChannelAnnouncementModel",
    "ChannelDigestEntryModel",
    "SupportSettingsModel",
    "DonorChannelModel",
    "FeaturedSlotModel",
    "SearchMissLogModel",
]
