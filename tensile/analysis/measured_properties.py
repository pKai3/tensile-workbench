"""Microscope properties shared by numeric tables and property charts."""
import math
from tensile.data.selection import specimen_id, property_allowed, record_mode

RA_VARIABLE = 'microscope_reduction_in_area'
RA_FIELD = 'Reduction in area (%)'
RA_METRIC = ('Reduction in area', '%', RA_FIELD, None)


def reduction_area_values(project):
    """Use published specimen results only; never infer values from image names."""
    values = (project or {}).get('specimen_variables', {}).get(RA_VARIABLE, {}).get('values', {})
    return {ident: float(value) for ident, value in values.items()
            if not isinstance(value, bool) and isinstance(value, (int, float))
            and math.isfinite(value) and 0 <= value <= 100}


def measured_properties(record, properties, values):
    """Copy cached tensile properties; strain exclusions do not invalidate microscopy."""
    value = values.get(specimen_id(record), float('nan'))
    if not property_allowed(record_mode(record), RA_FIELD):
        value = float('nan')
    return {**properties, RA_FIELD: value}


def percentage_axis_label(show):
    if show.get('ra'):
        return 'Elongation & reduction in area (%)' if show.get('el') else RA_FIELD
    return 'Elongation at failure (%)'
