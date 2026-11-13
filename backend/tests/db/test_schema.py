"""The migrated database matches the models, and the schema itself refuses bad rows (DESIGN §3)."""

from decimal import Decimal

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy.exc import IntegrityError

from app.models import Base, Biomarker, Panel, QuarantinedRecord, QuarantineStatus, RangeSex, ReferenceRange, Role, SetAsideKind, User


def test_migrations_produce_exactly_the_models(db):
    # A model change without a migration (or the reverse) shows up here.
    context = MigrationContext.configure(db.connection(), opts={"compare_type": True})

    assert compare_metadata(context, Base.metadata) == []


@pytest.fixture
def user(db):
    user = User(email="admin@example.org", full_name="Test Admin", role=Role.ADMIN, password_hash="x")
    db.add(user)
    db.flush()
    return user


@pytest.fixture
def potassium(db):
    biomarker = Biomarker(code="TEST_K", name="Test potassium", panel=Panel.ELECTROLYTES, canonical_unit="mmol/L",
                          canonical_places=1, plausible_min=Decimal("0.5"), plausible_max=Decimal(15), display_order=1)
    db.add(biomarker)
    db.flush()
    return biomarker


def _range(biomarker, user, **limits):
    return ReferenceRange(biomarker_id=biomarker.id, sex=RangeSex.ANY, age_min_years=18, age_max_years=131,
                          source="test", created_by=user.id, **limits)


@pytest.mark.parametrize(
    "limits",
    [
        {"low": Decimal("5.1"), "high": Decimal("3.5")},  # low above high
        {"low": Decimal("3.5"), "critical_low": Decimal("3.6")},  # critical low above low
        {"high": Decimal("5.1"), "critical_high": Decimal("5.0")},  # critical high below high
        {},  # no limit at all
        {"low": Decimal("3.5"), "high_is_cutoff": True},  # a cut-off needs an upper limit
        # Critical limits facing the wrong way with one side open (Gemini review 11, R11-04).
        {"critical_low": Decimal("25.0"), "critical_high": Decimal("2.2")},
        {"high": Decimal("1.7"), "critical_low": Decimal("1.8")},
        {"low": Decimal("60"), "critical_high": Decimal("50")},
        # Conventional limits mirror the canonical ones, and need a unit (D-075).
        {"high": Decimal("5.1"), "conventional_high": Decimal("20")},
        {"high": Decimal("5.1"), "conventional_unit": "mg/dL"},
        {"high": Decimal("5.1"), "conventional_unit": "mg/dL", "conventional_high": Decimal("20"),
         "conventional_low": Decimal("14")},
    ],
)
def test_reference_range_checks_refuse_impossible_limits(db, user, potassium, limits):
    db.add(_range(potassium, user, **limits))

    with pytest.raises(IntegrityError):
        db.flush()


def test_two_active_ranges_for_the_same_group_are_refused(db, user, potassium):
    db.add(_range(potassium, user, low=Decimal("3.5"), high=Decimal("5.1")))
    db.flush()
    db.add(_range(potassium, user, low=Decimal("3.4"), high=Decimal("5.2")))

    with pytest.raises(IntegrityError):
        db.flush()


def test_a_record_needing_review_cannot_be_filed_as_closed(db, user):
    # Only out-of-scope and duplicate records are closed at once; review records wait for a person.
    from app.models import FileFormat, Upload, UploadStatus

    upload = Upload(filename="a.csv", format=FileFormat.CSV, sha256="0" * 64, storage_path="a.csv",
                    uploaded_by=user.id, status=UploadStatus.PARTIAL, accepted_count=0, quarantined_count=1,
                    out_of_scope_count=0, duplicate_count=0)
    db.add(upload)
    db.flush()
    db.add(QuarantinedRecord(upload_id=upload.id, kind=SetAsideKind.NEEDS_REVIEW, raw_record={}, reason="x",
                             status=QuarantineStatus.CLOSED))

    with pytest.raises(IntegrityError):
        db.flush()
