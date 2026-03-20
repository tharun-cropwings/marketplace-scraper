"""Data models for training and marketplace records."""

from .rpto import (
    ApprovalStatus,
    ContactInfo,
    CourseFee,
    CourseOffering,
    CourseType,
    DataSource,
    DgcaCategory,
    FleetInfo,
    LocationDetails,
    RptoRecord,
    SyncPayload,
)

from .backend_contract import (
    AddressPayload,
    BatchStatusBackend,
    CourseBatchPayload,
    CoursePayload,
    CourseTypeBackend,
    DataSourceBackend,
    DgcaCategoryBackend,
    FleetInfoPayload,
    IngestBatchPayload,
    LocationPayload,
    PlacementStatsPayload,
    TrainingCenterPayload,
    TrainingCenterStatus,
)

__all__ = [
    # Scraper models
    "ApprovalStatus",
    "ContactInfo",
    "CourseFee",
    "CourseOffering",
    "CourseType",
    "DataSource",
    "DgcaCategory",
    "FleetInfo",
    "LocationDetails",
    "RptoRecord",
    "SyncPayload",
    # Backend contract models
    "AddressPayload",
    "BatchStatusBackend",
    "CourseBatchPayload",
    "CoursePayload",
    "CourseTypeBackend",
    "DataSourceBackend",
    "DgcaCategoryBackend",
    "FleetInfoPayload",
    "IngestBatchPayload",
    "LocationPayload",
    "PlacementStatsPayload",
    "TrainingCenterPayload",
    "TrainingCenterStatus",
]
