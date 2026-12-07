# Copyright © 2020, Joseph Berry, Rico Tabor (opendrop.dev@gmail.com)
# OpenDrop is released under the GNU GPL License. You are free to
# modify and distribute the code, but always under the same license
#
# If you use this software in your research, please cite the following
# journal articles:
#
# J. D. Berry, M. J. Neeson, R. R. Dagastine, D. Y. C. Chan and
# R. F. Tabor, Measurement of surface and interfacial tension using
# pendant drop tensiometry. Journal of Colloid and Interface Science 454
# (2015) 226–237. https://doi.org/10.1016/j.jcis.2015.05.012
#
# E. Huang, T. Denning, A. Skoufis, J. Qi, R. R. Dagastine, R. F. Tabor
# and J. D. Berry, OpenDrop: Open-source software for pendant drop
# tensiometry & contact angle measurements, submitted to the Journal of
# Open Source Software
#
# These citations help us not only to understand who is using and
# developing OpenDrop, and for what purpose, but also to justify
# continued development of this code and other open source resources.
#
# OpenDrop is distributed WITHOUT ANY WARRANTY; without even the
# implied warranty of MERCHANTABILITY or FITNESS FOR A PARTICULAR
# PURPOSE.  See the GNU General Public License for more details.  You
# should have received a copy of the GNU General Public License along
# with this software.  If not, see <https://www.gnu.org/licenses/>.


from typing import Sequence, Tuple, Optional, MutableSequence

import numpy as np

from opendrop.utility.bindable import VariableBindable
from opendrop.utility.bindable.typing import Bindable
from opendrop.utility.rotation import adjust_image, zoom_image
from .base import ImageAcquirer, InputImage


class ImageSequenceAcquirer(ImageAcquirer):
    IS_REPLICATED = False

    def __init__(self) -> None:
        self.bn_images = VariableBindable(tuple())  # type: Bindable[Sequence[np.ndarray]]

        self.bn_frame_interval = VariableBindable(1.0)  # type: Bindable[Optional[int]]

        #: Index of the image currently shown in the preview (kept in sync by the
        #: preview controller), so controls can show which file is on screen.
        self.bn_current_index = VariableBindable(0)

        # Images as decoded, before any adjustment is applied.
        self._raw_images = []  # type: MutableSequence[np.ndarray]

        # Adjustments that are baked into the pixels: applied to every image as
        # it is loaded, so a new batch keeps the same correction.
        self._baked_rotation = 0.0
        self._baked_contrast = 1.0

        # Adjustments not yet applied to the pixels (temporary, live).
        self._rotation = 0.0
        self._contrast = 1.0

        # Contrast of individual images: index -> total multiplier. Images not
        # listed here follow the global value, so raising the contrast of the
        # whole batch and then giving one frame its own value both work.
        self._contrast_overrides = {}  # type: dict

        # Snapshot taken before the first zoom, so zoom can be undone until the
        # user commits it with "Apply as new image".
        self._zoom_backup = None

        # Accumulated zoom, so a session can be saved and restored.
        self._zoom_factor = 1.0
        self._zoom_anchor = None  # type: Optional[Tuple[float, float]]

    def get_zoom(self) -> Tuple[float, Optional[Tuple[float, float]]]:
        """Return the accumulated zoom ``(factor, anchor)``."""
        return self._zoom_factor, self._zoom_anchor

    # Rotation and contrast adjustments

    def get_rotation(self) -> float:
        """Return the total clockwise rotation of the images, in degrees."""
        return self._baked_rotation + self._rotation

    def set_rotation(self, degrees: float) -> None:
        """Set the total clockwise rotation of the images, in degrees."""
        live_rotation = float(degrees) - self._baked_rotation
        if abs(live_rotation - self._rotation) < 1e-9:
            return

        self._rotation = live_rotation
        self._update_images()

    def rotate(self, quarters: int) -> None:
        """Rotate the images clockwise by a number of quarter turns."""
        self.set_rotation(self.get_rotation() + 90.0 * int(quarters))

    def rotate_degrees(self, degrees: float) -> None:
        """Rotate the images clockwise by an arbitrary number of degrees."""
        self.set_rotation(self.get_rotation() + float(degrees))

    def get_contrast(self) -> float:
        """Return the total contrast multiplier (1.0 is unchanged)."""
        return self._baked_contrast * self._contrast

    def set_contrast(self, contrast: float) -> None:
        live_contrast = float(contrast) / self._baked_contrast
        if abs(live_contrast - self._contrast) < 1e-9:
            return

        self._contrast = live_contrast
        self._update_images()

    def get_contrast_at(self, index: int) -> float:
        """Return the contrast actually applied to the image at ``index``."""
        override = self._contrast_overrides.get(int(index))
        if override is not None:
            return float(override)

        return self.get_contrast()

    def has_contrast_override(self, index: int) -> bool:
        """True when the image at ``index`` has a contrast of its own."""
        return int(index) in self._contrast_overrides

    def set_contrast_override(self, index: int, contrast: float) -> None:
        """Give one image its own contrast, leaving the others on the global one."""
        index = int(index)
        contrast = float(contrast)

        if not (0 <= index < len(self._raw_images)):
            return

        previous = self._contrast_overrides.get(index)
        if previous is not None and abs(previous - contrast) < 1e-9:
            return

        self._contrast_overrides[index] = contrast
        self._update_images()

    def clear_contrast_override(self, index: int) -> None:
        """Return one image to the global contrast."""
        index = int(index)
        if self._contrast_overrides.pop(index, None) is None:
            return

        self._update_images()

    def get_contrast_overrides(self) -> dict:
        """Per-image contrasts, for saving a session."""
        return {int(index): float(value)
                for index, value in self._contrast_overrides.items()}

    def set_contrast_overrides(self, overrides) -> None:
        """Restore per-image contrasts saved in a session."""
        restored = {}
        for index, value in (overrides or {}).items():
            try:
                restored[int(index)] = float(value)
            except (TypeError, ValueError):
                continue

        self._contrast_overrides = restored
        self._update_images()

    def apply_adjustments(self) -> None:
        """Bake the current rotation and contrast into the pixels.

        The visible image does not change, but the correction becomes part of
        the image data: subsequent adjustments start from the corrected image
        and newly loaded images receive the same correction. Any zoom taken
        before this point becomes permanent as well.
        """
        self._baked_rotation += self._rotation
        self._baked_contrast *= self._contrast

        self._rotation = 0.0
        self._contrast = 1.0

        # Per-image contrasts are absolute, so baking the global value does not
        # change how those images look: they keep the value the user chose.

        self._zoom_backup = None

        self._update_images()

    def can_reset_zoom(self) -> bool:
        """True while the current zoom can still be undone."""
        return self._zoom_backup is not None

    def reset_zoom(self) -> bool:
        """Undo the zoom, back to the images as they were before it."""
        if self._zoom_backup is None:
            return False

        raw_images, baked_rotation, baked_contrast, rotation, contrast, overrides = self._zoom_backup
        self._zoom_backup = None
        self._zoom_factor = 1.0
        self._zoom_anchor = None

        self._raw_images = list(raw_images)
        self._baked_rotation = baked_rotation
        self._baked_contrast = baked_contrast
        self._rotation = rotation
        self._contrast = contrast
        self._contrast_overrides = dict(overrides)

        self._update_images()

        return True

    def reset_adjustments(self) -> None:
        """Undo adjustments that have not been applied yet."""
        if (abs(self._rotation) < 1e-9 and abs(self._contrast - 1.0) < 1e-9
                and not self._contrast_overrides):
            return

        self._rotation = 0.0
        self._contrast = 1.0
        self._contrast_overrides = {}
        self._update_images()

    def zoom_into(self, factor: float, anchor: Optional[Tuple[float, float]] = None) -> bool:
        """Crop about ``anchor`` and scale up by ``factor``, as a new image.

        The *visible* pixels (rotation and contrast included) become the new raw
        image, cropped and magnified, and the adjustment state is cleared — so
        the zoom is a permanent change to the image data, and loading more
        images later starts from the original files again. The image size does
        not change, so any pixel-to-millimetre scale must be multiplied by
        ``factor`` by the caller.
        """
        factor = float(factor)
        if factor <= 1.0:
            return False

        images = list(self.bn_images.get())
        if not images:
            return False

        if self._zoom_backup is None:
            # Remember the state before the first zoom so it can be undone.
            self._zoom_backup = (
                list(self._raw_images),
                self._baked_rotation,
                self._baked_contrast,
                self._rotation,
                self._contrast,
                dict(self._contrast_overrides),
            )

        self._raw_images = [zoom_image(image, factor, anchor) for image in images]

        # Remember the accumulated zoom for session saving.
        self._zoom_factor *= factor
        if anchor is not None:
            self._zoom_anchor = anchor

        # The adjustments are now part of the pixels.
        self._baked_rotation = 0.0
        self._baked_contrast = 1.0
        self._rotation = 0.0
        self._contrast = 1.0
        self._contrast_overrides = {}

        self._update_images()

        return True

    def _set_raw_images(self, images: Sequence[np.ndarray]) -> None:
        """Set the unadjusted images, then apply the current adjustments."""
        self._raw_images = list(images)
        self._zoom_backup = None
        self._zoom_factor = 1.0
        self._zoom_anchor = None
        self._contrast_overrides = {}
        self._update_images()

    def _update_images(self) -> None:
        rotation = self.get_rotation()
        global_contrast = self.get_contrast()
        overrides = self._contrast_overrides

        if abs(rotation) < 1e-9 and abs(global_contrast - 1.0) < 1e-9 and not overrides:
            images = list(self._raw_images)
        else:
            images = []
            for index, image in enumerate(self._raw_images):
                # An image with a contrast of its own keeps it; the rest follow
                # the global value, so a batch can share one contrast and a
                # single frame be corrected differently.
                contrast = overrides.get(index, global_contrast)
                images.append(adjust_image(image, rotation=rotation, contrast=contrast))

        for image in images:
            image.flags.writeable = False

        self.bn_images.set(images)

    def _get_source_path(self, index: int) -> Optional[str]:
        """Return a human readable source for the image at ``index``, if known."""
        return None

    def acquire_images(self) -> Sequence[InputImage]:
        images = self.bn_images.get()
        if len(images) == 0:
            raise ValueError("'_images' can't be empty")

        frame_interval = self.bn_frame_interval.get()
        if frame_interval is None or frame_interval <= 0:
            if len(images) == 1:
                # Since only one image, we don't care about the frame_interval.
                frame_interval = 0
            else:
                raise ValueError(
                    "'frame_interval' must be > 0 and not None, currently: '{}'"
                    .format(frame_interval)
                )

        input_images = []

        for i, img in enumerate(images):
            input_image = _BaseImageSequenceInputImage(
                image=img,
                timestamp=i * frame_interval,
                source_path=self._get_source_path(i),
            )
            input_image.is_replicated = self.IS_REPLICATED
            input_images.append(input_image)

        return input_images

    def get_image_size_hint(self) -> Optional[Tuple[int, int]]:
        images = self.bn_images.get()
        if images is None or len(images) == 0:
            return None

        first_image = images[0]
        return first_image.shape[1::-1]


class _BaseImageSequenceInputImage(InputImage):
    def __init__(self, image: np.ndarray, timestamp: float, source_path: Optional[str] = None) -> None:
        self._image = image
        self._timestamp = timestamp
        self.source_path = source_path

    async def read(self) -> Tuple[np.ndarray, float]:
        return self._image, self._timestamp
