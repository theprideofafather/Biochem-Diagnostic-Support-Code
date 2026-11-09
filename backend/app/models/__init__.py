"""SQLAlchemy tables (DESIGN §3), one module per area. Importing this package registers them all,
which Alembic needs to compare the models with the database."""

from app.ingestion.records import SetAsideKind
from app.models.analysis import AnalysisThreshold, DeltaRuleKind, Insight, InsightRule, InsightStatus
from app.models.audit import AuditEntry
from app.models.base import Base
from app.models.flags import Flag, FlagCategory, FlagStatus, FlagType, Severity
from app.models.people import LoginFailure, Patient, Role, Sex, User
from app.models.reference import (
    Biomarker,
    BiomarkerAlias,
    OutOfScopeTestName,
    Panel,
    PrintedRangeCheck,
    RangeSex,
    ReferenceRange,
    UnitConversion,
)
from app.models.uploads import (
    Comparator,
    FileFormat,
    LabReport,
    QuarantinedRecord,
    QuarantineStatus,
    TestResult,
    Upload,
    UploadStatus,
)

__all__ = [
    "AnalysisThreshold", "DeltaRuleKind", "Insight", "InsightRule", "InsightStatus", "PrintedRangeCheck",
    "AuditEntry", "Base", "Biomarker", "BiomarkerAlias", "Comparator", "FileFormat", "Flag", "FlagCategory", "FlagStatus",
    "FlagType", "LabReport", "LoginFailure", "OutOfScopeTestName", "Severity",
    "Panel", "Patient", "QuarantineStatus", "QuarantinedRecord", "RangeSex", "ReferenceRange", "Role", "SetAsideKind",
    "Sex", "TestResult", "UnitConversion", "Upload", "UploadStatus", "User",
]
