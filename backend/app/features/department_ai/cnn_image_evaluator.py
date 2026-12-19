"""Labeled CNN & convolutional patch evaluation harness for incident image matching.

Evaluates visual feature similarity against labeled pairs before permitting production
image matching. Reports honest metrics, gating policy, and deep-CNN dependencies.
"""

from __future__ import annotations

import io
import math
from dataclasses import dataclass

import numpy as np
from PIL import Image, ImageDraw
from pydantic import BaseModel, ConfigDict, Field

from app.features.department_ai.embedding_client import cosine_similarity


class CnnPairEvaluationCase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pair_id: str
    label: str
    expected_same_incident: bool
    similarity_score: float
    predicted_same_incident: bool
    correct: bool
    notes: str


class CnnEvaluationReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    evaluator_name: str
    production_enabled: bool
    decision: str
    threshold_used: float
    total_pairs: int
    true_positives: int
    false_positives: int
    false_negatives: int
    precision: float
    recall: float
    f1_score: float
    model_requirements: list[str] = Field(default_factory=list)
    observed_limitations: list[str] = Field(default_factory=list)
    pair_results: list[CnnPairEvaluationCase] = Field(default_factory=list)


def extract_conv_patch_descriptor(raw_bytes: bytes, *, grid_size: int = 32) -> list[float]:
    """
    Compute a 2D convolutional filter-bank descriptor (Sobel edges + RGB spatial grid) via Pillow +
    NumPy.
    """
    with Image.open(io.BytesIO(raw_bytes)) as img:
        rgb = img.convert("RGB").resize((grid_size, grid_size), Image.Resampling.BILINEAR)
        arr = np.asarray(rgb, dtype=np.float32) / 255.0

    # Grayscale luminance
    gray = 0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]

    # 3x3 Sobel convolutional kernels across interior pixels
    kx = np.array([[-1.0, 0.0, 1.0], [-2.0, 0.0, 2.0], [-1.0, 0.0, 1.0]], dtype=np.float32)
    ky = np.array([[-1.0, -2.0, -1.0], [0.0, 0.0, 0.0], [1.0, 2.0, 1.0]], dtype=np.float32)

    gx = np.zeros_like(gray)
    gy = np.zeros_like(gray)
    for r in range(1, grid_size - 1):
        for c in range(1, grid_size - 1):
            patch = gray[r - 1 : r + 2, c - 1 : c + 2]
            gx[r, c] = float(np.sum(patch * kx))
            gy[r, c] = float(np.sum(patch * ky))
    mag = np.sqrt(gx * gx + gy * gy)

    # Pool into 4x4 convolutional feature map (mean edge energy, edge std, RGB means)
    features: list[float] = []
    step = grid_size // 4
    for br in range(4):
        for bc in range(4):
            r0, r1 = br * step, (br + 1) * step
            c0, c1 = bc * step, (bc + 1) * step
            cell_mag = mag[r0:r1, c0:c1]
            cell_rgb = arr[r0:r1, c0:c1, :]
            features.extend(
                [
                    float(np.mean(cell_mag)),
                    float(np.std(cell_mag)),
                    float(np.mean(cell_rgb[:, :, 0])),
                    float(np.mean(cell_rgb[:, :, 1])),
                    float(np.mean(cell_rgb[:, :, 2])),
                ]
            )

    norm = math.sqrt(sum(v * v for v in features))
    if norm == 0.0:
        return [0.0 for _ in features]
    return [round(v / norm, 6) for v in features]


def _render_synthetic_pair_bytes(kind: str, *, shifted: bool = False) -> bytes:
    img = Image.new("RGB", (64, 64), color=(190, 195, 200))
    draw = ImageDraw.Draw(img)
    dx = 6 if shifted else 0
    if kind == "water_pipe_leak":
        # Road surface + horizontal dark trench + pooling blue water patch
        draw.rectangle([0, 26, 63, 38], fill=(65, 70, 80))
        draw.ellipse([16 + dx, 24, 48 + dx, 48], fill=(40, 115, 200))
    elif kind == "water_pipe_leak_night":
        img = Image.new("RGB", (64, 64), color=(35, 38, 45))
        draw = ImageDraw.Draw(img)
        draw.rectangle([0, 28, 63, 39], fill=(20, 22, 26))
        draw.ellipse([20, 26, 52, 50], fill=(22, 55, 110))
    elif kind == "pothole_asphalt":
        img = Image.new("RGB", (64, 64), color=(75, 75, 80))
        draw = ImageDraw.Draw(img)
        draw.ellipse([18, 20, 44, 42], fill=(25, 25, 25))
    elif kind == "broken_streetlight":
        img = Image.new("RGB", (64, 64), color=(25, 30, 50))
        draw = ImageDraw.Draw(img)
        draw.line([(32, 60), (32, 12)], fill=(180, 180, 190), width=3)
        draw.ellipse([26, 8, 38, 16], fill=(220, 210, 90))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


@dataclass(frozen=True)
class LabeledImageExample:
    pair_id: str
    label: str
    image_a: bytes
    image_b: bytes
    expected_same_incident: bool
    notes: str


def build_default_labeled_examples() -> list[LabeledImageExample]:
    return [
        LabeledImageExample(
            pair_id="IMG-EVAL-01",
            label="Same water main burst from shifted camera angle",
            image_a=_render_synthetic_pair_bytes("water_pipe_leak", shifted=False),
            image_b=_render_synthetic_pair_bytes("water_pipe_leak", shifted=True),
            expected_same_incident=True,
            notes="Daylight pipe burst photo compared against 6px translated angle.",
        ),
        LabeledImageExample(
            pair_id="IMG-EVAL-02",
            label="Same water pipe leak day vs dim dusk lighting",
            image_a=_render_synthetic_pair_bytes("water_pipe_leak", shifted=False),
            image_b=_render_synthetic_pair_bytes("water_pipe_leak_night"),
            expected_same_incident=True,
            notes="Same pipe rupture photographed under drastically darker illumination.",
        ),
        LabeledImageExample(
            pair_id="IMG-EVAL-03",
            label="Water leak vs asphalt pothole at same intersection",
            image_a=_render_synthetic_pair_bytes("water_pipe_leak"),
            image_b=_render_synthetic_pair_bytes("pothole_asphalt"),
            expected_same_incident=False,
            notes="Distinct physical civic hazards on similar grey road background.",
        ),
        LabeledImageExample(
            pair_id="IMG-EVAL-04",
            label="Water leak vs broken streetlight pole",
            image_a=_render_synthetic_pair_bytes("water_pipe_leak"),
            image_b=_render_synthetic_pair_bytes("broken_streetlight"),
            expected_same_incident=False,
            notes="Completely distinct incident category and visual structure.",
        ),
    ]


def evaluate_cnn_image_similarity(
    *,
    threshold: float = 0.88,
    production_enabled: bool = False,
) -> CnnEvaluationReport:
    """Evaluate lightweight conv-patch descriptor on labeled examples and report readiness."""
    examples = build_default_labeled_examples()
    cases: list[CnnPairEvaluationCase] = []
    tp = fp = fn = 0

    for ex in examples:
        va = extract_conv_patch_descriptor(ex.image_a)
        vb = extract_conv_patch_descriptor(ex.image_b)
        sim = round(cosine_similarity(va, vb), 4)
        pred = sim >= threshold
        correct = pred == ex.expected_same_incident
        if pred and ex.expected_same_incident:
            tp += 1
        elif pred and not ex.expected_same_incident:
            fp += 1
        elif not pred and ex.expected_same_incident:
            fn += 1
        cases.append(
            CnnPairEvaluationCase(
                pair_id=ex.pair_id,
                label=ex.label,
                expected_same_incident=ex.expected_same_incident,
                similarity_score=sim,
                predicted_same_incident=pred,
                correct=correct,
                notes=ex.notes,
            )
        )

    precision = round(tp / (tp + fp), 4) if (tp + fp) > 0 else 0.0
    recall = round(tp / (tp + fn), 4) if (tp + fn) > 0 else 0.0
    f1 = (
        round((2 * precision * recall) / (precision + recall), 4)
        if (precision + recall) > 0
        else 0.0
    )

    return CnnEvaluationReport(
        evaluator_name="sobel-rgb-conv-patch-baseline-v1",
        production_enabled=production_enabled,
        decision=(
            "DEFERRED_FOR_PRETRAINED_BACKBONE: Classical convolutional edge/color patches fail "
            "day-vs-night illumination invariance on synthetic pairs and lack a real-world "
            "labeled civic image dataset; CNN image matching remains gated OFF by default unless "
            "an approved pretrained CNN/multimodal model is configured."
        ),
        threshold_used=threshold,
        total_pairs=len(cases),
        true_positives=tp,
        false_positives=fp,
        false_negatives=fn,
        precision=precision,
        recall=recall,
        f1_score=f1,
        model_requirements=[
            "Pretrained deep visual backbone (MobileNetV3-Large / ResNet-50 via torch+torchvision, "
            "or configured multimodal gemini-embedding-2 endpoint).",
            "Minimum 200 labeled real-world duplicate vs distinct-hazard civic evidence image "
            "pairs across daylight, night, rain, and angle changes.",
            "Target F1 >= 0.85 with false-positive link rate <= 0.05 before auto-activating in "
            "production candidate scoring.",
        ],
        observed_limitations=[
            "Local environment has Pillow 13 + NumPy 2.5 but no torch/torchvision pretrained CNN "
            "weights installed.",
            "Day-to-dusk illumination shifts degrade non-pretrained spatial RGB cosine similarity.",
        ],
        pair_results=cases,
    )
