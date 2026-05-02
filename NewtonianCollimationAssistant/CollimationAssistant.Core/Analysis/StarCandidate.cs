namespace CollimationAssistant.Core.Analysis;

public sealed record StarCandidate(int X, int Y, double Peak, double Background = double.NaN, double Noise = double.NaN);
