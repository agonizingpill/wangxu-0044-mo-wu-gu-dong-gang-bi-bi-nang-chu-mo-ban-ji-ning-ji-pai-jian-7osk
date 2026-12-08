"""Typed pen, optical spot and conservation bench evidence."""
from enum import StrEnum
from typing import Annotated

from pydantic import AliasChoices, BaseModel, ConfigDict, Field

Code = Annotated[str, Field(min_length=2, max_length=54, pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]+$")]


class Era(StrEnum):
    VINTAGE = "vintage"
    MODERN = "modern"


class InkFamily(StrEnum):
    WATER_DYE = "water_dye"
    IRON_GALL = "iron_gall"
    UNKNOWN = "unknown"


class WashResult(StrEnum):
    CLEAR = "clear"
    REDO = "redo"


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class PenInput(Input):
    code: Code
    owner_lot: Code
    sac_era: Era
    ink_family: InkFamily


class ScanInput(Input):
    code: Code
    scan_ref: Code
    density: float = Field(ge=.05, le=3)
    tint_angle: float = Field(ge=0, le=360)
    spread_mm: float = Field(gt=0, le=50)
    edge_mm: float = Field(gt=0, le=150)


class SealInput(Input):
    bag_ref: Code
    closed: bool


class ClusterInput(Input):
    cluster_count: int = Field(ge=2, le=5)


class BatchInput(Input):
    code: Code
    bench: Code
    cluster_job: int = Field(gt=0)
    speckles: list[Code] = Field(min_length=1, max_length=8)


class SpecimenInput(Input):
    card_ref: Code
    residual_density: float = Field(ge=0, le=3)


class HandoffInput(Input):
    witness_ref: Code


class PositionHandoffInput(HandoffInput):
    """架位级签交沿用主管见证编号；可附当前样卡编号以便留痕核对。"""

    card_ref: Code | None = None


class BackfillInput(BaseModel):
    """把具备合架资格的等待笔补入已签交释放的架位。

    斑迹编号是首选标识；也接受实物笔编号（服务端解析其唯一斑迹）。
    """

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, populate_by_name=True)

    speckle: Code | None = Field(
        default=None, validation_alias=AliasChoices("speckle", "speckle_code", "spot", "spot_code")
    )
    pen: Code | None = Field(
        default=None, validation_alias=AliasChoices("pen", "pen_code")
    )


class PositionCardInput(BaseModel):
    """架位复测卡。

    显式给出 speckle 时，卡片只认该架位上对应世代的占位笔（含已签交的上一代）；
    缺省时记到该架位当前在架笔。两张卡同时提交也各自绑定各自的占位笔。
    """

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, populate_by_name=True)

    card_ref: Code
    residual_density: float = Field(ge=0, le=3)
    speckle: Code | None = Field(
        default=None, validation_alias=AliasChoices("speckle", "speckle_code", "spot", "spot_code")
    )
