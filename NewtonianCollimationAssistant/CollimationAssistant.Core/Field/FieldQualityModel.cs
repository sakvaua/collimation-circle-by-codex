using CollimationAssistant.Core.Analysis;
using CollimationAssistant.Core.Statistics;

namespace CollimationAssistant.Core.Field;

public sealed class FieldQualityModel {
    public FieldQualityResult Estimate(int imageWidth, int imageHeight, IReadOnlyList<StarMeasurement> stars, FieldQualityOptions? options = null) {
        options ??= new FieldQualityOptions();
        var bins = BuildBins(imageWidth, imageHeight, stars, options);
        var eccentricityMap = BuildEccentricityMap(imageWidth, imageHeight, stars, options);
        var bestMapCell = eccentricityMap?.Cells
            .Where(cell => cell.IsSupported)
            .OrderBy(cell => cell.Score)
            .FirstOrDefault();
        var best = bins.Where(bin => bin.IsUsable).OrderBy(bin => bin.Score).FirstOrDefault();
        var imageCenterX = imageWidth / 2.0;
        var imageCenterY = imageHeight / 2.0;
        var bestX = bestMapCell?.CenterX ?? best?.CenterX;
        var bestY = bestMapCell?.CenterY ?? best?.CenterY;

        if (bestX is null || bestY is null) {
            const string direction = "centered";
            return new FieldQualityResult(
                bins,
                eccentricityMap,
                imageCenterX,
                imageCenterY,
                0,
                0,
                0,
                direction,
                "Not enough valid stars per field bin to estimate the roundest region.",
                false);
        }

        var offsetX = bestX.Value - imageCenterX;
        var offsetY = bestY.Value - imageCenterY;
        var diagonal = Math.Sqrt(imageWidth * imageWidth + imageHeight * imageHeight);
        var offsetPercent = 100.0 * Math.Sqrt(offsetX * offsetX + offsetY * offsetY) / diagonal;
        var formatted = DirectionFormatter.Format(offsetX, offsetY, imageWidth, imageHeight);

        return new FieldQualityResult(
            bins,
            eccentricityMap,
            bestX.Value,
            bestY.Value,
            offsetX,
            offsetY,
            offsetPercent,
            formatted,
            DirectionFormatter.BuildPrompt(formatted),
            true);
    }

    private static EccentricityMap? BuildEccentricityMap(int width, int height, IReadOnlyList<StarMeasurement> stars, FieldQualityOptions options) {
        if (stars.Count < options.HeatmapMinimumStars) {
            return null;
        }

        var columns = Math.Clamp(options.HeatmapColumns, 16, 256);
        var aspectRows = Math.Max(12, (int)Math.Round(columns * height / (double)Math.Max(1, width)));
        var rows = Math.Clamp(options.HeatmapRows > 0 ? options.HeatmapRows : aspectRows, 12, 256);
        var cellWidth = width / (double)columns;
        var cellHeight = height / (double)rows;
        var diagonal = Math.Sqrt(width * width + height * height);
        var radius = Math.Max(Math.Max(cellWidth, cellHeight) * 2.0, diagonal * options.HeatmapSmoothingRadiusFraction);
        var maxDistance = radius * Math.Max(1.0, options.HeatmapMaxDistanceMultiplier);
        var maxDistanceSquared = maxDistance * maxDistance;
        var globalMedianHfr = RobustStatistics.Median(stars.Select(star => star.Hfr));
        if (!double.IsFinite(globalMedianHfr) || globalMedianHfr <= 0) {
            globalMedianHfr = 1;
        }

        var cells = new List<EccentricityMapCell>(columns * rows);
        for (var row = 0; row < rows; row++) {
            for (var column = 0; column < columns; column++) {
                var centerX = (column + 0.5) * cellWidth;
                var centerY = (row + 0.5) * cellHeight;
                var weightSum = 0.0;
                var eccentricitySum = 0.0;
                var hfrSum = 0.0;
                var supportingStars = 0;
                var nearestDistanceSquared = double.PositiveInfinity;

                foreach (var star in stars) {
                    var dx = star.CentroidX - centerX;
                    var dy = star.CentroidY - centerY;
                    var distanceSquared = dx * dx + dy * dy;
                    nearestDistanceSquared = Math.Min(nearestDistanceSquared, distanceSquared);
                    if (distanceSquared > maxDistanceSquared) {
                        continue;
                    }

                    supportingStars++;
                    var qualityWeight = 1.0 / (1.0 + Math.Max(0, star.Eccentricity));
                    var weight = qualityWeight / (distanceSquared + radius * radius);
                    weightSum += weight;
                    eccentricitySum += weight * star.Eccentricity;
                    hfrSum += weight * star.Hfr;
                }

                var supported = supportingStars >= options.HeatmapMinimumStars;
                var interpolatedEccentricity = supported ? eccentricitySum / weightSum : double.NaN;
                var interpolatedHfr = supported ? hfrSum / weightSum : double.NaN;
                var hfrRatio = supported ? RobustStatistics.Clamp(interpolatedHfr / globalMedianHfr, 0.75, 1.25) : double.NaN;
                var hfrPenalty = supported ? (hfrRatio - 0.75) / 0.5 : double.NaN;
                var score = supported
                    ? options.EccentricityWeight * interpolatedEccentricity + options.SizeWeight * hfrPenalty
                    : double.PositiveInfinity;

                cells.Add(new EccentricityMapCell(
                    column,
                    row,
                    centerX,
                    centerY,
                    interpolatedEccentricity,
                    interpolatedHfr,
                    score,
                    supportingStars,
                    Math.Sqrt(nearestDistanceSquared),
                    supported));
            }
        }

        return new EccentricityMap(columns, rows, cellWidth, cellHeight, radius, cells);
    }

    private static IReadOnlyList<FieldQualityBin> BuildBins(int width, int height, IReadOnlyList<StarMeasurement> stars, FieldQualityOptions options) {
        var grouped = new List<StarMeasurement>[options.GridColumns, options.GridRows];
        for (var column = 0; column < options.GridColumns; column++) {
            for (var row = 0; row < options.GridRows; row++) {
                grouped[column, row] = new List<StarMeasurement>();
            }
        }

        foreach (var star in stars) {
            var column = Math.Clamp((int)(star.CentroidX / width * options.GridColumns), 0, options.GridColumns - 1);
            var row = Math.Clamp((int)(star.CentroidY / height * options.GridRows), 0, options.GridRows - 1);
            grouped[column, row].Add(star);
        }

        var globalMedianHfr = RobustStatistics.Median(stars.Select(star => star.Hfr));
        if (!double.IsFinite(globalMedianHfr) || globalMedianHfr <= 0) {
            globalMedianHfr = 1;
        }

        var bins = new List<FieldQualityBin>(options.GridColumns * options.GridRows);
        for (var row = 0; row < options.GridRows; row++) {
            for (var column = 0; column < options.GridColumns; column++) {
                var binStars = grouped[column, row];
                var centerX = (column + 0.5) * width / options.GridColumns;
                var centerY = (row + 0.5) * height / options.GridRows;
                var usable = binStars.Count >= options.MinimumStarsPerBin;
                var medianHfr = RobustStatistics.Median(binStars.Select(star => star.Hfr));
                var medianEccentricity = RobustStatistics.Median(binStars.Select(star => star.Eccentricity));
                var sizeRatio = RobustStatistics.Clamp(medianHfr / globalMedianHfr, 0.75, 1.25);
                var sizeScore = (sizeRatio - 0.75) / 0.5;
                var score = usable
                    ? options.EccentricityWeight * medianEccentricity + options.SizeWeight * sizeScore
                    : double.PositiveInfinity;

                bins.Add(new FieldQualityBin(column, row, centerX, centerY, binStars.Count, medianHfr, medianEccentricity, score, usable));
            }
        }

        return bins;
    }
}
