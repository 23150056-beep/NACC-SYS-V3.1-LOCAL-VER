"""A new child record the Add Record form would let through (children/intake.py)."""
from collections.abc import Mapping


def complete(**over):
    """A Foster Care case, which asks for a previous custodian and the date of
    placement. Override any field; pass "" or None to leave one blank."""
    base = {
        "case_category": "Neglected", "case_type": "Foster Care",
        "first_name": "Mika", "middle_name": "Dela Cruz", "last_name": "Santos",
        "birth_date": "2016-01-10", "gender": "Female",
        "place_of_birth_or_found": "San Fernando, La Union",
        "birth_status": "Marital Child", "education_level": "Grade 4",
        "health_condition": "Healthy", "current_placement": "With a foster family",
        "custodian_name": "Rosa Dela Cruz (foster parent)",
        "date_of_placement_to_custodian": "2026-03-01",
        "house_number": "12", "street": "Rizal St.",
        "barangay": "Catbangen", "municipality": "San Fernando", "province": "La Union",
    }
    base.update(over)
    return base


# Columns that carry a code, a phone number or a key, or that the code under
# test reads: the names are the tests' own sentinels, and the custodian and the
# referral reason are planted separately with words of their own.
_NOT_PLANTED = {"first_name", "last_name", "fullname", "custodian_name",
                "custodian_contact", "referral_reason", "intake_token",
                "psgc_province", "psgc_municipality", "psgc_barangay"}


def planted_text():
    """{column: token} for every free-text column on a child that describes
    them or says where they live (middle name, alias, street, landmark,
    barangay, place of birth, health and school notes, ...), each with a token
    of its own, cut to the column's width.

    The email privacy tests plant these and search everything that would leave
    the building for them. Listing the columns by hand is how a new one escapes
    the search: it is read off the model, so a column added later is searched
    from the day it exists. Choice columns are left alone - they hold a pick
    from a list, not what somebody typed - and `case_type` and `case_category`
    are searched by name."""
    from django.db import models

    from children.models import Child
    planted = {}
    for index, field in enumerate(Child._meta.concrete_fields):
        if (not isinstance(field, (models.CharField, models.TextField))
                or isinstance(field, models.ImageField)
                or field.choices or field.name in _NOT_PLANTED):
            continue
        token = f"zq{index:02d}{field.name.replace('_', '')}"
        planted[field.name] = token[:field.max_length] if field.max_length else token
    return planted


# Where / who / when, required on every closure since 20 Dec 2026.
class _Closing(Mapping):
    """The closure answers, with `referral_when` as today in the agency's zone
    each time it is read: the server judges it against the real date, and a
    fixed one would start failing a year on."""
    _fixed = {"referral_where": "Sample City Social Welfare Office",
              "referral_who": "Case Officer, Sample Office"}

    def _all(self):
        from django.utils import timezone
        return {**self._fixed, "referral_when": timezone.localdate().isoformat()}

    def __getitem__(self, key):
        return self._all()[key]

    def __iter__(self):
        return iter(self._all())

    def __len__(self):
        return 3


CLOSING = _Closing()


def file_report(child, author=None):
    """Put one psychological report on a child, as `author` (default: the
    child's assigned psychologist), so a psychologist's closure passes the
    report rule (children/termination.py). The file's bytes do not matter."""
    from django.core.files.base import ContentFile

    from clinical.models import PsychologicalReport

    author = author or child.assigned_psychologist
    report = PsychologicalReport(child=child, author=author,
                                 original_filename="report.pdf", report_type="other")
    report.file.save("report.pdf", ContentFile(b"%PDF-1.4 test"), save=False)
    report.save()
    return report
