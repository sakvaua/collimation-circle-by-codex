from __future__ import annotations

import json
import math
import sys
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from threading import Lock
from typing import Optional

from PySide6.QtCore import QPoint, QPointF, Qt, QThread, Signal, Slot
from PySide6.QtGui import QAction, QColor, QImage, QKeySequence, QPainter, QPen, QPolygonF, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QColorDialog,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSlider,
    QSplitter,
    QToolBar,
    QVBoxLayout,
    QWidget,
)


@dataclass
class CircleOverlay:
    label: str = "Circle"
    radius: float = 120.0
    thickness: float = 2.0
    color: str = "#00ff66"
    visible: bool = True


@dataclass
class SpiderVanes:
    enabled: bool = True
    vane_count: int = 4
    angle_degrees: float = 0.0
    length: float = 1000.0
    gap_radius: float = 0.0
    thickness: float = 2.0
    color: str = "#ffcc33"


@dataclass
class CameraSettings:
    gain: float = 0.0
    exposure: float = 10000.0
    binning2: bool = False
    backend: str = ""
    ascom_driver_id: str = ""


@dataclass
class Profile:
    center_x: float = 640.0
    center_y: float = 360.0
    camera_rotation_center_x: float = 640.0
    camera_rotation_center_y: float = 360.0
    center_offset_x: float = 0.0
    center_offset_y: float = 0.0
    has_camera_center_calibration: bool = False
    center_image_on_reticle: bool = False
    center_reticle_visible: bool = True
    overlay_opacity: float = 1.0
    circles: list[CircleOverlay] = field(default_factory=list)
    spider: SpiderVanes = field(default_factory=SpiderVanes)
    camera: CameraSettings = field(default_factory=CameraSettings)


class FrameSource(QThread):
    frame_ready = Signal(QImage)
    status = Signal(str)
    capabilities = Signal(object)

    def __init__(self, camera_settings: Optional[CameraSettings] = None) -> None:
        super().__init__()
        self._camera_lock = Lock()
        self._camera_settings = camera_settings or CameraSettings()
        self._camera_settings_dirty = True

    def set_camera_parameters(self, gain: float, exposure: float, binning2: bool = False) -> None:
        with self._camera_lock:
            self._camera_settings = CameraSettings(
                gain=gain,
                exposure=exposure,
                binning2=binning2,
                backend=self._camera_settings.backend,
                ascom_driver_id=self._camera_settings.ascom_driver_id,
            )
            self._camera_settings_dirty = True

    def _take_camera_parameters(self) -> Optional[CameraSettings]:
        with self._camera_lock:
            if not self._camera_settings_dirty:
                return None
            self._camera_settings_dirty = False
            return CameraSettings(
                gain=self._camera_settings.gain,
                exposure=self._camera_settings.exposure,
                binning2=self._camera_settings.binning2,
                backend=self._camera_settings.backend,
                ascom_driver_id=self._camera_settings.ascom_driver_id,
            )

    def stop(self) -> None:
        self.requestInterruption()
        self.wait(1500)

    def emit_status(self, message: str) -> None:
        self.status.emit(message)


class FallbackFrameSource(FrameSource):
    def run(self) -> None:
        self.emit_status("OpenCV not installed. Showing generated fallback frame.")
        tick = 0
        while not self.isInterruptionRequested():
            image = QImage(1280, 720, QImage.Format.Format_RGB888)
            image.fill(QColor("#111318"))
            painter = QPainter(image)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(QPen(QColor("#2f6f8f"), 1))
            for x in range(0, image.width(), 80):
                painter.drawLine(x, 0, x, image.height())
            for y in range(0, image.height(), 80):
                painter.drawLine(0, y, image.width(), y)
            painter.setPen(QPen(QColor("#e7e7e7"), 2))
            painter.drawText(24, 36, "Fallback frame - install opencv-python for webcam capture")
            painter.setPen(QPen(QColor("#c74848"), 3))
            cx = image.width() / 2 + math.sin(tick / 30) * 90
            cy = image.height() / 2 + math.cos(tick / 40) * 60
            painter.drawEllipse(QPointF(cx, cy), 18, 18)
            painter.end()
            self.frame_ready.emit(image)
            tick += 1
            time.sleep(1 / 30)


class OpenCVCameraSource(FrameSource):
    def __init__(self, index: int = 0, camera_settings: Optional[CameraSettings] = None) -> None:
        super().__init__(camera_settings)
        self.index = index

    def run(self) -> None:
        try:
            import cv2
        except Exception as exc:
            self.emit_status(f"OpenCV unavailable: {exc}")
            return

        cap = cv2.VideoCapture(self.index, cv2.CAP_DSHOW)
        if not cap.isOpened():
            self.emit_status(f"Could not open webcam index {self.index}.")
            return

        self.emit_status(f"Webcam {self.index} active.")
        while not self.isInterruptionRequested():
            settings = self._take_camera_parameters()
            if settings is not None:
                cap.set(cv2.CAP_PROP_GAIN, settings.gain)
                cap.set(cv2.CAP_PROP_EXPOSURE, settings.exposure)
                self.emit_status(f"Webcam {self.index} active. Gain {settings.gain:g}, exposure {settings.exposure:g}.")
            ok, frame = cap.read()
            if not ok:
                time.sleep(0.05)
                continue
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            h, w, channels = rgb.shape
            image = QImage(rgb.data, w, h, channels * w, QImage.Format.Format_RGB888).copy()
            self.frame_ready.emit(image)
        cap.release()


class BaslerCameraSource(FrameSource):
    def __init__(self, camera_settings: Optional[CameraSettings] = None) -> None:
        super().__init__(camera_settings)

    def run(self) -> None:
        try:
            from pypylon import pylon
        except Exception as exc:
            self.emit_status(f"pypylon unavailable: {exc}")
            return

        camera = None
        try:
            camera = pylon.InstantCamera(pylon.TlFactory.GetInstance().CreateFirstDevice())
            camera.Open()
            converter = pylon.ImageFormatConverter()
            converter.OutputPixelFormat = pylon.PixelType_RGB8packed
            converter.OutputBitAlignment = pylon.OutputBitAlignment_MsbAligned
            camera.StartGrabbing(pylon.GrabStrategy_LatestImageOnly)
            self.emit_status(f"Basler active: {camera.GetDeviceInfo().GetModelName()}")

            while not self.isInterruptionRequested() and camera.IsGrabbing():
                settings = self._take_camera_parameters()
                if settings is not None:
                    self._apply_basler_settings(camera, settings)
                grab = camera.RetrieveResult(500, pylon.TimeoutHandling_Return)
                if not grab or not grab.GrabSucceeded():
                    continue
                converted = converter.Convert(grab)
                arr = converted.GetArray()
                h, w, channels = arr.shape
                image = QImage(arr.data, w, h, channels * w, QImage.Format.Format_RGB888).copy()
                self.frame_ready.emit(image)
                grab.Release()
        except Exception as exc:
            self.emit_status(f"Basler error: {exc}")
        finally:
            if camera is not None and camera.IsOpen():
                camera.Close()

    def _apply_basler_settings(self, camera, settings: CameraSettings) -> None:
        messages = []
        try:
            from pypylon import genicam
            node_map = camera.GetNodeMap()
            self._set_enum_off(node_map, genicam, "GainAuto")
            gain_value = self._set_first_writable_number(node_map, genicam, ("Gain", "GainRaw"), settings.gain)
            messages.append(f"gain {gain_value:g}")
        except Exception as exc:
            messages.append(f"gain not applied: {exc}")

        try:
            from pypylon import genicam
            node_map = camera.GetNodeMap()
            self._set_enum_off(node_map, genicam, "ExposureAuto")
            exposure_value = self._set_first_writable_number(
                node_map,
                genicam,
                ("ExposureTime", "ExposureTimeAbs", "ExposureTimeRaw"),
                settings.exposure,
            )
            messages.append(f"exposure {exposure_value:g} us")
        except Exception as exc:
            messages.append(f"exposure not applied: {exc}")

        if messages:
            self.emit_status(f"Basler active. {', '.join(messages)}.")

    def _set_enum_off(self, node_map, genicam, name: str) -> None:
        node = node_map.GetNode(name)
        if node and self._is_writable(genicam, node):
            node.SetValue("Off")

    def _set_first_writable_number(self, node_map, genicam, names: tuple[str, ...], value: float) -> float:
        for name in names:
            node = node_map.GetNode(name)
            if not node or not self._is_writable(genicam, node):
                continue
            adjusted = value
            if hasattr(node, "GetMin"):
                adjusted = max(node.GetMin(), adjusted)
            if hasattr(node, "GetMax"):
                adjusted = min(node.GetMax(), adjusted)
            try:
                inc = node.GetInc() if hasattr(node, "GetInc") else None
            except Exception:
                inc = None
            if inc:
                minimum = node.GetMin() if hasattr(node, "GetMin") else 0
                adjusted = minimum + round((adjusted - minimum) / inc) * inc
            try:
                node.SetValue(adjusted)
            except TypeError:
                adjusted = int(round(adjusted))
                node.SetValue(adjusted)
            return float(adjusted)
        raise RuntimeError(f"no writable node found in {', '.join(names)}")

    def _is_writable(self, genicam, node) -> bool:
        if hasattr(genicam, "IsWritable"):
            return bool(genicam.IsWritable(node))
        if hasattr(node, "IsWritable"):
            return bool(node.IsWritable())
        try:
            access_mode = node.GetAccessMode()
            writable_modes = {
                getattr(genicam, "RW", None),
                getattr(genicam, "WO", None),
            }
            return access_mode in writable_modes
        except Exception:
            return False


class ASCOMCameraSource(FrameSource):
    def __init__(self, driver_id: str, camera_settings: Optional[CameraSettings] = None) -> None:
        super().__init__(camera_settings)
        self.driver_id = driver_id
        self._exposure_seconds = max(0.001, (camera_settings or CameraSettings()).exposure / 1_000_000)
        self._supports_2x_binning = False
        self._binning2 = bool((camera_settings or CameraSettings()).binning2)
        self._binning_changed_at = 0.0

    def run(self) -> None:
        try:
            import pythoncom
            import win32com.client
        except Exception as exc:
            self.emit_status(f"ASCOM unavailable: install pywin32. {exc}")
            return

        camera = None
        pythoncom.CoInitialize()
        try:
            camera = win32com.client.Dispatch(self.driver_id)
            camera.Connected = True
            name = self._read_property(camera, "Name", self.driver_id)
            self._supports_2x_binning = self._ascom_supports_2x_binning(camera)
            self.capabilities.emit({"ascom_binning2_available": self._supports_2x_binning})
            self._apply_ascom_binning(camera, False)
            self.emit_status(f"ASCOM active: {name}")

            while not self.isInterruptionRequested():
                settings = self._take_camera_parameters()
                if settings is not None:
                    self._apply_ascom_settings(camera, settings)

                exposure = self._bounded_exposure(camera, self._exposure_seconds)
                try:
                    camera.StartExposure(exposure, True)
                except Exception as exc:
                    self.emit_status(
                        f"ASCOM exposure start failed after {self._binning_label()} binning, "
                        f"{exposure:.4f} s: {self._format_exception(exc)}; "
                        f"{self._ascom_camera_debug(camera)}"
                    )
                    time.sleep(0.2)
                    continue

                started_at = time.monotonic()
                timeout_at = started_at + self._ascom_frame_timeout(exposure)
                while not self.isInterruptionRequested():
                    settings = self._take_camera_parameters()
                    if settings is not None:
                        previous_exposure = self._exposure_seconds
                        previous_binning = self._binning2
                        self._apply_ascom_settings(camera, settings)
                        if abs(previous_exposure - self._exposure_seconds) > 0.000001 or previous_binning != self._binning2:
                            self._stop_ascom_exposure(camera)
                            break
                    if bool(camera.ImageReady):
                        break
                    if self._binning2 and time.monotonic() > timeout_at:
                        self._handle_ascom_timeout(camera, exposure)
                        break
                    time.sleep(0.001)

                if self.isInterruptionRequested():
                    self._stop_ascom_exposure(camera)
                    break
                if not bool(camera.ImageReady):
                    continue

                try:
                    image = self._image_array_to_qimage(
                        camera.ImageArray,
                        int(self._read_property(camera, "CameraXSize", 0)),
                        int(self._read_property(camera, "CameraYSize", 0)),
                    )
                except Exception as exc:
                    self.emit_status(f"ASCOM frame conversion failed: {exc}")
                    time.sleep(0.05)
                    continue
                self.frame_ready.emit(image)
        except Exception as exc:
            self.emit_status(f"ASCOM error: {exc}")
        finally:
            if camera is not None:
                self._stop_ascom_exposure(camera)
                try:
                    camera.Connected = False
                except Exception:
                    pass
            pythoncom.CoUninitialize()

    def _apply_ascom_settings(self, camera, settings: CameraSettings) -> None:
        messages = []
        self._exposure_seconds = max(0.001, settings.exposure / 1_000_000)
        binning_message = self._apply_ascom_binning(camera, settings.binning2)
        try:
            gain = self._bounded_gain(camera, settings.gain)
            camera.Gain = int(round(gain))
            if abs(gain - settings.gain) > 0.000001:
                messages.append(f"gain {gain:g} (clamped from {settings.gain:g})")
            else:
                messages.append(f"gain {gain:g}")
        except Exception as exc:
            messages.append(f"gain not applied: {exc}")
        messages.append(f"exposure {self._exposure_seconds:.4f} s")
        if binning_message:
            messages.append(binning_message)
        self.emit_status(f"ASCOM active. {', '.join(messages)}.")

    def _set_ascom_number(self, camera, name: str, value: float) -> None:
        try:
            setattr(camera, name, value)
        except TypeError:
            setattr(camera, name, int(round(value)))

    def _bounded_exposure(self, camera, exposure_seconds: float) -> float:
        minimum = self._read_property(camera, "ExposureMin", None)
        maximum = self._read_property(camera, "ExposureMax", None)
        if minimum is not None:
            exposure_seconds = max(float(minimum), exposure_seconds)
        if maximum is not None:
            exposure_seconds = min(float(maximum), exposure_seconds)
        return max(0.001, exposure_seconds)

    def _bounded_gain(self, camera, gain: float) -> float:
        minimum = self._read_property(camera, "GainMin", None)
        maximum = self._read_property(camera, "GainMax", None)
        if minimum is None or maximum is None:
            gains = self._read_property(camera, "Gains", None)
            gains_count = self._collection_count(gains)
            if gains_count:
                minimum = 0
                maximum = gains_count - 1
        if minimum is not None:
            gain = max(float(minimum), gain)
        if maximum is not None:
            gain = min(float(maximum), gain)
        return gain

    def _ascom_supports_2x_binning(self, camera) -> bool:
        try:
            return int(camera.MaxBinX) >= 2 and int(camera.MaxBinY) >= 2
        except Exception:
            return False

    def _apply_ascom_binning(self, camera, requested_binning2: bool) -> str:
        if requested_binning2 and not self._supports_2x_binning:
            requested_binning2 = False
        bin_value = 2 if requested_binning2 else 1
        try:
            current_binx = int(self._read_property(camera, "BinX", bin_value))
            current_biny = int(self._read_property(camera, "BinY", bin_value))
            if current_binx == bin_value and current_biny == bin_value:
                self._binning2 = requested_binning2
                return ""
            self._stop_ascom_exposure(camera)
            if int(self._read_property(camera, "BinX", bin_value)) != bin_value:
                camera.BinX = bin_value
            if int(self._read_property(camera, "BinY", bin_value)) != bin_value:
                camera.BinY = bin_value
            self._reset_ascom_roi(camera, bin_value)
            self._binning2 = requested_binning2
            self._binning_changed_at = time.monotonic()
            return f"{'2x' if requested_binning2 else '1x'} binning; {self._ascom_camera_debug(camera)}"
        except Exception as exc:
            self._binning2 = False
            try:
                camera.BinX = 1
                camera.BinY = 1
                self._reset_ascom_roi(camera, 1)
            except Exception:
                pass
            return f"binning not applied: {self._format_exception(exc)}"

    def _read_property(self, obj, name: str, default):
        try:
            return getattr(obj, name)
        except Exception:
            return default

    def _collection_count(self, collection) -> Optional[int]:
        if collection is None:
            return None
        try:
            return len(collection)
        except Exception:
            pass
        try:
            return int(collection.Count)
        except Exception:
            pass
        try:
            return len(list(collection))
        except Exception:
            return None

    def _handle_ascom_timeout(self, camera, exposure: float) -> None:
        self._stop_ascom_exposure(camera)
        if self._binning2:
            self._reset_ascom_roi(camera, 2)
            self.emit_status(f"ASCOM frame timed out after {exposure:.4f} s; retrying 2x2 binned ROI; {self._ascom_camera_debug(camera)}")
            return
        self.emit_status(f"ASCOM frame timed out after {exposure:.4f} s; exposure aborted.")

    def _abort_ascom_exposure(self, camera) -> None:
        try:
            camera.AbortExposure()
        except Exception:
            pass

    def _stop_ascom_exposure_command(self, camera) -> None:
        try:
            camera.StopExposure()
        except Exception:
            pass

    def _stop_ascom_exposure(self, camera) -> None:
        try:
            if bool(self._read_property(camera, "CameraState", 0)):
                self._abort_ascom_exposure(camera)
                self._stop_ascom_exposure_command(camera)
        except Exception:
            self._abort_ascom_exposure(camera)
            self._stop_ascom_exposure_command(camera)
        for _ in range(100):
            try:
                if int(self._read_property(camera, "CameraState", 0)) == 0:
                    return
            except Exception:
                return
            time.sleep(0.01)

    def _reset_ascom_roi(self, camera, bin_value: int) -> None:
        full_width = self._read_property(camera, "CameraXSize", None)
        full_height = self._read_property(camera, "CameraYSize", None)
        if full_width is None or full_height is None:
            return
        width = max(1, int(full_width) // max(1, bin_value))
        height = max(1, int(full_height) // max(1, bin_value))
        try:
            camera.StartX = 0
        except Exception:
            pass
        try:
            camera.StartY = 0
        except Exception:
            pass
        try:
            camera.NumX = width
        except Exception:
            pass
        try:
            camera.NumY = height
        except Exception:
            pass

    def _binning_label(self) -> str:
        return "2x2" if self._binning2 else "1x1"

    def _ascom_frame_timeout(self, exposure: float) -> float:
        base_timeout = max(exposure + 5.0, exposure * 3.0, 2.0)
        if self._binning2 and time.monotonic() - self._binning_changed_at < 30:
            return max(base_timeout, 20.0)
        return base_timeout

    def _ascom_camera_debug(self, camera) -> str:
        fields = [
            "BinX",
            "BinY",
            "MaxBinX",
            "MaxBinY",
            "StartX",
            "StartY",
            "NumX",
            "NumY",
            "CameraXSize",
            "CameraYSize",
            "CameraState",
            "ImageReady",
        ]
        parts = []
        for field in fields:
            value = self._read_property(camera, field, None)
            if value is not None:
                parts.append(f"{field}={value}")
        return ", ".join(parts) if parts else "no ASCOM camera debug properties available"

    def _format_exception(self, exc: Exception) -> str:
        text = str(exc).strip()
        if text:
            return text
        return exc.__class__.__name__

    def _image_array_to_qimage(self, data, width: int, height: int) -> QImage:
        try:
            import numpy as np
        except Exception as exc:
            raise RuntimeError(f"numpy unavailable: {exc}") from exc

        arr = np.asarray(data)
        if arr.ndim == 3:
            arr = arr[:, :, :3]
            if arr.shape[0] == 3 and arr.shape[-1] != 3:
                arr = np.moveaxis(arr, 0, -1)
            arr = self._normalize_to_uint8(arr)
            arr = np.ascontiguousarray(arr)
            h, w, channels = arr.shape
            return QImage(arr.data, w, h, channels * w, QImage.Format.Format_RGB888).copy()

        if arr.ndim != 2:
            raise RuntimeError(f"unsupported ASCOM image dimensions: {arr.shape}")
        if width > 0 and height > 0 and arr.shape == (width, height):
            arr = arr.T
        arr = self._normalize_to_uint8(arr)
        arr = np.ascontiguousarray(arr)
        h, w = arr.shape
        return QImage(arr.data, w, h, w, QImage.Format.Format_Grayscale8).copy()

    def _normalize_to_uint8(self, arr):
        import numpy as np

        arr = np.asarray(arr)
        if arr.dtype == np.uint8:
            return arr
        arr = arr.astype(np.float32)
        finite = np.isfinite(arr)
        if not finite.any():
            return np.zeros(arr.shape, dtype=np.uint8)
        minimum = float(arr[finite].min())
        maximum = float(arr[finite].max())
        if maximum <= minimum:
            return np.zeros(arr.shape, dtype=np.uint8)
        arr = (arr - minimum) * (255.0 / (maximum - minimum))
        return np.clip(arr, 0, 255).astype(np.uint8)


class RotationCenterCalibrator:
    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.prev_gray = None
        self.prev_points = None
        self.tracks: list[list[tuple[float, float]]] = []
        self.completed_tracks: list[list[tuple[float, float]]] = []
        self.frames = 0
        self.last_status = "Ready."

    def add_frame(self, image: QImage) -> str:
        try:
            import cv2
            import numpy as np
        except Exception as exc:
            raise RuntimeError(f"OpenCV calibration dependencies unavailable: {exc}") from exc

        gray = self._qimage_to_gray(image)
        if self.prev_gray is None or self.prev_points is None:
            points = cv2.goodFeaturesToTrack(
                gray,
                maxCorners=250,
                qualityLevel=0.01,
                minDistance=20,
                blockSize=7,
            )
            if points is None or len(points) < 8:
                self.last_status = "Not enough trackable features. Try a sharper or higher-contrast view."
                return self.last_status
            self.prev_gray = gray
            self.prev_points = points.astype(np.float32)
            self.tracks = [[(float(point[0][0]), float(point[0][1]))] for point in self.prev_points]
            self.frames = 1
            self.last_status = f"Tracking {len(self.tracks)} features. Rotate the camera slowly."
            return self.last_status

        next_points, status, _ = cv2.calcOpticalFlowPyrLK(
            self.prev_gray,
            gray,
            self.prev_points,
            None,
            winSize=(21, 21),
            maxLevel=3,
            criteria=(cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 30, 0.01),
        )
        if next_points is None or status is None:
            self.last_status = "Feature tracking failed. Try restarting calibration."
            return self.last_status

        good_status = status.reshape(-1).astype(bool)
        new_tracks = []
        new_points = []
        for track, point, good in zip(self.tracks, next_points.reshape(-1, 2), good_status):
            if not good:
                if len(track) >= 15:
                    self.completed_tracks.append(track)
                continue
            x, y = float(point[0]), float(point[1])
            if not np.isfinite(x) or not np.isfinite(y):
                continue
            track.append((x, y))
            new_tracks.append(track)
            new_points.append([[x, y]])

        self.frames += 1
        self.prev_gray = gray
        if new_points:
            self.prev_points = np.asarray(new_points, dtype=np.float32)
            self.tracks = new_tracks
        else:
            self.prev_points = None
            self.tracks = []

        longest = max((len(track) for track in self.tracks), default=0)
        self.last_status = (
            f"Frames: {self.frames}. Active tracks: {len(self.tracks)}. "
            f"Saved tracks: {len(self.completed_tracks)}. Longest active track: {longest} frames."
        )
        return self.last_status

    def finish(self) -> dict:
        import numpy as np

        accepted = self._accepted_track_fits(min_track_length=15, min_coverage=1.0)
        if len(accepted) < 3:
            raise RuntimeError(
                "Calibration needs at least 3 stable rotating feature tracks. "
                "Try rotating more slowly, using more image contrast, or recording longer."
            )

        center_array = np.asarray([(item["center_x"], item["center_y"]) for item in accepted], dtype=np.float64)
        median = np.median(center_array, axis=0)
        distances = np.linalg.norm(center_array - median, axis=1)
        median_distance = float(np.median(distances))
        mad = float(np.median(np.abs(distances - median_distance)))
        threshold = max(10.0, median_distance + 3 * max(mad, 1.0))
        inliers = distances <= threshold
        if int(inliers.sum()) < 3:
            raise RuntimeError("Tracked feature centers disagree too much. Try repeating the calibration.")

        inlier_centers = center_array[inliers]
        inlier_residuals = np.asarray([item["rms"] for item in accepted], dtype=np.float64)[inliers]
        inlier_radii = np.asarray([item["radius"] for item in accepted], dtype=np.float64)[inliers]
        inlier_coverages = np.asarray([item["coverage"] for item in accepted], dtype=np.float64)[inliers]
        return {
            "x": float(inlier_centers[:, 0].mean()),
            "y": float(inlier_centers[:, 1].mean()),
            "tracks_used": int(inliers.sum()),
            "tracks_total": len(accepted),
            "mean_residual": float(inlier_residuals.mean()),
            "mean_radius": float(inlier_radii.mean()),
            "mean_coverage_degrees": float(np.degrees(inlier_coverages.mean())),
            "frames": self.frames,
        }

    def preview(self, max_tracks: int = 12) -> dict:
        import numpy as np

        accepted = self._accepted_track_fits(min_track_length=10, min_coverage=0.35)
        live_center = None
        quality = None
        if len(accepted) >= 3:
            centers = np.asarray([(item["center_x"], item["center_y"]) for item in accepted], dtype=np.float64)
            live_center = (float(np.median(centers[:, 0])), float(np.median(centers[:, 1])))
            quality = {
                "accepted_tracks": len(accepted),
                "mean_residual": float(np.mean([item["rms"] for item in accepted])),
                "mean_coverage_degrees": float(np.degrees(np.mean([item["coverage"] for item in accepted]))),
            }

        fit_by_id = {item["track_id"]: item for item in accepted}
        preview_tracks = []
        active_tracks = sorted(self.tracks, key=len, reverse=True)[:max_tracks]
        for index, track in enumerate(active_tracks):
            if len(track) < 2:
                continue
            fit = fit_by_id.get(id(track))
            arc_points = []
            if fit is not None:
                arc_points = self._circle_arc_points(track, fit["center_x"], fit["center_y"], fit["radius"])
            preview_tracks.append(
                {
                    "points": track[-120:],
                    "arc_points": arc_points,
                    "accepted": fit is not None,
                    "rms": fit["rms"] if fit is not None else None,
                    "length": len(track),
                }
            )

        return {
            "tracks": preview_tracks,
            "center": live_center,
            "quality": quality,
            "frames": self.frames,
            "active_tracks": len(self.tracks),
            "saved_tracks": len(self.completed_tracks),
        }

    def _accepted_track_fits(self, min_track_length: int, min_coverage: float) -> list[dict]:
        import numpy as np

        centers = []
        accepted = []
        source_tracks = self.completed_tracks + self.tracks
        for track in source_tracks:
            if len(track) < min_track_length:
                continue
            points = np.asarray(track, dtype=np.float64)
            displacement = np.linalg.norm(points - points[0], axis=1).max()
            if displacement < 8:
                continue
            fit = self._fit_circle(points)
            if fit is None:
                continue
            cx, cy, radius, rms = fit
            if radius < 5 or rms > max(5.0, radius * 0.08):
                continue
            angles = np.unwrap(np.arctan2(points[:, 1] - cy, points[:, 0] - cx))
            coverage = float(angles.max() - angles.min())
            if coverage < min_coverage:
                continue
            centers.append((cx, cy))
            accepted.append(
                {
                    "track_id": id(track),
                    "center_x": cx,
                    "center_y": cy,
                    "radius": radius,
                    "rms": rms,
                    "coverage": coverage,
                    "length": len(track),
                }
            )
        return accepted

    def _circle_arc_points(self, track: list[tuple[float, float]], cx: float, cy: float, radius: float) -> list[tuple[float, float]]:
        import numpy as np

        points = np.asarray(track, dtype=np.float64)
        angles = np.unwrap(np.arctan2(points[:, 1] - cy, points[:, 0] - cx))
        if len(angles) < 2:
            return []
        samples = np.linspace(float(angles.min()), float(angles.max()), min(120, max(24, len(track))))
        return [(float(cx + np.cos(angle) * radius), float(cy + np.sin(angle) * radius)) for angle in samples]

    def _fit_circle(self, points):
        import numpy as np

        x = points[:, 0]
        y = points[:, 1]
        matrix = np.column_stack((2 * x, 2 * y, np.ones_like(x)))
        rhs = x * x + y * y
        try:
            cx, cy, c = np.linalg.lstsq(matrix, rhs, rcond=None)[0]
        except Exception:
            return None
        radius_squared = c + cx * cx + cy * cy
        if radius_squared <= 0:
            return None
        radius = float(np.sqrt(radius_squared))
        distances = np.sqrt((x - cx) ** 2 + (y - cy) ** 2)
        rms = float(np.sqrt(np.mean((distances - radius) ** 2)))
        return float(cx), float(cy), radius, rms

    def _qimage_to_gray(self, image: QImage):
        import cv2
        import numpy as np

        rgb = image.convertToFormat(QImage.Format.Format_RGB888)
        width = rgb.width()
        height = rgb.height()
        bytes_per_line = rgb.bytesPerLine()
        arr = np.frombuffer(rgb.bits(), dtype=np.uint8).reshape((height, bytes_per_line))
        arr = arr[:, : width * 3].reshape((height, width, 3))
        return cv2.cvtColor(arr, cv2.COLOR_RGB2GRAY)


class VideoCanvas(QWidget):
    selection_changed = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self.frame: Optional[QImage] = None
        self.center_x = 640.0
        self.center_y = 360.0
        self.camera_rotation_center_x = 640.0
        self.camera_rotation_center_y = 360.0
        self.center_offset_x = 0.0
        self.center_offset_y = 0.0
        self.has_camera_center_calibration = False
        self.center_image_on_reticle = False
        self.center_reticle_visible = True
        self.overlay_opacity = 1.0
        self.circles: list[CircleOverlay] = []
        self.spider = SpiderVanes()
        self.calibration_preview: Optional[dict] = None
        self.selected_index = -1
        self.scale = 1.0
        self.offset = QPointF(0, 0)
        self._last_pos: Optional[QPoint] = None
        self._dragging_center = False
        self._panning = False

    def set_frame(self, frame: QImage) -> None:
        first = self.frame is None
        self.frame = frame
        if first and not self.has_camera_center_calibration:
            self.set_camera_rotation_center(frame.width() / 2, frame.height() / 2, calibrated=False, preserve_reticle=True)
        if first:
            self.fit_to_view()
        self.update()

    def set_reticle_center(self, x: float, y: float) -> None:
        self.center_x = x
        self.center_y = y
        self.center_offset_x = self.center_x - self.camera_rotation_center_x
        self.center_offset_y = self.center_y - self.camera_rotation_center_y

    def set_camera_rotation_center(self, x: float, y: float, calibrated: bool, preserve_reticle: bool = True) -> None:
        old_center_x = self.center_x
        old_center_y = self.center_y
        self.camera_rotation_center_x = x
        self.camera_rotation_center_y = y
        self.has_camera_center_calibration = calibrated
        if preserve_reticle:
            self.center_offset_x = old_center_x - self.camera_rotation_center_x
            self.center_offset_y = old_center_y - self.camera_rotation_center_y
        self.center_x = self.camera_rotation_center_x + self.center_offset_x
        self.center_y = self.camera_rotation_center_y + self.center_offset_y

    def clear_camera_center_calibration(self) -> None:
        if self.frame:
            x = self.frame.width() / 2
            y = self.frame.height() / 2
        else:
            x = 640.0
            y = 360.0
        self.set_camera_rotation_center(x, y, calibrated=False, preserve_reticle=True)

    def fit_to_view(self) -> None:
        if not self.frame or self.frame.isNull():
            return
        sx = self.width() / self.frame.width()
        sy = self.height() / self.frame.height()
        self.scale = min(sx, sy)
        self.offset = QPointF(
            (self.width() - self.frame.width() * self.scale) / 2,
            (self.height() - self.frame.height() * self.scale) / 2,
        )
        self.update()

    def center_view_on_reticle(self) -> None:
        self.offset = QPointF(
            self.width() / 2 - self.center_x * self.scale,
            self.height() / 2 - self.center_y * self.scale,
        )
        self.update()

    def screen_to_world(self, point: QPoint | QPointF) -> QPointF:
        return QPointF((point.x() - self.offset.x()) / self.scale, (point.y() - self.offset.y()) / self.scale)

    def world_to_screen(self, point: QPointF) -> QPointF:
        return QPointF(point.x() * self.scale + self.offset.x(), point.y() * self.scale + self.offset.y())

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#080a0d"))
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        painter.save()
        painter.translate(self.offset)
        painter.scale(self.scale, self.scale)
        if self.frame:
            painter.drawImage(0, 0, self.frame)
        self._draw_calibration_preview(painter)
        painter.setOpacity(max(0.0, min(1.0, self.overlay_opacity)))
        self._draw_spider(painter)
        for idx, circle in enumerate(self.circles):
            if not circle.visible:
                continue
            color = QColor(circle.color)
            if idx == self.selected_index:
                color = color.lighter(135)
            painter.setPen(QPen(color, max(circle.thickness / self.scale, 0.5)))
            center = QPointF(self.center_x, self.center_y)
            painter.drawEllipse(center, circle.radius, circle.radius)
        self._draw_center_reticle(painter)
        painter.restore()

        painter.setPen(QColor("#d5d7dc"))
        painter.drawText(12, self.height() - 14, f"Zoom {self.scale:.2f}x")

    def set_calibration_preview(self, preview: Optional[dict]) -> None:
        self.calibration_preview = preview
        self.update()

    def _draw_calibration_preview(self, painter: QPainter) -> None:
        if not self.calibration_preview:
            return
        preview = self.calibration_preview
        track_pen = QPen(QColor(255, 198, 41, 210), max(1.5 / self.scale, 0.5))
        accepted_track_pen = QPen(QColor(255, 235, 120, 230), max(2.0 / self.scale, 0.5))
        fit_pen = QPen(QColor(78, 220, 125, 230), max(1.4 / self.scale, 0.5))
        center_pen = QPen(QColor(0, 220, 255, 245), max(2.0 / self.scale, 0.5))

        for track in preview.get("tracks", []):
            points = track.get("points", [])
            if len(points) >= 2:
                painter.setPen(accepted_track_pen if track.get("accepted") else track_pen)
                painter.drawPolyline(QPolygonF([QPointF(x, y) for x, y in points]))
            arc_points = track.get("arc_points", [])
            if len(arc_points) >= 2:
                painter.setPen(fit_pen)
                painter.drawPolyline(QPolygonF([QPointF(x, y) for x, y in arc_points]))

        center = preview.get("center")
        if center is not None:
            x, y = center
            size = 14 / self.scale
            painter.setPen(center_pen)
            painter.drawEllipse(QPointF(x, y), size, size)
            painter.drawLine(QPointF(x - size * 1.4, y), QPointF(x + size * 1.4, y))
            painter.drawLine(QPointF(x, y - size * 1.4), QPointF(x, y + size * 1.4))

    def _draw_center_reticle(self, painter: QPainter) -> None:
        if not self.center_reticle_visible:
            return
        painter.setPen(QPen(QColor("#ffffff"), max(1.5 / self.scale, 0.5)))
        painter.drawLine(QPointF(self.center_x - 8 / self.scale, self.center_y), QPointF(self.center_x + 8 / self.scale, self.center_y))
        painter.drawLine(QPointF(self.center_x, self.center_y - 8 / self.scale), QPointF(self.center_x, self.center_y + 8 / self.scale))

    def wheelEvent(self, event) -> None:
        old_world = QPointF(self.center_x, self.center_y) if self.center_image_on_reticle else self.screen_to_world(event.position())
        factor = 1.15 if event.angleDelta().y() > 0 else 1 / 1.15
        self.scale = max(0.05, min(20.0, self.scale * factor))
        if self.center_image_on_reticle:
            self.center_view_on_reticle()
            return
        self.offset = QPointF(event.position().x() - old_world.x() * self.scale, event.position().y() - old_world.y() * self.scale)
        self.update()

    def mousePressEvent(self, event) -> None:
        self.setFocus()
        self._last_pos = event.pos()
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging_center = True
        elif event.button() in (Qt.MouseButton.MiddleButton, Qt.MouseButton.RightButton):
            self._panning = True

    def mouseMoveEvent(self, event) -> None:
        if self._last_pos is None:
            return
        if self._dragging_center:
            delta = event.pos() - self._last_pos
            self.set_reticle_center(self.center_x + delta.x() / self.scale, self.center_y + delta.y() / self.scale)
            self.selection_changed.emit()
            if self.center_image_on_reticle:
                self.center_view_on_reticle()
            else:
                self.update()
        elif self._panning:
            delta = event.pos() - self._last_pos
            self.offset += QPointF(delta.x(), delta.y())
            self.update()
        self._last_pos = event.pos()

    def mouseReleaseEvent(self, event) -> None:
        self._dragging_center = False
        self._panning = False
        self._last_pos = None

    def keyPressEvent(self, event) -> None:
        step = 10 if event.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1
        if event.key() == Qt.Key.Key_Left:
            self.set_reticle_center(self.center_x - step, self.center_y)
        elif event.key() == Qt.Key.Key_Right:
            self.set_reticle_center(self.center_x + step, self.center_y)
        elif event.key() == Qt.Key.Key_Up:
            self.set_reticle_center(self.center_x, self.center_y - step)
        elif event.key() == Qt.Key.Key_Down:
            self.set_reticle_center(self.center_x, self.center_y + step)
        elif event.key() in (Qt.Key.Key_Plus, Qt.Key.Key_Equal):
            if self.selected_index < 0:
                return
            circle = self.circles[self.selected_index]
            circle.radius += step
        elif event.key() == Qt.Key.Key_Minus:
            if self.selected_index < 0:
                return
            circle = self.circles[self.selected_index]
            circle.radius = max(1, circle.radius - step)
        elif event.key() == Qt.Key.Key_R:
            self.fit_to_view()
            return
        else:
            super().keyPressEvent(event)
            return
        self.selection_changed.emit()
        self.update()

    def _draw_spider(self, painter: QPainter) -> None:
        if not self.spider.enabled or self.spider.vane_count <= 0:
            return
        painter.setPen(QPen(QColor(self.spider.color), max(self.spider.thickness / self.scale, 0.5)))
        center = QPointF(self.center_x, self.center_y)
        angle_step = 360.0 / self.spider.vane_count
        for index in range(self.spider.vane_count):
            angle = math.radians(self.spider.angle_degrees + index * angle_step)
            dx = math.cos(angle)
            dy = math.sin(angle)
            gap = max(0.0, self.spider.gap_radius)
            length = max(gap, self.spider.length)
            painter.drawLine(
                QPointF(center.x() + dx * gap, center.y() + dy * gap),
                QPointF(center.x() + dx * length, center.y() + dy * length),
            )


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Collimation Circle by Codex")
        self.resize(1300, 820)
        self.config_path = Path(__file__).with_name("params.cfg")

        self.canvas = VideoCanvas()
        self.canvas.selection_changed.connect(self.sync_editor)
        self.source: Optional[FrameSource] = None
        self.camera_settings = CameraSettings()
        self._syncing_camera_controls = False
        self._binning2_available = False

        self.list_widget = QListWidget()
        self.list_widget.currentRowChanged.connect(self.select_circle)
        self.list_widget.itemChanged.connect(self.circle_visibility_changed)

        self.gain_spin, self.gain_slider, gain_control = self._camera_control(0, 100, 0.1)
        self.exposure_spin, self.exposure_slider, exposure_control = self._camera_control(0, 100000, 1)
        self.binning2_check = QCheckBox("2x binning")
        self.binning2_check.setVisible(False)
        self.binning2_check.stateChanged.connect(self.apply_camera_editor)

        self.center_x_spin = self._float_spin(-100000, 100000, 1)
        self.center_y_spin = self._float_spin(-100000, 100000, 1)
        self.rotation_center_x_spin = self._float_spin(-100000, 100000, 1)
        self.rotation_center_y_spin = self._float_spin(-100000, 100000, 1)
        self.rotation_center_x_spin.setReadOnly(True)
        self.rotation_center_y_spin.setReadOnly(True)
        self.calibration_status_label = QLabel("Calibration: image center")
        self.calibrate_center_button = QPushButton("Calibrate Center")
        self.clear_calibration_button = QPushButton("Clear Calibration")
        self.calibrate_center_button.clicked.connect(self.open_center_calibration_dialog)
        self.clear_calibration_button.clicked.connect(self.clear_camera_center_calibration)
        self.calibration_dialog: Optional[QDialog] = None
        self.calibration_status_dialog_label: Optional[QLabel] = None
        self.calibration_active = False
        self.rotation_calibrator: Optional[RotationCenterCalibrator] = None
        self.center_image_check = QCheckBox("Center image on reticle")
        self.center_reticle_visible_check = QCheckBox("Show center reticle")
        self.spider_visible_check = QCheckBox("Show spider vanes")
        self.opacity_spin = self._float_spin(0, 1, 0.05)
        self.spider_count_spin = self._float_spin(0, 16, 1)
        self.spider_angle_spin = self._float_spin(-360, 360, 1)
        self.spider_length_spin = self._float_spin(0, 100000, 10)
        self.spider_gap_spin = self._float_spin(0, 100000, 1)
        self.spider_thickness_spin = self._float_spin(0.5, 50, 0.5)
        self.spider_color_button = QPushButton("Color")

        self.label_edit = QLineEdit()
        self.radius_spin = self._float_spin(1, 100000, 1)
        self.thickness_spin = self._float_spin(0.5, 50, 0.5)
        self.color_button = QPushButton("Color")

        for spin in (
            self.center_x_spin,
            self.center_y_spin,
            self.opacity_spin,
            self.spider_count_spin,
            self.spider_angle_spin,
            self.spider_length_spin,
            self.spider_gap_spin,
            self.spider_thickness_spin,
        ):
            spin.valueChanged.connect(self.apply_global_editor)
        self.center_image_check.stateChanged.connect(self.apply_global_editor)
        self.center_reticle_visible_check.stateChanged.connect(self.apply_global_editor)
        self.spider_visible_check.stateChanged.connect(self.apply_global_editor)
        self.spider_color_button.clicked.connect(self.pick_spider_color)

        self.label_edit.editingFinished.connect(self.apply_editor)
        for spin in (self.radius_spin, self.thickness_spin):
            spin.valueChanged.connect(self.apply_editor)
        self.color_button.clicked.connect(self.pick_color)

        side = QWidget()
        side_layout = QVBoxLayout(side)
        side_layout.addWidget(QLabel("Overlays"))
        side_layout.addWidget(self.list_widget)
        add_button = QPushButton("Add Circle")
        delete_button = QPushButton("Delete")
        add_button.clicked.connect(self.add_circle)
        delete_button.clicked.connect(self.delete_circle)
        side_layout.addWidget(add_button)
        side_layout.addWidget(delete_button)

        circle_form = QFormLayout()
        circle_form.addRow("Label", self.label_edit)
        circle_form.addRow("Radius", self.radius_spin)
        circle_form.addRow("Thickness", self.thickness_spin)
        circle_form.addRow("Color", self.color_button)
        side_layout.addWidget(self._section_label("Selected Circle"))
        side_layout.addLayout(circle_form)

        global_form = QFormLayout()
        global_form.addRow("", self.center_image_check)
        global_form.addRow("", self.center_reticle_visible_check)
        global_form.addRow("", self.spider_visible_check)
        global_form.addRow("Center X", self.center_x_spin)
        global_form.addRow("Center Y", self.center_y_spin)
        global_form.addRow("Rotation Center X", self.rotation_center_x_spin)
        global_form.addRow("Rotation Center Y", self.rotation_center_y_spin)
        global_form.addRow("", self.calibration_status_label)
        global_form.addRow("", self.calibrate_center_button)
        global_form.addRow("", self.clear_calibration_button)
        global_form.addRow("Transparency", self.opacity_spin)
        global_form.addRow("Spider vanes", self.spider_count_spin)
        global_form.addRow("Spider angle", self.spider_angle_spin)
        global_form.addRow("Spider length", self.spider_length_spin)
        global_form.addRow("Spider gap", self.spider_gap_spin)
        global_form.addRow("Spider thickness", self.spider_thickness_spin)
        global_form.addRow("Spider color", self.spider_color_button)
        side_layout.addWidget(self._section_label("Global"))
        side_layout.addLayout(global_form)

        camera_form = QFormLayout()
        camera_form.addRow("Gain", gain_control)
        camera_form.addRow("Exposure", exposure_control)
        camera_form.addRow("", self.binning2_check)
        side_layout.addWidget(self._section_label("Camera"))
        side_layout.addLayout(camera_form)
        side_layout.addStretch(1)

        splitter = QSplitter()
        splitter.addWidget(self.canvas)
        splitter.addWidget(side)
        splitter.setSizes([980, 320])
        self.setCentralWidget(splitter)

        self.status = QLabel()
        self.statusBar().addWidget(self.status, 1)
        self._build_toolbar()
        self._build_shortcuts()
        if not self.load_last_configuration():
            self.add_circle()
        self.sync_global_editor()
        self.sync_camera_editor()
        self.start_last_camera_or_fallback()

    def _build_toolbar(self) -> None:
        toolbar = QToolBar("Main")
        self.addToolBar(toolbar)
        actions = [
            ("Webcam", self.start_webcam),
            ("Basler", self.start_basler),
            ("ASCOM", self.choose_ascom_camera),
            ("Fit", self.canvas.fit_to_view),
            ("Save", self.save_profile),
            ("Load", self.load_profile),
        ]
        for text, callback in actions:
            action = QAction(text, self)
            action.triggered.connect(callback)
            toolbar.addAction(action)

        save_action = QAction(self)
        save_action.setShortcut(QKeySequence.StandardKey.Save)
        save_action.triggered.connect(self.save_profile)
        self.addAction(save_action)

    def _build_shortcuts(self) -> None:
        self.shortcuts: list[QShortcut] = []
        shortcuts = [
            ("+", lambda: self.adjust_selected_radius(1)),
            ("=", lambda: self.adjust_selected_radius(1)),
            ("-", lambda: self.adjust_selected_radius(-1)),
            ("Left", lambda: self.nudge_center(-1, 0)),
            ("Right", lambda: self.nudge_center(1, 0)),
            ("Up", lambda: self.nudge_center(0, -1)),
            ("Down", lambda: self.nudge_center(0, 1)),
            ("Shift+Left", lambda: self.nudge_center(-10, 0)),
            ("Shift+Right", lambda: self.nudge_center(10, 0)),
            ("Shift+Up", lambda: self.nudge_center(0, -10)),
            ("Shift+Down", lambda: self.nudge_center(0, 10)),
        ]
        for key, callback in shortcuts:
            shortcut = QShortcut(QKeySequence(key), self)
            shortcut.setContext(Qt.ShortcutContext.ApplicationShortcut)
            shortcut.activated.connect(callback)
            self.shortcuts.append(shortcut)

    def _float_spin(self, minimum: float, maximum: float, step: float) -> QDoubleSpinBox:
        spin = QDoubleSpinBox()
        spin.setRange(minimum, maximum)
        spin.setSingleStep(step)
        spin.setDecimals(2)
        return spin

    def _section_label(self, text: str) -> QLabel:
        label = QLabel(text)
        font = label.font()
        font.setBold(True)
        font.setPointSize(font.pointSize() + 2)
        label.setFont(font)
        return label

    def _camera_control(self, minimum: float, maximum: float, step: float) -> tuple[QDoubleSpinBox, QSlider, QWidget]:
        spin = self._float_spin(minimum, maximum, step)
        slider = QSlider(Qt.Orientation.Horizontal)
        scale = 10 if step < 1 else 1
        slider.setProperty("scale", scale)
        slider.setRange(int(minimum * scale), int(maximum * scale))

        container = QWidget()
        layout = QHBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(spin)
        layout.addWidget(slider, 1)

        def spin_changed(value: float) -> None:
            if self._syncing_camera_controls:
                return
            self._syncing_camera_controls = True
            slider.setValue(int(round(value * scale)))
            self._syncing_camera_controls = False
            self.apply_camera_editor()

        def slider_changed(value: int) -> None:
            if self._syncing_camera_controls:
                return
            self._syncing_camera_controls = True
            spin.setValue(value / scale)
            self._syncing_camera_controls = False
            self.apply_camera_editor()

        spin.valueChanged.connect(spin_changed)
        slider.valueChanged.connect(slider_changed)
        return spin, slider, container

    def set_source(self, source: FrameSource, backend: str = "", ascom_driver_id: str = "") -> None:
        if self.source is not None:
            self.source.stop()
        self.set_binning_control_available(False)
        self.canvas.frame = None
        self.source = source
        if backend:
            self.camera_settings.backend = backend
            if backend != "ascom":
                self.camera_settings.ascom_driver_id = ""
        if ascom_driver_id:
            self.camera_settings.ascom_driver_id = ascom_driver_id
        source.frame_ready.connect(self.canvas.set_frame)
        source.frame_ready.connect(self.handle_calibration_frame)
        source.status.connect(self.set_status)
        source.capabilities.connect(self.apply_camera_capabilities)
        source.set_camera_parameters(
            self.camera_settings.gain,
            self.camera_settings.exposure,
            self.camera_settings.binning2,
        )
        source.start()

    def start_webcam(self) -> None:
        self.set_source(OpenCVCameraSource(0, self.camera_settings), "webcam")

    def start_basler(self) -> None:
        self.set_source(BaslerCameraSource(self.camera_settings), "basler")

    def choose_ascom_camera(self) -> None:
        try:
            import pythoncom
            import win32com.client
        except Exception as exc:
            QMessageBox.critical(self, "ASCOM unavailable", f"Install pywin32 and ASCOM Platform first.\n\n{exc}")
            return

        pythoncom.CoInitialize()
        try:
            chooser = win32com.client.Dispatch("ASCOM.Utilities.Chooser")
            chooser.DeviceType = "Camera"
            driver_id = chooser.Choose("")
        except Exception as exc:
            QMessageBox.critical(self, "ASCOM chooser failed", str(exc))
            return
        finally:
            pythoncom.CoUninitialize()

        if not driver_id:
            return
        self.set_source(ASCOMCameraSource(driver_id, self.camera_settings), "ascom", driver_id)

    def start_fallback_frame(self) -> None:
        self.set_source(FallbackFrameSource(), "")

    def start_last_camera_or_fallback(self) -> None:
        backend = self.camera_settings.backend
        if backend == "webcam":
            self.start_webcam()
        elif backend == "basler":
            self.start_basler()
        elif backend == "ascom" and self.camera_settings.ascom_driver_id:
            self.set_source(
                ASCOMCameraSource(self.camera_settings.ascom_driver_id, self.camera_settings),
                "ascom",
                self.camera_settings.ascom_driver_id,
            )
        else:
            self.start_fallback_frame()

    def apply_camera_capabilities(self, capabilities: object) -> None:
        if not isinstance(capabilities, dict):
            return
        self.set_binning_control_available(bool(capabilities.get("ascom_binning2_available", False)))

    @Slot(str)
    def set_status(self, message: str) -> None:
        print(message, flush=True)
        self.status.setText(message)

    def set_binning_control_available(self, available: bool) -> None:
        self._binning2_available = available
        self.binning2_check.blockSignals(True)
        self.binning2_check.setVisible(available)
        if not available and self.camera_settings.binning2:
            self.camera_settings.binning2 = False
            self.binning2_check.setChecked(False)
        else:
            self.binning2_check.setChecked(self.camera_settings.binning2)
        self.binning2_check.blockSignals(False)

    def nudge_center(self, dx: float, dy: float) -> None:
        self.canvas.set_reticle_center(self.canvas.center_x + dx, self.canvas.center_y + dy)
        self.sync_global_editor()
        if self.canvas.center_image_on_reticle:
            self.canvas.center_view_on_reticle()
        else:
            self.canvas.update()

    def adjust_selected_radius(self, delta: float) -> None:
        row = self.canvas.selected_index
        if row < 0 or row >= len(self.canvas.circles):
            return
        circle = self.canvas.circles[row]
        circle.radius = max(1, circle.radius + delta)
        self.sync_editor()
        self.canvas.update()

    def add_circle(self) -> None:
        circle = CircleOverlay(label=f"Circle {len(self.canvas.circles) + 1}")
        self.canvas.circles.append(circle)
        self.refresh_list()
        self.list_widget.setCurrentRow(len(self.canvas.circles) - 1)
        self.canvas.update()

    def delete_circle(self) -> None:
        row = self.list_widget.currentRow()
        if row < 0:
            return
        del self.canvas.circles[row]
        self.refresh_list()
        self.list_widget.setCurrentRow(min(row, len(self.canvas.circles) - 1))
        self.canvas.update()

    def refresh_list(self) -> None:
        current = self.list_widget.currentRow()
        self.list_widget.blockSignals(True)
        self.list_widget.clear()
        for index, circle in enumerate(self.canvas.circles):
            item = QListWidgetItem(circle.label)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked if circle.visible else Qt.CheckState.Unchecked)
            item.setData(Qt.ItemDataRole.UserRole, index)
            self.list_widget.addItem(item)
        self.list_widget.blockSignals(False)
        if self.canvas.circles:
            self.list_widget.setCurrentRow(max(0, min(current, len(self.canvas.circles) - 1)))

    def circle_visibility_changed(self, item: QListWidgetItem) -> None:
        index = item.data(Qt.ItemDataRole.UserRole)
        if index is None or index < 0 or index >= len(self.canvas.circles):
            return
        self.canvas.circles[index].visible = item.checkState() == Qt.CheckState.Checked
        self.canvas.update()

    def select_circle(self, row: int) -> None:
        self.canvas.selected_index = row
        self.sync_editor()
        self.canvas.update()

    def sync_editor(self) -> None:
        self.sync_global_editor()
        row = self.canvas.selected_index
        enabled = 0 <= row < len(self.canvas.circles)
        for widget in (self.label_edit, self.radius_spin, self.thickness_spin, self.color_button):
            widget.blockSignals(True)
            widget.setEnabled(enabled)
        if enabled:
            circle = self.canvas.circles[row]
            self.label_edit.setText(circle.label)
            self.radius_spin.setValue(circle.radius)
            self.thickness_spin.setValue(circle.thickness)
            self.color_button.setStyleSheet(f"background: {circle.color};")
        for widget in (self.label_edit, self.radius_spin, self.thickness_spin, self.color_button):
            widget.blockSignals(False)

    def sync_global_editor(self) -> None:
        widgets = (
            self.center_image_check,
            self.center_reticle_visible_check,
            self.spider_visible_check,
            self.center_x_spin,
            self.center_y_spin,
            self.rotation_center_x_spin,
            self.rotation_center_y_spin,
            self.opacity_spin,
            self.spider_count_spin,
            self.spider_angle_spin,
            self.spider_length_spin,
            self.spider_gap_spin,
            self.spider_thickness_spin,
            self.spider_color_button,
        )
        for widget in widgets:
            widget.blockSignals(True)
        self.center_image_check.setChecked(self.canvas.center_image_on_reticle)
        self.center_reticle_visible_check.setChecked(self.canvas.center_reticle_visible)
        self.spider_visible_check.setChecked(self.canvas.spider.enabled)
        self.center_x_spin.setValue(self.canvas.center_x)
        self.center_y_spin.setValue(self.canvas.center_y)
        self.rotation_center_x_spin.setValue(self.canvas.camera_rotation_center_x)
        self.rotation_center_y_spin.setValue(self.canvas.camera_rotation_center_y)
        status = "Calibration: calibrated" if self.canvas.has_camera_center_calibration else "Calibration: image center"
        self.calibration_status_label.setText(status)
        self.clear_calibration_button.setEnabled(self.canvas.has_camera_center_calibration)
        self.opacity_spin.setValue(self.canvas.overlay_opacity)
        self.spider_count_spin.setValue(self.canvas.spider.vane_count if self.canvas.spider.enabled else 0)
        self.spider_angle_spin.setValue(self.canvas.spider.angle_degrees)
        self.spider_length_spin.setValue(self.canvas.spider.length)
        self.spider_gap_spin.setValue(self.canvas.spider.gap_radius)
        self.spider_thickness_spin.setValue(self.canvas.spider.thickness)
        self.spider_color_button.setStyleSheet(f"background: {self.canvas.spider.color};")
        for widget in widgets:
            widget.blockSignals(False)

    def apply_global_editor(self) -> None:
        old_center_x = self.canvas.center_x
        old_center_y = self.canvas.center_y
        self.canvas.set_reticle_center(self.center_x_spin.value(), self.center_y_spin.value())
        was_centering = self.canvas.center_image_on_reticle
        self.canvas.center_image_on_reticle = self.center_image_check.isChecked()
        self.canvas.center_reticle_visible = self.center_reticle_visible_check.isChecked()
        self.canvas.overlay_opacity = self.opacity_spin.value()
        vane_count = int(self.spider_count_spin.value())
        self.canvas.spider.enabled = self.spider_visible_check.isChecked() and vane_count > 0
        self.canvas.spider.vane_count = max(1, vane_count)
        self.canvas.spider.angle_degrees = self.spider_angle_spin.value()
        self.canvas.spider.length = self.spider_length_spin.value()
        self.canvas.spider.gap_radius = self.spider_gap_spin.value()
        self.canvas.spider.thickness = self.spider_thickness_spin.value()
        if self.canvas.center_image_on_reticle and (
            not was_centering
            or old_center_x != self.canvas.center_x
            or old_center_y != self.canvas.center_y
        ):
            self.canvas.center_view_on_reticle()
        else:
            self.canvas.update()

    def clear_camera_center_calibration(self) -> None:
        self.canvas.clear_camera_center_calibration()
        self.sync_global_editor()
        if self.canvas.center_image_on_reticle:
            self.canvas.center_view_on_reticle()
        else:
            self.canvas.update()

    def open_center_calibration_dialog(self) -> None:
        try:
            import cv2  # noqa: F401
            import numpy  # noqa: F401
        except Exception as exc:
            QMessageBox.critical(self, "Calibration unavailable", f"Install OpenCV and NumPy first.\n\n{exc}")
            return

        if isinstance(self.source, FallbackFrameSource):
            QMessageBox.information(self, "Connect a camera", "Choose Webcam, Basler, or ASCOM before calibrating the camera center.")
            return

        self.rotation_calibrator = RotationCenterCalibrator()
        self.calibration_active = False
        self.canvas.set_calibration_preview(None)

        dialog = QDialog(self)
        dialog.setWindowTitle("Camera Center Calibration")
        layout = QVBoxLayout(dialog)

        info = QLabel(
            "Start recording, then slowly rotate the camera close to 360 degrees. "
            "The software will track multiple image features and estimate the true camera rotation center."
        )
        info.setWordWrap(True)
        layout.addWidget(info)

        self.calibration_status_dialog_label = QLabel("Ready. Keep the image stable, then start recording.")
        self.calibration_status_dialog_label.setWordWrap(True)
        layout.addWidget(self.calibration_status_dialog_label)

        button_row = QHBoxLayout()
        start_button = QPushButton("Start Recording")
        apply_button = QPushButton("Apply Calibration")
        cancel_button = QPushButton("Cancel")
        apply_button.setEnabled(False)
        button_row.addWidget(start_button)
        button_row.addWidget(apply_button)
        button_row.addWidget(cancel_button)
        layout.addLayout(button_row)

        def start_recording() -> None:
            if self.rotation_calibrator is None:
                self.rotation_calibrator = RotationCenterCalibrator()
            self.rotation_calibrator.reset()
            self.calibration_active = True
            self.canvas.set_calibration_preview(None)
            apply_button.setEnabled(True)
            start_button.setEnabled(False)
            self._set_calibration_dialog_status("Recording. Rotate the camera slowly and smoothly.")

        def apply_calibration() -> None:
            if self.rotation_calibrator is None:
                return
            self.calibration_active = False
            try:
                result = self.rotation_calibrator.finish()
            except Exception as exc:
                QMessageBox.warning(dialog, "Calibration failed", str(exc))
                start_button.setEnabled(True)
                return

            self.canvas.set_camera_rotation_center(result["x"], result["y"], calibrated=True, preserve_reticle=True)
            self.canvas.set_calibration_preview(None)
            self.sync_global_editor()
            if self.canvas.center_image_on_reticle:
                self.canvas.center_view_on_reticle()
            else:
                self.canvas.update()
            self.set_status(
                "Camera center calibrated: "
                f"X={result['x']:.2f}, Y={result['y']:.2f}; "
                f"tracks {result['tracks_used']}/{result['tracks_total']}, "
                f"mean residual {result['mean_residual']:.2f}px, "
                f"mean arc {result['mean_coverage_degrees']:.0f} deg, frames {result['frames']}."
            )
            dialog.accept()

        def cancel_calibration() -> None:
            self.calibration_active = False
            self.canvas.set_calibration_preview(None)
            dialog.reject()

        start_button.clicked.connect(start_recording)
        apply_button.clicked.connect(apply_calibration)
        cancel_button.clicked.connect(cancel_calibration)
        dialog.finished.connect(lambda _: self._finish_center_calibration_dialog())

        self.calibration_dialog = dialog
        dialog.show()

    @Slot(QImage)
    def handle_calibration_frame(self, frame: QImage) -> None:
        if not self.calibration_active or self.rotation_calibrator is None:
            return
        try:
            status = self.rotation_calibrator.add_frame(frame)
            preview = self.rotation_calibrator.preview()
        except Exception as exc:
            self.calibration_active = False
            self._set_calibration_dialog_status(f"Calibration stopped: {exc}")
            return
        self.canvas.set_calibration_preview(preview)
        self._set_calibration_dialog_status(self._format_calibration_preview_status(status, preview))

    def _set_calibration_dialog_status(self, message: str) -> None:
        if self.calibration_status_dialog_label is not None:
            self.calibration_status_dialog_label.setText(message)

    def _finish_center_calibration_dialog(self) -> None:
        self.calibration_active = False
        self.calibration_dialog = None
        self.calibration_status_dialog_label = None
        self.canvas.set_calibration_preview(None)

    def _format_calibration_preview_status(self, status: str, preview: dict) -> str:
        center = preview.get("center")
        quality = preview.get("quality")
        if center is None or quality is None:
            return status + "\nLive center: estimating..."
        return (
            status
            + f"\nLive center: X={center[0]:.2f}, Y={center[1]:.2f}; "
            + f"accepted tracks={quality['accepted_tracks']}, "
            + f"mean residual={quality['mean_residual']:.2f}px, "
            + f"mean arc={quality['mean_coverage_degrees']:.0f} deg."
        )

    def sync_camera_editor(self) -> None:
        controls = (
            self.gain_spin,
            self.gain_slider,
            self.exposure_spin,
            self.exposure_slider,
            self.binning2_check,
        )
        self._syncing_camera_controls = True
        for control in controls:
            control.blockSignals(True)
        self.gain_spin.setValue(self.camera_settings.gain)
        self.gain_slider.setValue(int(round(self.camera_settings.gain * self.gain_slider.property("scale"))))
        self.exposure_spin.setValue(self.camera_settings.exposure)
        self.exposure_slider.setValue(int(round(self.camera_settings.exposure * self.exposure_slider.property("scale"))))
        self.binning2_check.setChecked(self.camera_settings.binning2)
        for control in controls:
            control.blockSignals(False)
        self._syncing_camera_controls = False

    def apply_camera_editor(self, *_) -> None:
        if self._syncing_camera_controls:
            return
        self.camera_settings.gain = self.gain_spin.value()
        self.camera_settings.exposure = self.exposure_spin.value()
        self.camera_settings.binning2 = self._binning2_available and self.binning2_check.isChecked()
        if self.source is not None:
            self.source.set_camera_parameters(
                self.camera_settings.gain,
                self.camera_settings.exposure,
                self.camera_settings.binning2,
            )

    def apply_editor(self) -> None:
        row = self.canvas.selected_index
        if row < 0 or row >= len(self.canvas.circles):
            return
        circle = self.canvas.circles[row]
        circle.label = self.label_edit.text() or "Circle"
        circle.radius = self.radius_spin.value()
        circle.thickness = self.thickness_spin.value()
        self.refresh_list()
        self.list_widget.setCurrentRow(row)
        self.canvas.update()

    def pick_color(self) -> None:
        row = self.canvas.selected_index
        if row < 0:
            return
        circle = self.canvas.circles[row]
        color = QColorDialog.getColor(QColor(circle.color), self, "Circle color")
        if color.isValid():
            circle.color = color.name()
            self.sync_editor()
            self.canvas.update()

    def pick_spider_color(self) -> None:
        color = QColorDialog.getColor(QColor(self.canvas.spider.color), self, "Spider color")
        if color.isValid():
            self.canvas.spider.color = color.name()
            self.sync_global_editor()
            self.canvas.update()

    def profile_data(self) -> dict:
        return {
            "center_x": self.canvas.center_x,
            "center_y": self.canvas.center_y,
            "camera_rotation_center_x": self.canvas.camera_rotation_center_x,
            "camera_rotation_center_y": self.canvas.camera_rotation_center_y,
            "center_offset_x": self.canvas.center_offset_x,
            "center_offset_y": self.canvas.center_offset_y,
            "has_camera_center_calibration": self.canvas.has_camera_center_calibration,
            "center_image_on_reticle": self.canvas.center_image_on_reticle,
            "center_reticle_visible": self.canvas.center_reticle_visible,
            "overlay_opacity": self.canvas.overlay_opacity,
            "circles": [asdict(circle) for circle in self.canvas.circles],
            "spider": asdict(self.canvas.spider),
            "camera": asdict(self.camera_settings),
        }

    def apply_profile_data(self, data: dict) -> None:
        raw_circles = data.get("circles", [])
        if "camera_rotation_center_x" in data and "camera_rotation_center_y" in data:
            rotation_center_x = float(data["camera_rotation_center_x"])
            rotation_center_y = float(data["camera_rotation_center_y"])
        else:
            rotation_center_x = self.canvas.frame.width() / 2 if self.canvas.frame else 640.0
            rotation_center_y = self.canvas.frame.height() / 2 if self.canvas.frame else 360.0
        has_calibration = bool(data.get("has_camera_center_calibration", False))

        if "center_x" in data and "center_y" in data:
            center_x = float(data["center_x"])
            center_y = float(data["center_y"])
        elif raw_circles and "x" in raw_circles[0] and "y" in raw_circles[0]:
            center_x = float(raw_circles[0]["x"])
            center_y = float(raw_circles[0]["y"])
        else:
            center_x = rotation_center_x
            center_y = rotation_center_y

        self.canvas.set_camera_rotation_center(rotation_center_x, rotation_center_y, has_calibration, preserve_reticle=False)
        if "center_offset_x" in data and "center_offset_y" in data:
            self.canvas.center_offset_x = float(data["center_offset_x"])
            self.canvas.center_offset_y = float(data["center_offset_y"])
            self.canvas.set_camera_rotation_center(rotation_center_x, rotation_center_y, has_calibration, preserve_reticle=False)
        else:
            self.canvas.set_reticle_center(center_x, center_y)

        self.canvas.center_image_on_reticle = bool(data.get("center_image_on_reticle", False))
        self.canvas.center_reticle_visible = bool(data.get("center_reticle_visible", True))
        self.canvas.overlay_opacity = float(data.get("overlay_opacity", 1.0))

        circles = []
        for item in raw_circles:
            item = dict(item)
            item.pop("x", None)
            item.pop("y", None)
            circles.append(CircleOverlay(**item))
        self.canvas.circles = circles
        if "spider" in data:
            self.canvas.spider = SpiderVanes(**data["spider"])
        if "camera" in data:
            self.camera_settings = CameraSettings(**data["camera"])

        if not self.canvas.circles:
            self.canvas.circles.append(CircleOverlay(label="Circle 1"))
        self.refresh_list()
        self.list_widget.setCurrentRow(0)
        self.sync_editor()
        self.sync_camera_editor()
        self.apply_camera_editor()
        self.canvas.update()

    def save_configuration_file(self, path: Path) -> None:
        path.write_text(json.dumps(self.profile_data(), indent=2), encoding="utf-8")

    def load_configuration_file(self, path: Path) -> None:
        self.apply_profile_data(json.loads(path.read_text(encoding="utf-8")))

    def load_last_configuration(self) -> bool:
        if not self.config_path.exists():
            return False
        try:
            self.load_configuration_file(self.config_path)
        except Exception as exc:
            self.set_status(f"Could not load {self.config_path.name}: {exc}")
            return False
        self.set_status(f"Loaded {self.config_path.name}")
        return True

    def save_profile(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Save profile", "collimation-profile.json", "JSON (*.json)")
        if not path:
            return
        self.save_configuration_file(Path(path))
        self.set_status(f"Saved {path}")

    def load_profile(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Load profile", "", "JSON (*.json)")
        if not path:
            return
        try:
            self.load_configuration_file(Path(path))
        except Exception as exc:
            QMessageBox.critical(self, "Could not load profile", str(exc))
            return
        self.set_status(f"Loaded {path}")

    def closeEvent(self, event) -> None:
        try:
            self.save_configuration_file(self.config_path)
        except Exception as exc:
            self.set_status(f"Could not save {self.config_path.name}: {exc}")
        if self.source is not None:
            self.source.stop()
        super().closeEvent(event)


def main() -> int:
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
