from __future__ import annotations

import json
import math
import sys
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from threading import Lock
from typing import Optional

from PySide6.QtCore import QPoint, QPointF, Qt, QThread, Signal
from PySide6.QtGui import QAction, QColor, QImage, QKeySequence, QPainter, QPen, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QColorDialog,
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


@dataclass
class Profile:
    center_x: float = 640.0
    center_y: float = 360.0
    overlay_opacity: float = 1.0
    circles: list[CircleOverlay] = field(default_factory=list)
    spider: SpiderVanes = field(default_factory=SpiderVanes)
    camera: CameraSettings = field(default_factory=CameraSettings)


class FrameSource(QThread):
    frame_ready = Signal(QImage)
    status = Signal(str)

    def __init__(self, camera_settings: Optional[CameraSettings] = None) -> None:
        super().__init__()
        self._camera_lock = Lock()
        self._camera_settings = camera_settings or CameraSettings()
        self._camera_settings_dirty = True

    def set_camera_parameters(self, gain: float, exposure: float) -> None:
        with self._camera_lock:
            self._camera_settings = CameraSettings(gain=gain, exposure=exposure)
            self._camera_settings_dirty = True

    def _take_camera_parameters(self) -> Optional[CameraSettings]:
        with self._camera_lock:
            if not self._camera_settings_dirty:
                return None
            self._camera_settings_dirty = False
            return CameraSettings(gain=self._camera_settings.gain, exposure=self._camera_settings.exposure)

    def stop(self) -> None:
        self.requestInterruption()
        self.wait(1500)


class FallbackFrameSource(FrameSource):
    def run(self) -> None:
        self.status.emit("OpenCV not installed. Showing generated fallback frame.")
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
            self.status.emit(f"OpenCV unavailable: {exc}")
            return

        cap = cv2.VideoCapture(self.index, cv2.CAP_DSHOW)
        if not cap.isOpened():
            self.status.emit(f"Could not open webcam index {self.index}.")
            return

        self.status.emit(f"Webcam {self.index} active.")
        while not self.isInterruptionRequested():
            settings = self._take_camera_parameters()
            if settings is not None:
                cap.set(cv2.CAP_PROP_GAIN, settings.gain)
                cap.set(cv2.CAP_PROP_EXPOSURE, settings.exposure)
                self.status.emit(f"Webcam {self.index} active. Gain {settings.gain:g}, exposure {settings.exposure:g}.")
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
            self.status.emit(f"pypylon unavailable: {exc}")
            return

        camera = None
        try:
            camera = pylon.InstantCamera(pylon.TlFactory.GetInstance().CreateFirstDevice())
            camera.Open()
            converter = pylon.ImageFormatConverter()
            converter.OutputPixelFormat = pylon.PixelType_RGB8packed
            converter.OutputBitAlignment = pylon.OutputBitAlignment_MsbAligned
            camera.StartGrabbing(pylon.GrabStrategy_LatestImageOnly)
            self.status.emit(f"Basler active: {camera.GetDeviceInfo().GetModelName()}")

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
            self.status.emit(f"Basler error: {exc}")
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
            self.status.emit(f"Basler active. {', '.join(messages)}.")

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


class VideoCanvas(QWidget):
    selection_changed = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self.frame: Optional[QImage] = None
        self.center_x = 640.0
        self.center_y = 360.0
        self.overlay_opacity = 1.0
        self.circles: list[CircleOverlay] = []
        self.spider = SpiderVanes()
        self.selected_index = -1
        self.scale = 1.0
        self.offset = QPointF(0, 0)
        self._last_pos: Optional[QPoint] = None
        self._dragging_center = False
        self._panning = False

    def set_frame(self, frame: QImage) -> None:
        first = self.frame is None
        self.frame = frame
        if first:
            self.fit_to_view()
        self.update()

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
            painter.drawLine(QPointF(self.center_x - 8 / self.scale, self.center_y), QPointF(self.center_x + 8 / self.scale, self.center_y))
            painter.drawLine(QPointF(self.center_x, self.center_y - 8 / self.scale), QPointF(self.center_x, self.center_y + 8 / self.scale))
        painter.restore()

        painter.setPen(QColor("#d5d7dc"))
        painter.drawText(12, self.height() - 14, f"Zoom {self.scale:.2f}x")

    def wheelEvent(self, event) -> None:
        old_world = self.screen_to_world(event.position())
        factor = 1.15 if event.angleDelta().y() > 0 else 1 / 1.15
        self.scale = max(0.05, min(20.0, self.scale * factor))
        self.offset = QPointF(
            event.position().x() - old_world.x() * self.scale,
            event.position().y() - old_world.y() * self.scale,
        )
        self.update()

    def mousePressEvent(self, event) -> None:
        self.setFocus()
        self._last_pos = event.pos()
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging_center = True
            self._move_center_to(event.pos())
        elif event.button() in (Qt.MouseButton.MiddleButton, Qt.MouseButton.RightButton):
            self._panning = True

    def mouseMoveEvent(self, event) -> None:
        if self._last_pos is None:
            return
        if self._dragging_center:
            self._move_center_to(event.pos())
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
            self.center_x -= step
        elif event.key() == Qt.Key.Key_Right:
            self.center_x += step
        elif event.key() == Qt.Key.Key_Up:
            self.center_y -= step
        elif event.key() == Qt.Key.Key_Down:
            self.center_y += step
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

    def _move_center_to(self, pos: QPoint) -> None:
        world = self.screen_to_world(pos)
        self.center_x = world.x()
        self.center_y = world.y()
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

        self.list_widget = QListWidget()
        self.list_widget.currentRowChanged.connect(self.select_circle)

        self.gain_spin, self.gain_slider, gain_control = self._camera_control(0, 100, 0.1)
        self.exposure_spin, self.exposure_slider, exposure_control = self._camera_control(0, 100000, 1)

        self.center_x_spin = self._float_spin(-100000, 100000, 1)
        self.center_y_spin = self._float_spin(-100000, 100000, 1)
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
        global_form.addRow("Center X", self.center_x_spin)
        global_form.addRow("Center Y", self.center_y_spin)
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
        self.start_best_available_source()

    def _build_toolbar(self) -> None:
        toolbar = QToolBar("Main")
        self.addToolBar(toolbar)
        actions = [
            ("Webcam", self.start_webcam),
            ("Basler", self.start_basler),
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

    def start_best_available_source(self) -> None:
        try:
            import cv2  # noqa: F401
        except Exception:
            self.start_fallback_frame()
        else:
            self.start_webcam()

    def set_source(self, source: FrameSource) -> None:
        if self.source is not None:
            self.source.stop()
        self.source = source
        source.frame_ready.connect(self.canvas.set_frame)
        source.status.connect(self.status.setText)
        source.set_camera_parameters(self.camera_settings.gain, self.camera_settings.exposure)
        source.start()

    def start_webcam(self) -> None:
        self.set_source(OpenCVCameraSource(0, self.camera_settings))

    def start_basler(self) -> None:
        self.set_source(BaslerCameraSource(self.camera_settings))

    def start_fallback_frame(self) -> None:
        self.set_source(FallbackFrameSource())

    def nudge_center(self, dx: float, dy: float) -> None:
        self.canvas.center_x += dx
        self.canvas.center_y += dy
        self.sync_global_editor()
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
        for circle in self.canvas.circles:
            self.list_widget.addItem(QListWidgetItem(circle.label))
        self.list_widget.blockSignals(False)
        if self.canvas.circles:
            self.list_widget.setCurrentRow(max(0, min(current, len(self.canvas.circles) - 1)))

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
            self.center_x_spin,
            self.center_y_spin,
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
        self.center_x_spin.setValue(self.canvas.center_x)
        self.center_y_spin.setValue(self.canvas.center_y)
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
        self.canvas.center_x = self.center_x_spin.value()
        self.canvas.center_y = self.center_y_spin.value()
        self.canvas.overlay_opacity = self.opacity_spin.value()
        vane_count = int(self.spider_count_spin.value())
        self.canvas.spider.enabled = vane_count > 0
        self.canvas.spider.vane_count = max(1, vane_count)
        self.canvas.spider.angle_degrees = self.spider_angle_spin.value()
        self.canvas.spider.length = self.spider_length_spin.value()
        self.canvas.spider.gap_radius = self.spider_gap_spin.value()
        self.canvas.spider.thickness = self.spider_thickness_spin.value()
        self.canvas.update()

    def sync_camera_editor(self) -> None:
        controls = (
            self.gain_spin,
            self.gain_slider,
            self.exposure_spin,
            self.exposure_slider,
        )
        self._syncing_camera_controls = True
        for control in controls:
            control.blockSignals(True)
        self.gain_spin.setValue(self.camera_settings.gain)
        self.gain_slider.setValue(int(round(self.camera_settings.gain * self.gain_slider.property("scale"))))
        self.exposure_spin.setValue(self.camera_settings.exposure)
        self.exposure_slider.setValue(int(round(self.camera_settings.exposure * self.exposure_slider.property("scale"))))
        for control in controls:
            control.blockSignals(False)
        self._syncing_camera_controls = False

    def apply_camera_editor(self) -> None:
        self.camera_settings.gain = self.gain_spin.value()
        self.camera_settings.exposure = self.exposure_spin.value()
        if self.source is not None:
            self.source.set_camera_parameters(self.camera_settings.gain, self.camera_settings.exposure)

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
            "overlay_opacity": self.canvas.overlay_opacity,
            "circles": [asdict(circle) for circle in self.canvas.circles],
            "spider": asdict(self.canvas.spider),
            "camera": asdict(self.camera_settings),
        }

    def apply_profile_data(self, data: dict) -> None:
        raw_circles = data.get("circles", [])
        if "center_x" in data and "center_y" in data:
            self.canvas.center_x = float(data["center_x"])
            self.canvas.center_y = float(data["center_y"])
        elif raw_circles and "x" in raw_circles[0] and "y" in raw_circles[0]:
            self.canvas.center_x = float(raw_circles[0]["x"])
            self.canvas.center_y = float(raw_circles[0]["y"])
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
            self.status.setText(f"Could not load {self.config_path.name}: {exc}")
            return False
        self.status.setText(f"Loaded {self.config_path.name}")
        return True

    def save_profile(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Save profile", "collimation-profile.json", "JSON (*.json)")
        if not path:
            return
        self.save_configuration_file(Path(path))
        self.status.setText(f"Saved {path}")

    def load_profile(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Load profile", "", "JSON (*.json)")
        if not path:
            return
        try:
            self.load_configuration_file(Path(path))
        except Exception as exc:
            QMessageBox.critical(self, "Could not load profile", str(exc))
            return
        self.status.setText(f"Loaded {path}")

    def closeEvent(self, event) -> None:
        try:
            self.save_configuration_file(self.config_path)
        except Exception as exc:
            self.status.setText(f"Could not save {self.config_path.name}: {exc}")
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
