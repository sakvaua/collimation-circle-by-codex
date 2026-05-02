using System.Globalization;
using System.Text;

namespace CollimationAssistant.Core.Analysis;

public sealed class StarAnalysisDiagnostics {
    private readonly List<double> patchBackgrounds = new();
    private readonly List<double> patchNoises = new();

    public int ImageWidth { get; set; }
    public int ImageHeight { get; set; }
    public int PatchSizePixels { get; set; }
    public int PatchColumns { get; set; }
    public int PatchRows { get; set; }
    public int PixelsScanned { get; set; }
    public int PeaksAboveThreshold { get; set; }
    public int LocalMaximaAboveThreshold { get; set; }
    public int CandidatesBeforeSeparation { get; set; }
    public int CandidatesAfterSeparation { get; set; }
    public int RejectedSaturated { get; set; }
    public int RejectedBlended { get; set; }
    public int RejectedLowFlux { get; set; }
    public int RejectedLowSnr { get; set; }
    public int RejectedEdge { get; set; }
    public int RejectedEccentricity { get; set; }
    public int RejectedLocalOutlier { get; set; }
    public int FinalStars { get; set; }

    public void AddPatchStats(double background, double noise) {
        patchBackgrounds.Add(background);
        patchNoises.Add(noise);
    }

    public string ToReport(StarDetectionOptions options) {
        var builder = new StringBuilder();
        builder.AppendLine(CultureInfo.InvariantCulture, $"Image: {ImageWidth} x {ImageHeight}");
        builder.AppendLine(CultureInfo.InvariantCulture, $"Detection: patch {PatchSizePixels}px, threshold {options.ThresholdSigma:F1} sigma, max candidates {options.MaxStars}");
        builder.AppendLine(CultureInfo.InvariantCulture, $"Patches: {PatchColumns} x {PatchRows}");
        builder.AppendLine(CultureInfo.InvariantCulture, $"Patch background median/min/max: {Median(patchBackgrounds):F1} / {Min(patchBackgrounds):F1} / {Max(patchBackgrounds):F1}");
        builder.AppendLine(CultureInfo.InvariantCulture, $"Patch noise median/min/max: {Median(patchNoises):F2} / {Min(patchNoises):F2} / {Max(patchNoises):F2}");
        builder.AppendLine(CultureInfo.InvariantCulture, $"Pixels scanned: {PixelsScanned:N0}");
        builder.AppendLine(CultureInfo.InvariantCulture, $"Pixels above local threshold: {PeaksAboveThreshold:N0}");
        builder.AppendLine(CultureInfo.InvariantCulture, $"Local maxima above threshold: {LocalMaximaAboveThreshold:N0}");
        builder.AppendLine(CultureInfo.InvariantCulture, $"Candidates before/after separation: {CandidatesBeforeSeparation:N0} / {CandidatesAfterSeparation:N0}");
        builder.AppendLine(CultureInfo.InvariantCulture, $"Rejected saturated: {RejectedSaturated:N0}");
        builder.AppendLine(CultureInfo.InvariantCulture, $"Rejected blended: {RejectedBlended:N0}");
        builder.AppendLine(CultureInfo.InvariantCulture, $"Rejected low flux: {RejectedLowFlux:N0}");
        builder.AppendLine(CultureInfo.InvariantCulture, $"Rejected low SNR: {RejectedLowSnr:N0}");
        builder.AppendLine(CultureInfo.InvariantCulture, $"Rejected edge: {RejectedEdge:N0}");
        builder.AppendLine(CultureInfo.InvariantCulture, $"Rejected eccentric/outlier shape: {RejectedEccentricity:N0}");
        builder.AppendLine(CultureInfo.InvariantCulture, $"Rejected local-neighborhood outlier: {RejectedLocalOutlier:N0}");
        builder.Append(CultureInfo.InvariantCulture, $"Final stars: {FinalStars:N0}");
        return builder.ToString();
    }

    private static double Median(List<double> values) {
        if (values.Count == 0) {
            return 0;
        }

        var sorted = values.Order().ToArray();
        var mid = sorted.Length / 2;
        return sorted.Length % 2 == 0 ? (sorted[mid - 1] + sorted[mid]) / 2.0 : sorted[mid];
    }

    private static double Min(List<double> values) {
        return values.Count == 0 ? 0 : values.Min();
    }

    private static double Max(List<double> values) {
        return values.Count == 0 ? 0 : values.Max();
    }
}
