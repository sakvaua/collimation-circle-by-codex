namespace CollimationAssistant.Core.Analysis;

public sealed record StarMeasurement(
    double CentroidX,
    double CentroidY,
    double Fwhm,
    double Hfr,
    double MajorAxis,
    double MinorAxis,
    double Eccentricity,
    double OrientationRadians,
    double RoundnessScore,
    double Peak,
    double Snr);
