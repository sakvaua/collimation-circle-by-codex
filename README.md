# Collimation Circle by Codex

Collimation Circle by Codex is a Windows-first Python application for telescope
collimation and optical alignment. It displays a live camera feed and draws
adjustable collimation circles and spider vanes directly over the image.

Unlike transparent-overlay tools, this app treats the camera frame as the main
workspace. The video and overlays share the same pan/zoom transform, so circles
and spider vanes stay aligned with the image while you inspect details.

## Features

- Live webcam feed through OpenCV on Windows (`CAP_DSHOW`)
- Optional Basler camera support through `pypylon`
- Optional ASCOM CameraV2 support through `pywin32` and the ASCOM Platform
- Camera gain and exposure controls with numeric fields and sliders
- ASCOM 2x binning toggle when the selected ASCOM driver supports it
- Pan and zoom camera view
- Shared global center for all circles and spider vanes
- Separate camera rotation center model with reticle offset stored relative to it
- Multi-feature camera center calibration from a rotated live camera feed
- Optional view centering on the shared reticle while zooming
- Global overlay transparency from `0` to `1`
- Multiple collimation circles with per-circle radius, thickness, color, and label
- Show/hide controls for each circle, the center reticle, and spider vanes
- Centered spider vane overlay with editable count, angle, length, gap, thickness, and color
- Mouse dragging and keyboard nudging of the shared center
- Keyboard radius adjustment for the selected circle
- Manual profile save/load as JSON
- Automatic save of the last configuration to `params.cfg`
- Automatic reload of `params.cfg` on startup
- Reconnects the last selected camera on startup when possible
- Fallback frame when no OpenCV camera backend is available

## Requirements

- Windows
- Python 3.10 or newer
- A webcam, or a Basler camera with the Basler pylon runtime installed

## Install

```powershell
python -m pip install -r requirements.txt
```

For Basler cameras, install the Basler pylon runtime for Windows first, then
install pypylon:

```powershell
python -m pip install pypylon
```

For ASCOM cameras, install ASCOM Platform for Windows first. The Python COM
dependency is included in `requirements.txt`, but you can install it directly
with:

```powershell
python -m pip install pywin32
```

## Run

```powershell
python app.py
```

Use the toolbar to choose `Webcam`, `Basler`, or `ASCOM`. The `ASCOM` button
opens the native ASCOM chooser dialog so you can pick an installed ASCOM camera.
On startup, the app tries to reconnect the last selected camera from
`params.cfg`. If no camera was previously selected, it starts with a generated
fallback frame. A newly connected camera frame is fitted into the app window
automatically.

## Controls

- Mouse wheel: zoom around cursor
- With `Center image on reticle` enabled: mouse wheel zoom keeps the reticle centered
- Middle mouse drag or right mouse drag: pan
- Left mouse drag: move the shared overlay center relative to the mouse motion
- Arrow keys: nudge the shared overlay center by 1 px
- `Shift + Arrow`: nudge the shared overlay center by 10 px
- `+` or `=`: increase selected circle radius
- `-`: decrease selected circle radius
- `R`: reset the view

## Camera Notes

Gain and exposure are sent to the active backend.

For OpenCV webcams, gain and exposure are raw driver values. Some webcam drivers
may ignore one or both settings.

For Basler cameras, exposure is applied through the first writable exposure node
found from `ExposureTime`, `ExposureTimeAbs`, and `ExposureTimeRaw`. Gain is
applied through the first writable gain node found from `Gain` and `GainRaw`.
The app turns off writable auto gain/exposure nodes before applying manual
values.

For ASCOM cameras, exposure is converted from the app's microsecond value to
seconds and used for each `StartExposure` call. The app starts the next exposure
as soon as the previous frame is ready to keep FPS as high as the selected
exposure and driver allow. Gain is applied through the ASCOM `Gain` property
when the driver exposes it. If the selected ASCOM driver reports `MaxBinX >= 2`
and `MaxBinY >= 2`, a `2x binning` checkbox appears under the camera controls.

## Profiles

Manual profile files are JSON. The automatic `params.cfg` file uses the same
format and is stored beside `app.py`.

Profiles include:

- camera rotation center and calibration flag
- reticle offset from the camera rotation center
- shared overlay center
- global overlay transparency
- circle definitions
- spider vane settings
- camera gain and exposure

## Implementation Notes

Overlay geometry is stored in camera pixel coordinates. The same view transform
is applied to the video frame and overlays, which keeps the drawn alignment
objects registered to the camera image during pan and zoom.

## Camera Center Calibration

Use `Calibrate Center` when the camera sensor is not perfectly centered in the
camera body. Start recording, slowly rotate the camera, then apply the
calibration. The app tracks multiple image features, fits circular paths to
stable tracks, rejects noisy tracks, and stores the estimated camera rotation
center separately from the editable reticle `Center X/Y`. While recording, the
live video shows the longest active feature tracks as arcs, accepted fitted arcs,
and a temporary live estimated rotation center. The actual reticle center is not
changed until you click `Apply Calibration`.
