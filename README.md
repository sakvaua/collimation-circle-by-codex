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
- Camera gain and exposure controls with numeric fields and sliders
- Pan and zoom camera view
- Shared global center for all circles and spider vanes
- Global overlay transparency from `0` to `1`
- Multiple collimation circles with per-circle radius, thickness, color, and label
- Centered spider vane overlay with editable count, angle, length, gap, thickness, and color
- Mouse dragging and keyboard nudging of the shared center
- Keyboard radius adjustment for the selected circle
- Manual profile save/load as JSON
- Automatic save of the last configuration to `params.cfg`
- Automatic reload of `params.cfg` on startup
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

## Run

```powershell
python app.py
```

Use the toolbar to choose `Webcam` or `Basler`.

## Controls

- Mouse wheel: zoom around cursor
- Middle mouse drag or right mouse drag: pan
- Left mouse drag: move the shared overlay center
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

## Profiles

Manual profile files are JSON. The automatic `params.cfg` file uses the same
format and is stored beside `app.py`.

Profiles include:

- shared overlay center
- global overlay transparency
- circle definitions
- spider vane settings
- camera gain and exposure

## Implementation Notes

Overlay geometry is stored in camera pixel coordinates. The same view transform
is applied to the video frame and overlays, which keeps the drawn alignment
objects registered to the camera image during pan and zoom.
