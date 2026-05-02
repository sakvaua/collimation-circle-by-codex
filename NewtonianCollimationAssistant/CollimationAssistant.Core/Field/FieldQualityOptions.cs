namespace CollimationAssistant.Core.Field;

public sealed class FieldQualityOptions {
    public int GridColumns { get; init; } = 5;
    public int GridRows { get; init; } = 5;
    public int MinimumStarsPerBin { get; init; } = 2;
    public double EccentricityWeight { get; init; } = 0.75;
    public double SizeWeight { get; init; } = 0.25;
    public int HeatmapColumns { get; init; } = 96;
    public int HeatmapRows { get; init; } = 64;
    public double HeatmapSmoothingRadiusFraction { get; init; } = 0.04;
    public double HeatmapMaxDistanceMultiplier { get; init; } = 3.0;
    public int HeatmapMinimumStars { get; init; } = 3;
}
