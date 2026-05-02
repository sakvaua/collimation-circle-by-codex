using System.ComponentModel.Composition;
using System.IO;
using System.Windows.Input;
using System.Windows.Media.Imaging;
using CollimationAssistant.Core.Analysis;
using CollimationAssistant.Core.Field;
using CollimationAssistant.Core.Image;
using CollimationAssistant.Core.Statistics;
using CollimationAssistant.NINAPlugin.Commands;
using CollimationAssistant.NINAPlugin.Imaging;
using Microsoft.Win32;
using NINA.Equipment.Interfaces.ViewModel;
using NINA.Profile.Interfaces;
using NINA.WPF.Base.ViewModel;

namespace CollimationAssistant.NINAPlugin;

[Export(typeof(IDockableVM))]
public sealed class NewtonianCollimationDockableVM : DockableVM {
    private readonly IImageControlVM imageControl;
    private readonly CollimationAnalyzer analyzer = new();
    private PixelImage? currentImage;
    private CollimationAnalysisResult? lastAnalysisResult;
    private BitmapSource? baseImage;
    private BitmapSource? heatmapImage;
    private BitmapSource? annotationImage;
    private string sourceDescription = "No image analyzed";
    private string statusText = "Load a FITS image or analyze the current NINA image.";
    private string debugLog = "No analysis has run yet.";
    private int starsUsed;
    private double medianFwhm;
    private double medianHfr;
    private double medianEccentricity;
    private double roundestCenterX;
    private double roundestCenterY;
    private double offsetX;
    private double offsetY;
    private double offsetPercent;
    private double imageZoom = 1.0;
    private int detectionStarLimit = 800;
    private int localPatchSizePixels = 128;
    private double detectionThresholdSigma = 5.0;
    private double localOutlierRejectionStrength = 0.0;
    private bool showEccentricityHeatmap = true;
    private double heatmapOpacity = 0.42;
    private string direction = "centered";
    private string prompt = "Roundest-field estimate will appear here.";

    [ImportingConstructor]
    public NewtonianCollimationDockableVM(IProfileService profileService, IImageControlVM imageControl) : base(profileService) {
        this.imageControl = imageControl;
        Title = "Newtonian Collimation Assistant";
        AnalyzeCurrentImageCommand = new AsyncRelayCommand(AnalyzeCurrentImage);
        LoadStaticImageCommand = new AsyncRelayCommand(LoadStaticImage);
        ReanalyzeLoadedImageCommand = new RelayCommand(ReanalyzeLoadedImage, () => currentImage is not null);
        ClearResultsCommand = new RelayCommand(ClearResults);
    }

    public override bool IsTool => true;
    public override string ContentId => "NewtonianCollimationAssistant";

    public ICommand AnalyzeCurrentImageCommand { get; }
    public ICommand LoadStaticImageCommand { get; }
    public ICommand ReanalyzeLoadedImageCommand { get; }
    public ICommand ClearResultsCommand { get; }

    public BitmapSource? BaseImage {
        get => baseImage;
        private set {
            baseImage = value;
            RaisePropertyChanged();
        }
    }

    public BitmapSource? HeatmapImage {
        get => heatmapImage;
        private set {
            heatmapImage = value;
            RaisePropertyChanged();
            RaisePropertyChanged(nameof(DisplayedHeatmapImage));
        }
    }

    public BitmapSource? DisplayedHeatmapImage => ShowEccentricityHeatmap ? HeatmapImage : null;

    public BitmapSource? AnnotationImage {
        get => annotationImage;
        private set {
            annotationImage = value;
            RaisePropertyChanged();
        }
    }

    public double ImageZoom {
        get => imageZoom;
        set {
            imageZoom = Math.Clamp(value, 0.1, 8.0);
            RaisePropertyChanged();
        }
    }

    public int DetectionStarLimit {
        get => detectionStarLimit;
        set {
            detectionStarLimit = Math.Clamp(value, 50, 2500);
            RaisePropertyChanged();
        }
    }

    public int LocalPatchSizePixels {
        get => localPatchSizePixels;
        set {
            localPatchSizePixels = Math.Clamp(value, 32, 512);
            RaisePropertyChanged();
        }
    }

    public double DetectionThresholdSigma {
        get => detectionThresholdSigma;
        set {
            detectionThresholdSigma = Math.Clamp(value, 2.0, 10.0);
            RaisePropertyChanged();
        }
    }

    public double LocalOutlierRejectionStrength {
        get => localOutlierRejectionStrength;
        set {
            localOutlierRejectionStrength = Math.Clamp(value, 0.0, 5.0);
            RaisePropertyChanged();
        }
    }

    public bool ShowEccentricityHeatmap {
        get => showEccentricityHeatmap;
        set {
            showEccentricityHeatmap = value;
            RaisePropertyChanged();
            RaisePropertyChanged(nameof(DisplayedHeatmapImage));
        }
    }

    public double HeatmapOpacity {
        get => heatmapOpacity;
        set {
            heatmapOpacity = Math.Clamp(value, 0.0, 0.9);
            RaisePropertyChanged();
        }
    }

    public string SourceDescription {
        get => sourceDescription;
        private set {
            sourceDescription = value;
            RaisePropertyChanged();
        }
    }

    public string StatusText {
        get => statusText;
        private set {
            statusText = value;
            RaisePropertyChanged();
        }
    }

    public string DebugLog {
        get => debugLog;
        private set {
            debugLog = value;
            RaisePropertyChanged();
        }
    }

    public int StarsUsed {
        get => starsUsed;
        private set {
            starsUsed = value;
            RaisePropertyChanged();
        }
    }

    public double MedianFwhm {
        get => medianFwhm;
        private set {
            medianFwhm = value;
            RaisePropertyChanged();
        }
    }

    public double MedianHfr {
        get => medianHfr;
        private set {
            medianHfr = value;
            RaisePropertyChanged();
        }
    }

    public double MedianEccentricity {
        get => medianEccentricity;
        private set {
            medianEccentricity = value;
            RaisePropertyChanged();
        }
    }

    public double RoundestCenterX {
        get => roundestCenterX;
        private set {
            roundestCenterX = value;
            RaisePropertyChanged();
        }
    }

    public double RoundestCenterY {
        get => roundestCenterY;
        private set {
            roundestCenterY = value;
            RaisePropertyChanged();
        }
    }

    public double OffsetX {
        get => offsetX;
        private set {
            offsetX = value;
            RaisePropertyChanged();
        }
    }

    public double OffsetY {
        get => offsetY;
        private set {
            offsetY = value;
            RaisePropertyChanged();
        }
    }

    public double OffsetPercent {
        get => offsetPercent;
        private set {
            offsetPercent = value;
            RaisePropertyChanged();
        }
    }

    public string Direction {
        get => direction;
        private set {
            direction = value;
            RaisePropertyChanged();
        }
    }

    public string Prompt {
        get => prompt;
        private set {
            prompt = value;
            RaisePropertyChanged();
        }
    }

    private Task AnalyzeCurrentImage() {
        if (imageControl.Image is null) {
            StatusText = "No current NINA image is available in the image panel.";
            return Task.CompletedTask;
        }

        currentImage = BitmapSourceImageAdapter.FromBitmapSource(imageControl.Image);
        SourceDescription = "Current NINA image";
        RaiseReanalyzeCanExecuteChanged();
        AnalyzeLoadedImage();
        return Task.CompletedTask;
    }

    private Task LoadStaticImage() {
        var dialog = new OpenFileDialog {
            Title = "Load Static Image",
            Filter = "FITS images (*.fit;*.fits)|*.fit;*.fits|Bitmap images (*.tif;*.tiff;*.png;*.jpg;*.jpeg)|*.tif;*.tiff;*.png;*.jpg;*.jpeg|All files (*.*)|*.*"
        };

        if (dialog.ShowDialog() != true) {
            return Task.CompletedTask;
        }

        var extension = Path.GetExtension(dialog.FileName).ToLowerInvariant();
        currentImage = extension is ".fit" or ".fits"
            ? FitsImageReader.Read(dialog.FileName)
            : BitmapSourceImageAdapter.FromBitmapSource(BitmapSourceImageAdapter.LoadBitmap(dialog.FileName));

        SourceDescription = Path.GetFileName(dialog.FileName);
        RaiseReanalyzeCanExecuteChanged();
        AnalyzeLoadedImage();
        return Task.CompletedTask;
    }

    private void AnalyzeLoadedImage() {
        if (currentImage is null) {
            return;
        }

        try {
            StatusText = "Analyzing star shapes...";
            var result = analyzer.Analyze(currentImage, BuildStarOptions());
            ApplyResult(result);
            StatusText = result.Field.HasUsableEstimate ? "Analysis complete." : "Analysis complete, but the field estimate needs more valid stars per bin.";
        } catch (Exception ex) {
            StatusText = $"Analysis failed: {ex.Message}";
        }
    }

    private void ReanalyzeLoadedImage() {
        if (currentImage is null) {
            StatusText = "No loaded image is available to reanalyze.";
            return;
        }

        AnalyzeLoadedImage();
    }

    private void ApplyResult(CollimationAnalysisResult result) {
        lastAnalysisResult = result;
        StarsUsed = result.Stars.Count;
        MedianFwhm = SafeMedian(result.Stars.Select(star => star.Fwhm));
        MedianHfr = SafeMedian(result.Stars.Select(star => star.Hfr));
        MedianEccentricity = SafeMedian(result.Stars.Select(star => star.Eccentricity));
        RoundestCenterX = result.Field.RoundestCenterX;
        RoundestCenterY = result.Field.RoundestCenterY;
        OffsetX = result.Field.OffsetX;
        OffsetY = result.Field.OffsetY;
        OffsetPercent = result.Field.OffsetPercentOfFrame;
        Direction = result.Field.Direction;
        Prompt = result.Field.Prompt;
        DebugLog = result.Diagnostics.ToReport(BuildStarOptions()) + Environment.NewLine + BuildFieldDebug(result.Field);
        RenderImageLayers(result);
    }

    private void ClearResults() {
        currentImage = null;
        lastAnalysisResult = null;
        BaseImage = null;
        HeatmapImage = null;
        AnnotationImage = null;
        SourceDescription = "No image analyzed";
        StatusText = "Results cleared.";
        StarsUsed = 0;
        MedianFwhm = 0;
        MedianHfr = 0;
        MedianEccentricity = 0;
        RoundestCenterX = 0;
        RoundestCenterY = 0;
        OffsetX = 0;
        OffsetY = 0;
        OffsetPercent = 0;
        Direction = "centered";
        Prompt = "Roundest-field estimate will appear here.";
        DebugLog = "No analysis has run yet.";
        RaiseReanalyzeCanExecuteChanged();
    }

    private void RenderImageLayers(CollimationAnalysisResult result) {
        BaseImage = OverlayRenderer.RenderBaseImage(result.Image);
        HeatmapImage = OverlayRenderer.RenderHeatmapLayer(result.Image.Width, result.Image.Height, result.Field);
        AnnotationImage = OverlayRenderer.RenderAnnotationLayer(result.Image, result.Stars, result.Field);
    }

    private static string BuildFieldDebug(FieldQualityResult field) {
        if (field.EccentricityMap is null) {
            return "Heatmap: not enough stars to build eccentricity map.";
        }

        var supportedCells = field.EccentricityMap.Cells.Count(cell => cell.IsSupported);
        return $"Heatmap: {field.EccentricityMap.Columns} x {field.EccentricityMap.Rows}, supported cells {supportedCells:N0}, smoothing radius {field.EccentricityMap.SmoothingRadius:F1} px, selected X {field.RoundestCenterX:F1}, Y {field.RoundestCenterY:F1}";
    }

    private StarDetectionOptions BuildStarOptions() {
        return new StarDetectionOptions {
            MaxStars = DetectionStarLimit,
            LocalPatchSizePixels = LocalPatchSizePixels,
            ThresholdSigma = DetectionThresholdSigma,
            LocalOutlierRejectionStrength = LocalOutlierRejectionStrength
        };
    }

    private void RaiseReanalyzeCanExecuteChanged() {
        if (ReanalyzeLoadedImageCommand is RelayCommand relayCommand) {
            relayCommand.RaiseCanExecuteChanged();
        }
    }

    private static double SafeMedian(IEnumerable<double> values) {
        var median = RobustStatistics.Median(values);
        return double.IsFinite(median) ? median : 0;
    }
}
