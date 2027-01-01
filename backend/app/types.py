"""Typed request, response, and analysis value objects used by the app."""

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.analysis import AnalysisStatus


def _strip_optional(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None


class AnalysisView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    set_id: UUID
    exercise_slug: str
    status: str
    include_in_progress: bool
    unavailable_reason: str | None
    unavailable_message: str | None
    validated_reps: int | None
    rom_passed_reps: int | None
    primary_angle_deg: Decimal | None
    secondary_angle_deg: Decimal | None
    hip_travel: Decimal | None
    rep_speed_mps: Decimal | None
    confidence: Decimal | None
    rule_checks: dict[str, Any] | None
    feedback: str | None
    created_at: datetime
    updated_at: datetime


class UpsertAnalysis(BaseModel):
    status: AnalysisStatus
    include_in_progress: bool | None = None
    unavailable_reason: str | None = Field(default=None, max_length=64)
    unavailable_message: str | None = Field(default=None, max_length=1000)
    validated_reps: int | None = Field(default=None, ge=0)
    rom_passed_reps: int | None = Field(default=None, ge=0)
    primary_angle_deg: Decimal | None = Field(
        default=None, ge=0, le=360, max_digits=6, decimal_places=2
    )
    secondary_angle_deg: Decimal | None = Field(
        default=None, ge=0, le=360, max_digits=6, decimal_places=2
    )
    hip_travel: Decimal | None = Field(
        default=None, ge=0, max_digits=8, decimal_places=4
    )
    rep_speed_mps: Decimal | None = Field(
        default=None, ge=0, max_digits=8, decimal_places=4
    )
    confidence: Decimal | None = Field(
        default=None, ge=0, le=1, max_digits=4, decimal_places=3
    )
    rule_checks: dict[str, Any] | None = None
    feedback: str | None = Field(default=None, max_length=2000)

    @field_validator("unavailable_reason", "unavailable_message", "feedback")
    @classmethod
    def normalize_text(cls, value: str | None) -> str | None:
        return _strip_optional(value)

    @model_validator(mode="after")
    def validate_status_rules(self) -> "UpsertAnalysis":
        if self.status == AnalysisStatus.unavailable:
            if not self.unavailable_reason or not self.unavailable_message:
                raise ValueError(
                    "unavailable status requires both unavailable_reason and unavailable_message"
                )
            if self.include_in_progress is True:
                raise ValueError(
                    "unavailable analysis cannot be included in progress calculations"
                )
            if self.validated_reps is not None:
                raise ValueError("unavailable analysis cannot contain validated_reps")
            self.include_in_progress = False
        elif self.status == AnalysisStatus.available:
            if (
                self.unavailable_reason is not None
                or self.unavailable_message is not None
            ):
                raise ValueError(
                    "available analysis cannot include unavailable_reason or unavailable_message"
                )
            if self.include_in_progress is None:
                self.include_in_progress = True
        else:
            if self.validated_reps is not None:
                raise ValueError(
                    "manual analysis cannot establish validated_reps; only automated analysis validates reps"
                )
            if self.include_in_progress is None:
                self.include_in_progress = True
        return self


class PatchAnalysis(BaseModel):
    include_in_progress: bool | None = None
    unavailable_reason: str | None = Field(default=None, max_length=64)
    unavailable_message: str | None = Field(default=None, max_length=1000)
    rom_passed_reps: int | None = Field(default=None, ge=0)
    primary_angle_deg: Decimal | None = Field(
        default=None, ge=0, le=360, max_digits=6, decimal_places=2
    )
    secondary_angle_deg: Decimal | None = Field(
        default=None, ge=0, le=360, max_digits=6, decimal_places=2
    )
    hip_travel: Decimal | None = Field(
        default=None, ge=0, max_digits=8, decimal_places=4
    )
    rep_speed_mps: Decimal | None = Field(
        default=None, ge=0, max_digits=8, decimal_places=4
    )
    feedback: str | None = Field(default=None, max_length=2000)

    @field_validator("unavailable_reason", "unavailable_message", "feedback")
    @classmethod
    def normalize_text(cls, value: str | None) -> str | None:
        return _strip_optional(value)

    @model_validator(mode="after")
    def require_any_field(self) -> "PatchAnalysis":
        if not self.model_fields_set:
            raise ValueError("at least one field must be provided")
        return self


class JointPixelPath(BaseModel):
    start_x_px: Decimal = Field(ge=0, max_digits=10, decimal_places=3)
    start_y_px: Decimal = Field(ge=0, max_digits=10, decimal_places=3)
    end_x_px: Decimal = Field(ge=0, max_digits=10, decimal_places=3)
    end_y_px: Decimal = Field(ge=0, max_digits=10, decimal_places=3)
    body_height_px: Decimal = Field(gt=0, max_digits=10, decimal_places=3)
    duration_seconds: Decimal = Field(gt=0, max_digits=8, decimal_places=4)


class RepMeasurementInput(BaseModel):
    start_primary_angle_deg: Decimal | None = Field(
        default=None, ge=0, le=360, max_digits=6, decimal_places=2
    )
    bottom_primary_angle_deg: Decimal | None = Field(
        default=None, ge=0, le=360, max_digits=6, decimal_places=2
    )
    end_primary_angle_deg: Decimal | None = Field(
        default=None, ge=0, le=360, max_digits=6, decimal_places=2
    )
    secondary_angle_deg: Decimal | None = Field(
        default=None, ge=0, le=360, max_digits=6, decimal_places=2
    )
    hip_travel: Decimal | None = Field(
        default=None, ge=0, max_digits=8, decimal_places=4
    )
    rep_speed_mps: Decimal | None = Field(
        default=None, ge=0, max_digits=8, decimal_places=4
    )
    confidence: Decimal | None = Field(
        default=None, ge=0, le=1, max_digits=4, decimal_places=3
    )
    joint_pixel_paths: dict[str, JointPixelPath] = Field(default_factory=dict)
    chin_over_bar: bool | None = None
    shoulder_below_elbow: bool | None = None
    hip_below_knee: bool | None = None
    transition_completed: bool | None = None
    excessive_swing: bool | None = None
    chest_pause_detected: bool | None = None
    bench_contact_maintained: bool | None = None
    no_downward_motion: bool | None = None
    shoulders_back_at_lockout: bool | None = None
    hitching_detected: bool | None = None


class EvaluateAnalysisRequest(BaseModel):
    user_height_cm: Decimal = Field(gt=0, le=300, max_digits=6, decimal_places=2)
    reps: list[RepMeasurementInput] = Field(default_factory=list, max_length=200)
    confidence: Decimal | None = Field(
        default=None, ge=0, le=1, max_digits=4, decimal_places=3
    )


@dataclass(frozen=True)
class ExerciseRuleSpec:
    rulebook: str
    primary_joint: str
    secondary_joint: str
    velocity_joint: str
    min_rom_deg: Decimal
    hip_travel_required: bool


@dataclass(frozen=True)
class JointPixelMeasurement:
    start_x_px: Decimal
    start_y_px: Decimal
    end_x_px: Decimal
    end_y_px: Decimal
    body_height_px: Decimal
    duration_seconds: Decimal


@dataclass(frozen=True)
class RepMeasurement:
    start_primary_angle_deg: Decimal | None = None
    bottom_primary_angle_deg: Decimal | None = None
    end_primary_angle_deg: Decimal | None = None
    secondary_angle_deg: Decimal | None = None
    hip_travel: Decimal | None = None
    rep_speed_mps: Decimal | None = None
    confidence: Decimal | None = None
    joint_pixel_paths: dict[str, JointPixelMeasurement] = field(default_factory=dict)
    chin_over_bar: bool | None = None
    shoulder_below_elbow: bool | None = None
    hip_below_knee: bool | None = None
    transition_completed: bool | None = None
    excessive_swing: bool | None = None
    chest_pause_detected: bool | None = None
    bench_contact_maintained: bool | None = None
    no_downward_motion: bool | None = None
    shoulders_back_at_lockout: bool | None = None
    hitching_detected: bool | None = None


@dataclass(frozen=True)
class EvaluationResult:
    status: AnalysisStatus
    include_in_progress: bool
    unavailable_reason: str | None
    unavailable_message: str | None
    validated_reps: int | None
    rom_passed_reps: int | None
    primary_angle_deg: Decimal | None
    secondary_angle_deg: Decimal | None
    hip_travel: Decimal | None
    rep_speed_mps: Decimal | None
    confidence: Decimal | None
    rule_checks: dict[str, Any]
    feedback: str | None
