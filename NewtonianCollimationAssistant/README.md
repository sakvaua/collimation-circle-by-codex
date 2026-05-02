# Newtonian Collimation Assistant for NINA

This repository contains a NINA plugin prototype that helps with Newtonian collimation by finding where stars are most round and compact in the current image field. It does not control collimation bolts and it does not declare collimation perfect. Its job is to point to the region that should be moved toward the sensor center.

## Projects

- `CollimationAssistant.Core`: testable image-analysis library.
- `CollimationAssistant.NINAPlugin`: MEF-exported NINA plugin with a dockable WPF panel.
- `CollimationAssistant.Tests`: no-NuGet console test runner for the core model.

## Features

- Dockable panel titled `Newtonian Collimation Assistant`.
- Buttons for current NINA image analysis, static image loading, and clearing results.
- FITS static-image loading, plus TIFF/PNG/JPEG through WPF bitmap codecs.
- Star detection with rejection of saturated, edge, low-SNR, blended, and extreme-outlier stars.
- Second-moment star measurements: centroid, FWHM, HFR, major/minor axes, eccentricity, orientation, and roundness score.
- Grid-based field model that estimates the roundest-field center.
- Direction prompt such as `upper-left`, `right`, or `centered`.
- Overlay rendering with detected-star ellipses, image center, roundest-field center, and an arrow from center toward the roundest region.
- Mouse-wheel image zoom, drag panning, and an image zoom slider.
- Star-count, detection-threshold, and local-neighborhood outlier sliders.
- Patch-size slider for local background/noise estimation in uneven sky backgrounds.
- IDW eccentricity heatmap overlay, where green means lower interpolated eccentricity and red means higher interpolated eccentricity.

## Build

NINA 3.x plugins target .NET 8, and the plugin project includes `net8.0-windows`. The solution also includes `net10.0` targets so the core tests can run on machines that only have the .NET 10 SDK installed.

```powershell
cd .\NewtonianCollimationAssistant
$env:DOTNET_CLI_HOME="$PWD\.dotnet-home"
dotnet restore
dotnet build .\NewtonianCollimationAssistant.sln -f net8.0-windows
```

If this machine only has .NET 10 reference packs, use this for local smoke builds:

```powershell
dotnet build .\CollimationAssistant.Tests\CollimationAssistant.Tests.csproj -f net10.0
dotnet run --project .\CollimationAssistant.Tests\CollimationAssistant.Tests.csproj -f net10.0
dotnet build .\CollimationAssistant.NINAPlugin\CollimationAssistant.NINAPlugin.csproj -f net10.0-windows
```

## Manual Install

The easiest local install path is:

```powershell
.\makenina.ps1
```

That script builds the `net8.0-windows` Release plugin and copies the output into:

```text
%LOCALAPPDATA%\NINA\Plugins\Newtonian Collimation Assistant
```

Restart NINA after the copy. The panel should be available as a dockable imaging-tab tool.

To install manually, build:

```powershell
dotnet build .\CollimationAssistant.NINAPlugin\CollimationAssistant.NINAPlugin.csproj -f net8.0-windows -c Release
```

Then copy everything from:

```text
CollimationAssistant.NINAPlugin\bin\Release\net8.0-windows
```

into the NINA plugin folder above.

## Workflow

1. Point at a star field with enough stars across the frame.
2. Use `Analyze Current NINA Image` or `Load Static Image...`.
3. Tune `Stars to inspect`, `Patch size`, `Detection threshold`, and `Local outlier filter` if the star sample is too sparse or includes galaxy knots, doubles, or other local oddballs.
4. Read the direction prompt and overlay arrow.
5. Adjust the primary mirror to move the roundest region toward the sensor center.
6. Re-image and repeat until the roundest region is near center.

If all stars are already round, the plugin should still frame the result as a centering cue, not a declaration of perfect collimation.

The heatmap uses inverse-distance weighted interpolation over measured star eccentricities. Unsupported cells that are too far from enough measured stars are left transparent and do not drive the selected roundest-field center.

## Controls

- `Analyze Current NINA Image`: analyzes the image currently rendered in NINA's imaging panel.
- `Load Static Image...`: loads a FITS file from disk and analyzes the raw FITS values. This is preferred for repeatable debugging.
- `Reanalyze Loaded Image`: reruns analysis on the currently loaded image after slider changes.
- `Stars to inspect`: limits how many candidate stars are passed into measurement.
- `Patch size`: controls local background/noise tile size. Smaller patches follow gradients more tightly; larger patches are more stable in sparse fields.
- `Detection threshold`: local sigma threshold used to find star peaks.
- `Local outlier filter`: removes stars whose HFR/FWHM/eccentricity differ strongly from nearby stars.
- `Show heatmap`: overlays the interpolated eccentricity map.
- `Heatmap opacity`: controls only the heatmap layer opacity and does not recompute analysis.
- `Image zoom`: zooms the displayed image. Mouse wheel zoom and drag panning are also supported.

## Tuning Difficult Frames

For galaxy fields, Moon gradients, light pollution, or vignetting, start with:

```text
Patch size: 128
Detection threshold: 2.0 to 3.0
Stars to inspect: 2000 to 2500
Local outlier filter: 0.0
```

If too few stars are detected, lower the detection threshold or try patch sizes of `64`, `96`, `128`, and `192`. Keep the outlier filter at `0.0` until stars are detected, then raise it only if bad detections are visible.

The debug log shows intermediate counts such as local maxima found, candidates after separation, rejected saturated/blended/low-SNR stars, and final stars used. If `Local maxima above threshold` is near zero, detection thresholding/background estimation is the issue. If candidates are found but `Final stars` is zero, measurement rejection is the issue.

## Future Work

- TODO: add PSF/Moffat fitting alongside second moments.
- TODO: integrate focus sweeps so focus variation does not masquerade as field quality.
- TODO: add coma-corrector spacing diagnostics.
- TODO: add sensor-tilt discrimination.
- TODO: add a primary-bolt calibration workflow, without automatic bolt control.

## Notes On NINA Integration

The plugin follows the current NINA plugin template pattern:

- `IPluginManifest` is exported through `PluginBase`.
- The imaging-tab panel is exported as `IDockableVM`.
- The WPF `ResourceDictionary` is exported through MEF.
- The dockable `DataTemplate` key uses the fully qualified ViewModel name plus `_Dockable`.
