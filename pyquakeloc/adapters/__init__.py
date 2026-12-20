"""Stage adapters for existing numerical programs."""
from .common import save_config, PICK_COLUMNS, CAT_COLUMNS, ASS_COLUMNS
from .picking import pick
from .association import association_day, merge_association
from .magnitude import magnitude
from .quality import quality, attach_quality
from .relocation import relocate, merge_locations, pairing_budget
