"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Android device presets for the DreamStudio UI Composer preview. Sizes
are in density-independent pixels and follow the generic reference devices
of the Android tool chain.
"""

from __future__ import annotations

from dataclasses import dataclass

STATUS_BAR_DP = 24.0
NAVIGATION_BAR_DP = 20.0


@dataclass(frozen=True)
class DeviceProfile:
    """A previewable Android device.

    Attributes:
        name: Display name.
        width_dp: Screen width in portrait, in dp.
        height_dp: Screen height in portrait, in dp.
        corner_radius_dp: Radius of the screen's rounded corners.
        bezel_dp: Thickness of the chassis around the screen.
        punch_hole: Whether the front camera is a hole in the screen.
    """

    name: str
    width_dp: float
    height_dp: float
    corner_radius_dp: float = 28.0
    bezel_dp: float = 10.0
    punch_hole: bool = True

    def screen_size(self, landscape: bool) -> tuple[float, float]:
        """Return the screen size for an orientation.

        Args:
            landscape: ``True`` for landscape.

        Returns:
            ``(width, height)`` in dp.
        """
        if landscape:
            return self.height_dp, self.width_dp
        return self.width_dp, self.height_dp

    def window_size(self, landscape: bool) -> tuple[float, float]:
        width, height = self.screen_size(landscape)
        return width, max(1.0, height - STATUS_BAR_DP - NAVIGATION_BAR_DP)


DEVICE_PROFILES: tuple[DeviceProfile, ...] = (
    DeviceProfile(
        "Small Phone",
        360.0,
        640.0,
        corner_radius_dp=18.0,
        bezel_dp=12.0,
        punch_hole=False,
    ),
    DeviceProfile("Medium Phone", 412.0, 915.0),
    DeviceProfile("Large Phone", 448.0, 998.0, corner_radius_dp=32.0),
    DeviceProfile("Foldable", 673.0, 841.0, corner_radius_dp=24.0, bezel_dp=12.0),
    DeviceProfile(
        "Tablet", 800.0, 1280.0, corner_radius_dp=22.0, bezel_dp=18.0, punch_hole=False
    ),
)

DEFAULT_PROFILE = DEVICE_PROFILES[1]


def profile_by_name(name: str | None) -> DeviceProfile:
    """Return the preset called *name*, or the default preset.

    Args:
        name: A preset name.

    Returns:
        The matching profile.
    """
    for profile in DEVICE_PROFILES:
        if profile.name == name:
            return profile
    return DEFAULT_PROFILE
