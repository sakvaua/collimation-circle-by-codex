namespace CollimationAssistant.Core.Field;

public sealed record EccentricityMapCell(
    int Column,
    int Row,
    double CenterX,
    double CenterY,
    double InterpolatedEccentricity,
    double InterpolatedHfr,
    double Score,
    int SupportingStars,
    double NearestStarDistance,
    bool IsSupported);
