"""Plausible closing details for demo closures (20 Dec 2026).

Fictional offices and places only - no real people and no phone numbers - so
a closed demo record is not blank where the terminate dialog now asks where
the child goes next, who receives them and when. Used by `import_demo_data`
for fixture rows that predate those fields."""
from datetime import date, timedelta

_PLACES = {
    "Reunified with family": ("Home of the family, Barangay Poblacion", "Family and barangay social worker"),
    "Adoption finalized": ("Adoptive family's home", "Adoptive parents, through the Regional Adoption Office"),
    "Transferred to another agency": ("Sample Provincial Child Center", "Social Services Officer, Sample Provincial Office"),
    "Aged out of program": ("Independent living with a relative", "Aftercare Officer, Sample City Social Welfare Office"),
    "Services completed": ("Home of the family, Barangay Poblacion", "Barangay Council for the Protection of Children"),
}
_CLINICAL = ("Sample District Guidance Office", "Guidance Counselor, Sample District School")
_DEFAULT = ("Sample City Social Welfare Office", "Case Officer, Sample City Social Welfare Office")


def closing_details(reasons, closed_on):
    """(where, who, when) for a closure with these reasons, on `closed_on`
    (a date or an ISO string)."""
    where, who = _DEFAULT
    for r in reasons:
        if r in _PLACES:
            where, who = _PLACES[r]
            break
        if r.startswith("Referred") or r.startswith("Sessions") or r.startswith("Pre-assessment") \
                or r.startswith("Favorable"):
            where, who = _CLINICAL
            break
    if isinstance(closed_on, str):
        try:
            closed_on = date.fromisoformat(closed_on[:10])
        except ValueError:
            closed_on = None
    when = (closed_on or date(2026, 1, 1)) + timedelta(days=3)
    return where, who, when.isoformat()
