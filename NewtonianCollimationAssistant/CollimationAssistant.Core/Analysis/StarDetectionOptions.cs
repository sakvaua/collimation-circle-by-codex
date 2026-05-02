namespace CollimationAssistant.Core.Analysis;

public sealed class StarDetectionOptions {
    public int EdgeMarginPixels { get; init; } = 12;
    public int ApertureRadiusPixels { get; init; } = 8;
    public int MinSeparationPixels { get; init; } = 8;
    public int MaxStars { get; init; } = 800;
    public int LocalPatchSizePixels { get; init; } = 128;
    public double ThresholdSigma { get; init; } = 5.0;
    public double SaturationPercentileOfRange { get; init; } = 0.98;
    public double MinSnr { get; init; } = 8.0;
    public double MaxEccentricity { get; init; } = 0.92;
    public double MinFlux { get; init; } = 30.0;
    public double LocalOutlierRejectionStrength { get; init; } = 0.0;
    public int LocalOutlierNeighborCount { get; init; } = 10;
}
