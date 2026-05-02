using CollimationAssistant.Core.Image;
using CollimationAssistant.Core.Statistics;

namespace CollimationAssistant.Core.Analysis;

public sealed class StarDetector {
    public IReadOnlyList<StarCandidate> Detect(PixelImage image, StarDetectionOptions options, StarAnalysisDiagnostics? diagnostics = null) {
        var backgroundGrid = LocalBackgroundGrid.Create(image, options.LocalPatchSizePixels, diagnostics);

        var candidates = new List<StarCandidate>();
        for (var y = options.EdgeMarginPixels; y < image.Height - options.EdgeMarginPixels; y++) {
            for (var x = options.EdgeMarginPixels; x < image.Width - options.EdgeMarginPixels; x++) {
                if (diagnostics is not null) {
                    diagnostics.PixelsScanned++;
                }
                var value = image[x, y];
                var localStats = backgroundGrid.GetStats(x, y);
                var signal = value - localStats.Background;
                var threshold = options.ThresholdSigma * localStats.Noise;
                if (signal < threshold) {
                    continue;
                }

                if (diagnostics is not null) {
                    diagnostics.PeaksAboveThreshold++;
                }
                if (!IsLocalSignalMaximum(image, backgroundGrid, x, y, signal)) {
                    continue;
                }

                if (diagnostics is not null) {
                    diagnostics.LocalMaximaAboveThreshold++;
                }
                candidates.Add(new StarCandidate(x, y, value, localStats.Background, localStats.Noise));
            }
        }

        if (diagnostics is not null) {
            diagnostics.CandidatesBeforeSeparation = candidates.Count;
        }

        var selected = KeepSeparatedBrightest(candidates, options.MinSeparationPixels, options.MaxStars);
        if (diagnostics is not null) {
            diagnostics.CandidatesAfterSeparation = selected.Count;
        }

        return selected;
    }

    private static bool IsLocalSignalMaximum(PixelImage image, LocalBackgroundGrid backgroundGrid, int x, int y, double signal) {
        for (var yy = y - 1; yy <= y + 1; yy++) {
            for (var xx = x - 1; xx <= x + 1; xx++) {
                if (xx == x && yy == y) {
                    continue;
                }

                var neighborStats = backgroundGrid.GetStats(xx, yy);
                var neighborSignal = image[xx, yy] - neighborStats.Background;
                if (neighborSignal >= signal) {
                    return false;
                }
            }
        }

        return true;
    }

    private static IReadOnlyList<StarCandidate> KeepSeparatedBrightest(List<StarCandidate> candidates, int minSeparation, int maxStars) {
        var minDistanceSquared = minSeparation * minSeparation;
        var selected = new List<StarCandidate>(Math.Min(candidates.Count, maxStars));

        foreach (var candidate in candidates.OrderByDescending(candidate => candidate.Peak)) {
            var tooClose = selected.Any(existing => {
                var dx = existing.X - candidate.X;
                var dy = existing.Y - candidate.Y;
                return dx * dx + dy * dy < minDistanceSquared;
            });

            if (!tooClose) {
                selected.Add(candidate);
                if (selected.Count >= maxStars) {
                    break;
                }
            }
        }

        return selected.OrderBy(candidate => candidate.Y).ThenBy(candidate => candidate.X).ToArray();
    }

    private sealed class LocalBackgroundGrid {
        private readonly int patchSize;
        private readonly int columns;
        private readonly int rows;
        private readonly LocalStats[,] stats;

        private LocalBackgroundGrid(int patchSize, int columns, int rows, LocalStats[,] stats) {
            this.patchSize = patchSize;
            this.columns = columns;
            this.rows = rows;
            this.stats = stats;
        }

        public static LocalBackgroundGrid Create(PixelImage image, int requestedPatchSize, StarAnalysisDiagnostics? diagnostics) {
            var patchSize = Math.Clamp(requestedPatchSize, 32, Math.Max(32, Math.Min(image.Width, image.Height)));
            var columns = Math.Max(1, (int)Math.Ceiling(image.Width / (double)patchSize));
            var rows = Math.Max(1, (int)Math.Ceiling(image.Height / (double)patchSize));
            var stats = new LocalStats[columns, rows];
            if (diagnostics is not null) {
                diagnostics.PatchSizePixels = patchSize;
                diagnostics.PatchColumns = columns;
                diagnostics.PatchRows = rows;
            }

            for (var row = 0; row < rows; row++) {
                for (var column = 0; column < columns; column++) {
                    stats[column, row] = CalculatePatchStats(image, column * patchSize, row * patchSize, patchSize);
                    diagnostics?.AddPatchStats(stats[column, row].Background, stats[column, row].Noise);
                }
            }

            return new LocalBackgroundGrid(patchSize, columns, rows, stats);
        }

        public LocalStats GetStats(int x, int y) {
            var column = Math.Clamp(x / patchSize, 0, columns - 1);
            var row = Math.Clamp(y / patchSize, 0, rows - 1);
            return stats[column, row];
        }

        private static LocalStats CalculatePatchStats(PixelImage image, int startX, int startY, int patchSize) {
            var endX = Math.Min(image.Width, startX + patchSize);
            var endY = Math.Min(image.Height, startY + patchSize);
            var values = new List<double>((endX - startX) * (endY - startY));

            for (var y = startY; y < endY; y++) {
                for (var x = startX; x < endX; x++) {
                    values.Add(image[x, y]);
                }
            }

            var background = RobustStatistics.Median(values);
            var lowerHalfDeviations = values
                .Where(value => value <= background)
                .Select(value => background - value)
                .ToArray();
            var lowerMad = lowerHalfDeviations.Length >= 10 ? RobustStatistics.Median(lowerHalfDeviations) : double.NaN;
            var fullMad = RobustStatistics.MedianAbsoluteDeviation(values, background);
            var chosenMad = double.IsFinite(lowerMad) && lowerMad > 0 ? lowerMad : fullMad;
            var noise = Math.Max(1e-6, 1.4826 * chosenMad);
            return new LocalStats(background, noise);
        }
    }

    private readonly record struct LocalStats(double Background, double Noise);
}
