namespace CollimationAssistant.Core.Field;

public sealed record FieldQualityResult(
    IReadOnlyList<FieldQualityBin> Bins,
    EccentricityMap? EccentricityMap,
    double RoundestCenterX,
    double RoundestCenterY,
    double OffsetX,
    double OffsetY,
    double OffsetPercentOfFrame,
    string Direction,
    string Prompt,
    bool HasUsableEstimate);
