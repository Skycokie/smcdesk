"""Paper-only auto-learning from journal mistakes."""

from src.learning.apply_safe import apply_patch_safe, apply_proposal_file
from src.learning.mistakes import mine_mistakes
from src.learning.proposal_filter import deep_merge, filter_proposal

__all__ = [
    "mine_mistakes",
    "filter_proposal",
    "deep_merge",
    "apply_patch_safe",
    "apply_proposal_file",
]
