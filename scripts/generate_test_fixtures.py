"""Generate synthetic test fixtures for local testing.

Creates:
- tests/fixtures/sample_faces/*.jpg (10 fake face photos)
- tests/fixtures/sample_streams/main_gate.mp4 (5 min looping video)

Uses OpenCV to draw cartoon-like faces (not real faces, but enough for
InsightFace to attempt detection during development).

Run: uv run python scripts/generate_test_fixtures.py
"""

from __future__ import annotations

import random
import sys
from pathlib import Path

try:
    import cv2
    import numpy as np
except ImportError:
    print("✗ Missing cv2/numpy. Install:")
    print("  pip install opencv-python numpy")
    sys.exit(1)


FIXTURES = Path(__file__).resolve().parent.parent / "tests" / "fixtures"
FACES_DIR = FIXTURES / "sample_faces"
STREAMS_DIR = FIXTURES / "sample_streams"


def _draw_face(
    img: np.ndarray,
    cx: int,
    cy: int,
    size: int,
    skin_color: tuple[int, int, int],
    eye_color: tuple[int, int, int] = (0, 0, 0),
) -> None:
    """Draw a simple cartoon face on the image."""
    # Head
    cv2.ellipse(img, (cx, cy), (size, int(size * 1.2)), 0, 0, 360, skin_color, -1)

    # Eyes
    eye_y = cy - int(size * 0.2)
    eye_r = max(3, size // 8)
    cv2.circle(img, (cx - size // 3, eye_y), eye_r, (255, 255, 255), -1)
    cv2.circle(img, (cx + size // 3, eye_y), eye_r, (255, 255, 255), -1)
    cv2.circle(img, (cx - size // 3, eye_y), eye_r // 2, eye_color, -1)
    cv2.circle(img, (cx + size // 3, eye_y), eye_r // 2, eye_color, -1)

    # Nose
    cv2.line(
        img,
        (cx, cy - int(size * 0.1)),
        (cx, cy + int(size * 0.15)),
        (max(0, skin_color[0] - 40), max(0, skin_color[1] - 40), max(0, skin_color[2] - 40)),
        2,
    )

    # Mouth
    cv2.ellipse(
        img,
        (cx, cy + int(size * 0.4)),
        (size // 3, size // 6),
        0,
        0,
        180,
        (60, 60, 200),
        2,
    )

    # Hair (random)
    if random.random() > 0.3:
        cv2.ellipse(
            img,
            (cx, cy - int(size * 0.8)),
            (size, int(size * 0.6)),
            0,
            0,
            180,
            (40, 30, 20),
            -1,
        )


def generate_face_photos(count: int = 20) -> None:
    """Generate cartoon face photos for embedding seed."""
    FACES_DIR.mkdir(parents=True, exist_ok=True)

    skin_palette = [
        (200, 175, 145),
        (180, 150, 130),
        (220, 195, 170),
        (155, 125, 100),
        (190, 160, 140),
    ]

    for i in range(1, count + 1):
        img = np.full((256, 256, 3), 240, dtype=np.uint8)
        cv2.rectangle(img, (0, 0), (256, 256), (245, 245, 245), -1)

        skin = random.choice(skin_palette)
        _draw_face(img, cx=128, cy=128, size=80, skin_color=skin)

        # Slight variation in size/position to ensure unique embeddings
        path = FACES_DIR / f"person_{i:03d}.jpg"
        cv2.imwrite(str(path), img, [cv2.IMWRITE_JPEG_QUALITY, 90])
        print(f"  ✓ {path.name}")

    print(f"\n✓ Generated {count} face photos in {FACES_DIR}/")


def generate_sample_video(duration_sec: int = 60, fps: int = 30) -> None:
    """Generate a sample video with moving cartoon faces.

    Each second has a different person walking through the frame.
    """
    STREAMS_DIR.mkdir(parents=True, exist_ok=True)
    output = STREAMS_DIR / "main_gate.mp4"

    width, height = 640, 480
    total_frames = duration_sec * fps

    # Try MP4 codec, fallback to AVI
    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    writer = cv2.VideoWriter(str(output), fourcc, fps, (width, height))

    if not writer.isOpened():
        print("⚠ MP4 codec unavailable, trying AVI")
        output = STREAMS_DIR / "main_gate.avi"
        fourcc = cv2.VideoWriter_fourcc(*"XVID")
        writer = cv2.VideoWriter(str(output), fourcc, fps, (width, height))

    if not writer.isOpened():
        print("✗ No video codec available. Install: apt install ffmpeg")
        sys.exit(1)

    skin_palette = [
        (200, 175, 145),
        (180, 150, 130),
        (220, 195, 170),
        (155, 125, 100),
    ]
    persons_per_second = 1
    skin = skin_palette[0]
    start_x = 0

    print(f"▶ Generating {duration_sec}s video at {fps} FPS → {output}")

    for frame_idx in range(total_frames):
        # New "person" every 2 seconds
        if frame_idx % (fps * 2) == 0:
            skin = random.choice(skin_palette)
            start_x = -100
            persons_per_second += 1

        # Background — entrance corridor
        img = np.full((height, width, 3), 220, dtype=np.uint8)
        cv2.rectangle(img, (0, 0), (width, height // 3), (180, 180, 180), -1)  # ceiling
        cv2.rectangle(img, (0, 2 * height // 3), (width, height), (160, 140, 120), -1)  # floor
        cv2.putText(
            img,
            "Sammu Main Entrance (TEST)",
            (10, 30),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.7,
            (50, 50, 50),
            2,
        )

        # Person walks across (left → right) over 2 sec
        progress = (frame_idx % (fps * 2)) / (fps * 2)
        person_x = int(start_x + progress * (width + 200))
        person_y = height // 2 + 50

        if 0 < person_x < width:
            _draw_face(img, person_x, person_y, 60, skin)
            # Body
            cv2.rectangle(
                img,
                (person_x - 50, person_y + 60),
                (person_x + 50, person_y + 180),
                skin,
                -1,
            )

        # Frame counter
        cv2.putText(
            img,
            f"Frame: {frame_idx}/{total_frames}",
            (10, height - 20),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.5,
            (100, 100, 100),
            1,
        )

        writer.write(img)
        if frame_idx % (fps * 10) == 0:
            print(f"  {frame_idx}/{total_frames} frames ({100 * frame_idx // total_frames}%)")

    writer.release()
    file_mb = output.stat().st_size / 1024 / 1024
    print(f"\n✓ Generated {output} ({file_mb:.1f} MB)")


def main() -> int:
    print("▶ Generating test fixtures for local development...\n")
    print("⚠ NOTE: These are CARTOON faces, not real photos.")
    print("  InsightFace may not detect them as faces consistently.")
    print("  For real AI testing, replace with actual photos.\n")

    generate_face_photos(count=20)
    print()
    generate_sample_video(duration_sec=60, fps=30)

    print("\n✓ All fixtures generated.")
    print("  Faces:  tests/fixtures/sample_faces/")
    print("  Video:  tests/fixtures/sample_streams/main_gate.mp4")
    return 0


if __name__ == "__main__":
    sys.exit(main())
