"""Pure Epley and modified Epley 1RM calculations for Feature 7."""

import enum
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from app.models.analysis import AnalysisStatus
from app.models.exercise import LoadModel

# Standard Epley applies to barbell compound lifts (PRD Feature 7).
STANDARD_EPLEY_SLUGS: frozenset[str] = frozenset(
    {
        "squat",
        "bench-press",
        "deadlift",
    }
)

# Modified Epley applies to streetlifting calisthenics movements (PRD Feature 7).
MODIFIED_EPLEY_SLUGS: frozenset[str] = frozenset(
    {
        "muscle-up",
        "pull-up-chin-up",
        "dip",
    }
)

# Formula divisors: 1RM = load * (1 + reps / divisor) for reps > 1.
STANDARD_EPLEY_DIVISOR = Decimal(30)
MODIFIED_EPLEY_DIVISOR = Decimal(40)

# Guardrails for valid Epley estimates.
MIN_EPLEY_REPS = 1
MAX_EPLEY_REPS = 30
MAX_BODYWEIGHT = Decimal(500)
ROUNDING_QUANTUM = Decimal("0.01")


class FormulaKind(enum.Enum):
    """Formula variant used to compute an estimated 1RM."""

    standard_epley = "standard_epley"
    modified_epley = "modified_epley"


@dataclass(frozen=True)
class OneRmSpec:
    """Resolved formula and load model for an exercise."""

    formula: FormulaKind
    load_model: LoadModel
    divisor: Decimal


@dataclass(frozen=True)
class OneRmResult:
    """Calculated 1RM estimate rounded to 2 decimal places."""

    formula: FormulaKind
    load_model: LoadModel
    divisor: Decimal
    reps: int
    external_weight: Decimal
    bodyweight: Decimal | None
    total_load: Decimal
    estimated_1rm: Decimal
    estimated_total_1rm: Decimal


@dataclass(frozen=True)
class InclusionDecision:
    """Whether a workout set is eligible for progress/1RM calculations."""

    included: bool
    reason: str | None


def _round_weight(value: Decimal) -> Decimal:
    return value.quantize(ROUNDING_QUANTUM, rounding=ROUND_HALF_UP)


def resolve_one_rm_spec(exercise_slug: str | None, load_model: LoadModel) -> OneRmSpec:
    """Select the Epley variant and load model for a seeded or custom exercise.

    Seeded barbell lifts (squat, bench-press, deadlift) always use standard Epley
    with the ``weights`` load model. (Note: ``0002_exercise_catalog`` currently
    seeds ``squat`` with ``load_model='calisthenics'``; resolving it here avoids
    rewriting an already-applied migration and should be reviewed separately.)

    Seeded streetlifting movements (muscle-up, pull-up-chin-up, dip) always use
    modified Epley with the ``calisthenics`` load model.

    Custom exercises derive both formula and load model from ``load_model``.
    """
    normalized_slug = exercise_slug.strip().lower() if exercise_slug else None
    if normalized_slug in STANDARD_EPLEY_SLUGS:
        return OneRmSpec(
            formula=FormulaKind.standard_epley,
            load_model=LoadModel.weights,
            divisor=STANDARD_EPLEY_DIVISOR,
        )
    if normalized_slug in MODIFIED_EPLEY_SLUGS:
        return OneRmSpec(
            formula=FormulaKind.modified_epley,
            load_model=LoadModel.calisthenics,
            divisor=MODIFIED_EPLEY_DIVISOR,
        )
    if load_model == LoadModel.calisthenics:
        return OneRmSpec(
            formula=FormulaKind.modified_epley,
            load_model=LoadModel.calisthenics,
            divisor=MODIFIED_EPLEY_DIVISOR,
        )
    return OneRmSpec(
        formula=FormulaKind.standard_epley,
        load_model=LoadModel.weights,
        divisor=STANDARD_EPLEY_DIVISOR,
    )


def evaluate_set_inclusion(
    status: AnalysisStatus | None,
    include_in_progress: bool | None,
    *,
    include_manual: bool = True,
) -> InclusionDecision:
    """Determine whether a set is included based on analysis and manual settings.

    - Sets with no analysis row are included (video analysis is optional).
    - ``unavailable`` analysis is always excluded.
    - ``manual`` analysis is excluded when ``include_manual`` is False or the
      set's ``include_in_progress`` flag is False.
    - ``available`` analysis is excluded only when ``include_in_progress`` is False.
    """
    if status is None:
        return InclusionDecision(included=True, reason=None)
    if status == AnalysisStatus.unavailable:
        return InclusionDecision(included=False, reason="analysis_unavailable")
    if status == AnalysisStatus.manual:
        if not include_manual or include_in_progress is False:
            return InclusionDecision(included=False, reason="manual_excluded")
        return InclusionDecision(included=True, reason=None)
    if include_in_progress is False:
        return InclusionDecision(included=False, reason="progress_excluded")
    return InclusionDecision(included=True, reason=None)


def calculate_one_rm(
    *,
    reps: int,
    external_weight: Decimal,
    spec: OneRmSpec,
    bodyweight: Decimal | None = None,
) -> OneRmResult:
    """Compute an estimated 1RM using standard or modified Epley.

    For ``reps == 1``, returns the exact load without rep-based inflation.
    For ``calisthenics``, applies the formula to ``bodyweight + external_weight``
    and subtracts ``bodyweight`` before rounding to return estimated external 1RM.
    """
    if isinstance(reps, bool) or not isinstance(reps, int):
        raise TypeError("reps must be an integer")
    if reps < MIN_EPLEY_REPS or reps > MAX_EPLEY_REPS:
        raise ValueError(f"reps must be between {MIN_EPLEY_REPS} and {MAX_EPLEY_REPS}")
    if not external_weight.is_finite() or external_weight < Decimal(0):
        raise ValueError("weight must be a finite non-negative number")

    factor = Decimal(1) if reps == 1 else Decimal(1) + Decimal(reps) / spec.divisor

    if spec.load_model == LoadModel.calisthenics:
        if bodyweight is None:
            raise ValueError("bodyweight is required for calisthenics 1RM estimates")
        if (
            not bodyweight.is_finite()
            or bodyweight <= Decimal(0)
            or bodyweight > MAX_BODYWEIGHT
        ):
            raise ValueError(
                f"bodyweight must be a finite number > 0 and <= {MAX_BODYWEIGHT}"
            )
        total_load = bodyweight + external_weight
        raw_total_1rm = total_load * factor
        raw_external_1rm = raw_total_1rm - bodyweight
        return OneRmResult(
            formula=spec.formula,
            load_model=spec.load_model,
            divisor=spec.divisor,
            reps=reps,
            external_weight=_round_weight(external_weight),
            bodyweight=_round_weight(bodyweight),
            total_load=_round_weight(total_load),
            estimated_1rm=_round_weight(raw_external_1rm),
            estimated_total_1rm=_round_weight(raw_total_1rm),
        )

    if external_weight <= Decimal(0):
        raise ValueError("weight must be greater than 0 for weights 1RM estimates")
    total_load = external_weight
    raw_total_1rm = total_load * factor
    rounded_1rm = _round_weight(raw_total_1rm)
    return OneRmResult(
        formula=spec.formula,
        load_model=spec.load_model,
        divisor=spec.divisor,
        reps=reps,
        external_weight=_round_weight(external_weight),
        bodyweight=None,
        total_load=_round_weight(total_load),
        estimated_1rm=rounded_1rm,
        estimated_total_1rm=rounded_1rm,
    )
