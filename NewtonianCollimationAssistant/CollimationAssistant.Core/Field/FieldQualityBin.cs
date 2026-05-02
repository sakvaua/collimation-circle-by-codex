namespace CollimationAssistant.Core.Field;

public sealed record FieldQualityBin(
    int Column,
    int Row,
    double CenterX,
    double CenterY,
    int StarCount,
    double MedianHfr,
    double MedianEccentricity,
    double Score,
    bool IsUsable);
