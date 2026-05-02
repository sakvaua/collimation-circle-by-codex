namespace CollimationAssistant.Core.Statistics;

public static class RobustStatistics {
    public static double Median(IEnumerable<double> values) {
        var sorted = values.Where(double.IsFinite).Order().ToArray();
        if (sorted.Length == 0) {
            return double.NaN;
        }

        var mid = sorted.Length / 2;
        return sorted.Length % 2 == 0 ? (sorted[mid - 1] + sorted[mid]) / 2.0 : sorted[mid];
    }

    public static double MedianAbsoluteDeviation(IEnumerable<double> values, double median) {
        var deviations = values.Where(double.IsFinite).Select(value => Math.Abs(value - median));
        return Median(deviations);
    }

    public static double Clamp(double value, double min, double max) {
        if (value < min) {
            return min;
        }

        return value > max ? max : value;
    }
}
