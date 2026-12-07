# Copyright © 2020, Joseph Berry, Rico Tabor (opendrop.dev@gmail.com)
# OpenDrop is released under the GNU GPL License. You are free to
# modify and distribute the code, but always under the same license
#
# Fill the pixel scale in automatically: the needle was measured in pixels by the
# feature extraction, and its real diameter was typed in millimetres.

import math

from opendrop.utility.diagnostics import log


class AutoPixelScale:
    """Keeps ``pixel_scale`` in sync with the needle box and the needle diameter.

    Trigger points: the detected needle width (the needle box was redrawn and the
    features were re-extracted) and the needle diameter being typed. The value is
    written for the image on screen, so every frame keeps its own calibration.
    """

    def __init__(self, features_service, features_params_factory, physical_params_factory) -> None:
        self._features_service = features_service
        self._physical_params_factory = physical_params_factory
        self._updating = False

        self._connections = [
            features_service.bn_last_features.on_changed.connect(self._update),
        ]

        # The needle box changes go through the factory's 'changed' signal.
        features_params_factory.connect('changed', lambda *_: self._update())

    def _update(self, *_) -> None:
        if self._updating:
            return

        features = self._features_service.bn_last_features.get()
        needle_px = getattr(features, 'needle_diameter', None)

        needle_m = self._physical_params_factory.needle_diameter

        if needle_px is None or not isinstance(needle_px, (int, float)):
            return
        if not math.isfinite(float(needle_px)) or float(needle_px) < 2:
            return
        if needle_m is None or not isinstance(needle_m, (int, float)):
            return
        if not math.isfinite(float(needle_m)) or float(needle_m) <= 0:
            return

        pixel_scale = float(needle_px) / float(needle_m)

        current = self._physical_params_factory.pixel_scale
        if isinstance(current, (int, float)) and math.isfinite(float(current)):
            # A value already on the image — typed by hand or measured before —
            # is left alone: overwriting it is what threw away a calibration the
            # user had just typed because the needle was measured again.
            if abs(pixel_scale - float(current)) <= 1e-6 * abs(float(current)):
                return

            # Any other value stays: it was typed by hand, or measured before the
            # needle box was redrawn. "From needle" is the explicit way to
            # recompute it.
            return

        self._updating = True
        try:
            self._physical_params_factory.pixel_scale = pixel_scale
            log('pixel scale automático: {:.1f} px/mm (agulha {:.1f} px / {:.3f} mm)'.format(
                pixel_scale / 1000.0, float(needle_px), float(needle_m) * 1000.0))
        except Exception:
            pass
        finally:
            self._updating = False
