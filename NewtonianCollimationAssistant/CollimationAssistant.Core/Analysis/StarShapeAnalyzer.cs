using CollimationAssistant.Core.Image;
using CollimationAssistant.Core.Statistics;

namespace CollimationAssistant.Core.Analysis;

public sealed class StarShapeAnalyzer {
    private readonly StarDetector detector;

    public StarShapeAnalyzer() : this(new StarDetector()) {
    }

    public StarShapeAnalyzer(StarDetector detector) {
        this.detector = detector;
    }

    public IReadOnlyList<StarMeasurement> Analyze(PixelImage image, StarDetectionOptions? options = null, StarAnalysisDiagnostics? diagnostics = null) {
        options ??= new StarDetectionOptions();
        var (min, max) = image.GetRange();
        var saturation = min + (max - min) * options.SaturationPercentileOfRange;
        var globalSample = SamplePixels(image.Pixels);
        var globalMedian = RobustStatistics.Median(globalSample);
        var globalNoise = Math.Max(1e-6, 1.4826 * RobustStatistics.MedianAbsoluteDeviation(globalSample, globalMedian));

        var stars = new List<StarMeasurement>();
        foreach (var candidate in detector.Detect(image, options, diagnostics)) {
            var candidateNoise = double.IsFinite(candidate.Noise) ? candidate.Noise : globalNoise;
            var measurement = TryMeasure(image, candidate, options, saturation, candidateNoise, out var rejectionReason);
            if (measurement is not null) {
                stars.Add(measurement);
            } else {
                CountRejection(diagnostics, rejectionReason);
            }
        }

        var filtered = FilterLocalOutliers(stars, options);
        if (diagnostics is not null) {
            diagnostics.RejectedLocalOutlier = stars.Count - filtered.Count;
        }

        return filtered;
    }

    public static double CalculateEccentricity(double majorAxis, double minorAxis) {
        if (majorAxis <= 0 || minorAxis <= 0) {
            return double.NaN;
        }

        if (minorAxis > majorAxis) {
            (majorAxis, minorAxis) = (minorAxis, majorAxis);
        }

        return Math.Sqrt(Math.Max(0, 1.0 - (minorAxis * minorAxis) / (majorAxis * majorAxis)));
    }

    public static IReadOnlyList<StarMeasurement> FilterLocalOutliers(IReadOnlyList<StarMeasurement> stars, StarDetectionOptions options) {
        if (options.LocalOutlierRejectionStrength <= 0 || stars.Count < options.LocalOutlierNeighborCount + 2) {
            return stars;
        }

        var tolerance = Math.Max(1.4, 6.0 - options.LocalOutlierRejectionStrength * 0.8);
        var kept = new List<StarMeasurement>(stars.Count);

        foreach (var star in stars) {
            var neighbors = stars
                .Where(other => !ReferenceEquals(other, star))
                .OrderBy(other => DistanceSquared(star, other))
                .Take(options.LocalOutlierNeighborCount)
                .ToArray();

            if (neighbors.Length < 5) {
                kept.Add(star);
                continue;
            }

            var hfrScore = RobustZ(star.Hfr, neighbors.Select(other => other.Hfr), 0.15);
            var fwhmScore = RobustZ(star.Fwhm, neighbors.Select(other => other.Fwhm), 0.15);
            var eccentricityScore = RobustZ(star.Eccentricity, neighbors.Select(other => other.Eccentricity), 0.05);
            var roundnessScore = RobustZ(star.RoundnessScore, neighbors.Select(other => other.RoundnessScore), 0.05);
            var worstScore = Math.Max(Math.Max(hfrScore, fwhmScore), Math.Max(eccentricityScore, roundnessScore));

            if (worstScore <= tolerance) {
                kept.Add(star);
            }
        }

        return kept;
    }

    private static double DistanceSquared(StarMeasurement left, StarMeasurement right) {
        var dx = left.CentroidX - right.CentroidX;
        var dy = left.CentroidY - right.CentroidY;
        return dx * dx + dy * dy;
    }

    private static double RobustZ(double value, IEnumerable<double> localValues, double relativeFloor) {
        var values = localValues.ToArray();
        var median = RobustStatistics.Median(values);
        var mad = RobustStatistics.MedianAbsoluteDeviation(values, median);
        var floor = Math.Max(relativeFloor * Math.Abs(median), relativeFloor);
        var scale = Math.Max(1.4826 * mad, floor);
        return Math.Abs(value - median) / scale;
    }

    private static StarMeasurement? TryMeasure(PixelImage image, StarCandidate candidate, StarDetectionOptions options, double saturation, double globalNoise, out MeasurementRejectionReason rejectionReason) {
        rejectionReason = MeasurementRejectionReason.None;
        if (candidate.Peak >= saturation) {
            rejectionReason = MeasurementRejectionReason.Saturated;
            return null;
        }

        var apertureRadius = options.ApertureRadiusPixels;
        var localBackground = EstimateLocalBackground(image, candidate.X, candidate.Y, apertureRadius);
        var fluxSamples = new List<(double Radius, double Flux)>();
        var weightedX = 0.0;
        var weightedY = 0.0;
        var totalFlux = 0.0;
        var noiseAccumulator = 0.0;
        var localPeakCount = 0;

        for (var y = candidate.Y - apertureRadius; y <= candidate.Y + apertureRadius; y++) {
            for (var x = candidate.X - apertureRadius; x <= candidate.X + apertureRadius; x++) {
                var dx = x - candidate.X;
                var dy = y - candidate.Y;
                var radius = Math.Sqrt(dx * dx + dy * dy);
                if (radius > apertureRadius) {
                    continue;
                }

                var signal = Math.Max(0, image[x, y] - localBackground);
                if (signal <= 0) {
                    continue;
                }

                if (radius > 2 && image[x, y] > candidate.Peak * 0.65 && IsLocalPeak(image, x, y)) {
                    localPeakCount++;
                }

                totalFlux += signal;
                noiseAccumulator += signal + globalNoise * globalNoise;
                weightedX += x * signal;
                weightedY += y * signal;
                fluxSamples.Add((radius, signal));
            }
        }

        if (localPeakCount > 0) {
            rejectionReason = MeasurementRejectionReason.Blended;
            return null;
        }

        if (totalFlux < options.MinFlux) {
            rejectionReason = MeasurementRejectionReason.LowFlux;
            return null;
        }

        var snr = totalFlux / Math.Sqrt(Math.Max(1e-6, noiseAccumulator));
        if (snr < options.MinSnr) {
            rejectionReason = MeasurementRejectionReason.LowSnr;
            return null;
        }

        var centroidX = weightedX / totalFlux;
        var centroidY = weightedY / totalFlux;
        if (centroidX < options.EdgeMarginPixels || centroidX > image.Width - options.EdgeMarginPixels ||
            centroidY < options.EdgeMarginPixels || centroidY > image.Height - options.EdgeMarginPixels) {
            rejectionReason = MeasurementRejectionReason.Edge;
            return null;
        }

        var (mxx, myy, mxy) = CalculateSecondMoments(image, centroidX, centroidY, apertureRadius, localBackground, totalFlux);
        var trace = mxx + myy;
        var delta = Math.Sqrt(Math.Max(0, (mxx - myy) * (mxx - myy) + 4 * mxy * mxy));
        var lambdaMajor = Math.Max(1e-6, (trace + delta) / 2.0);
        var lambdaMinor = Math.Max(1e-6, (trace - delta) / 2.0);
        var majorAxis = 2.355 * Math.Sqrt(lambdaMajor);
        var minorAxis = 2.355 * Math.Sqrt(lambdaMinor);
        var eccentricity = CalculateEccentricity(majorAxis, minorAxis);

        if (!double.IsFinite(eccentricity) || eccentricity > options.MaxEccentricity) {
            rejectionReason = MeasurementRejectionReason.Eccentricity;
            return null;
        }

        var fwhm = 2.355 * Math.Sqrt((lambdaMajor + lambdaMinor) / 2.0);
        var hfr = CalculateHfr(fluxSamples, totalFlux);
        var orientation = 0.5 * Math.Atan2(2 * mxy, mxx - myy);
        var roundnessScore = eccentricity + 0.03 * Math.Max(0, hfr - 2.5);

        return new StarMeasurement(centroidX, centroidY, fwhm, hfr, majorAxis, minorAxis, eccentricity, orientation, roundnessScore, candidate.Peak, snr);
    }

    private static void CountRejection(StarAnalysisDiagnostics? diagnostics, MeasurementRejectionReason rejectionReason) {
        if (diagnostics is null) {
            return;
        }

        switch (rejectionReason) {
            case MeasurementRejectionReason.Saturated:
                diagnostics.RejectedSaturated++;
                break;
            case MeasurementRejectionReason.Blended:
                diagnostics.RejectedBlended++;
                break;
            case MeasurementRejectionReason.LowFlux:
                diagnostics.RejectedLowFlux++;
                break;
            case MeasurementRejectionReason.LowSnr:
                diagnostics.RejectedLowSnr++;
                break;
            case MeasurementRejectionReason.Edge:
                diagnostics.RejectedEdge++;
                break;
            case MeasurementRejectionReason.Eccentricity:
                diagnostics.RejectedEccentricity++;
                break;
        }
    }

    private enum MeasurementRejectionReason {
        None,
        Saturated,
        Blended,
        LowFlux,
        LowSnr,
        Edge,
        Eccentricity
    }

    private static IEnumerable<double> SamplePixels(double[] pixels) {
        var stride = Math.Max(1, pixels.Length / 200_000);
        for (var i = 0; i < pixels.Length; i += stride) {
            yield return pixels[i];
        }
    }

    private static double EstimateLocalBackground(PixelImage image, int centerX, int centerY, int apertureRadius) {
        var samples = new List<double>();
        var inner = apertureRadius + 2;
        var outer = apertureRadius + 6;

        for (var y = Math.Max(0, centerY - outer); y <= Math.Min(image.Height - 1, centerY + outer); y++) {
            for (var x = Math.Max(0, centerX - outer); x <= Math.Min(image.Width - 1, centerX + outer); x++) {
                var dx = x - centerX;
                var dy = y - centerY;
                var radius = Math.Sqrt(dx * dx + dy * dy);
                if (radius >= inner && radius <= outer) {
                    samples.Add(image[x, y]);
                }
            }
        }

        return samples.Count == 0 ? 0 : RobustStatistics.Median(samples);
    }

    private static bool IsLocalPeak(PixelImage image, int x, int y) {
        for (var yy = y - 1; yy <= y + 1; yy++) {
            for (var xx = x - 1; xx <= x + 1; xx++) {
                if (xx == x && yy == y) {
                    continue;
                }

                if (xx < 0 || yy < 0 || xx >= image.Width || yy >= image.Height) {
                    continue;
                }

                if (image[xx, yy] >= image[x, y]) {
                    return false;
                }
            }
        }

        return true;
    }

    private static (double Mxx, double Myy, double Mxy) CalculateSecondMoments(PixelImage image, double centroidX, double centroidY, int apertureRadius, double background, double totalFlux) {
        var mxx = 0.0;
        var myy = 0.0;
        var mxy = 0.0;
        var startX = Math.Max(0, (int)Math.Floor(centroidX) - apertureRadius);
        var endX = Math.Min(image.Width - 1, (int)Math.Ceiling(centroidX) + apertureRadius);
        var startY = Math.Max(0, (int)Math.Floor(centroidY) - apertureRadius);
        var endY = Math.Min(image.Height - 1, (int)Math.Ceiling(centroidY) + apertureRadius);

        for (var y = startY; y <= endY; y++) {
            for (var x = startX; x <= endX; x++) {
                var dx = x - centroidX;
                var dy = y - centroidY;
                if (Math.Sqrt(dx * dx + dy * dy) > apertureRadius) {
                    continue;
                }

                var signal = Math.Max(0, image[x, y] - background);
                mxx += signal * dx * dx;
                myy += signal * dy * dy;
                mxy += signal * dx * dy;
            }
        }

        return (mxx / totalFlux, myy / totalFlux, mxy / totalFlux);
    }

    private static double CalculateHfr(List<(double Radius, double Flux)> samples, double totalFlux) {
        samples.Sort((left, right) => left.Radius.CompareTo(right.Radius));
        var halfFlux = totalFlux / 2.0;
        var cumulative = 0.0;

        foreach (var (radius, flux) in samples) {
            cumulative += flux;
            if (cumulative >= halfFlux) {
                return radius;
            }
        }

        return samples.Count == 0 ? double.NaN : samples[^1].Radius;
    }
}
