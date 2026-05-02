namespace CollimationAssistant.Core.Field;

public static class DirectionFormatter {
    public static string Format(double offsetX, double offsetY, int imageWidth, int imageHeight, double centeredThresholdPercent = 0.05) {
        var threshold = Math.Min(imageWidth, imageHeight) * centeredThresholdPercent;
        var horizontal = Math.Abs(offsetX) <= threshold ? string.Empty : offsetX < 0 ? "left" : "right";
        var vertical = Math.Abs(offsetY) <= threshold ? string.Empty : offsetY < 0 ? "upper" : "lower";

        if (string.IsNullOrEmpty(horizontal) && string.IsNullOrEmpty(vertical)) {
            return "centered";
        }

        if (string.IsNullOrEmpty(horizontal)) {
            return vertical;
        }

        if (string.IsNullOrEmpty(vertical)) {
            return horizontal;
        }

        return $"{vertical}-{horizontal}";
    }

    public static string BuildPrompt(string direction) {
        if (direction == "centered") {
            return "Roundest stars are already near the sensor center. Do not interpret this as perfect collimation; use it as a centering cue.";
        }

        return $"Roundest stars are {direction} of center. Adjust primary collimation to move this region toward the image center.";
    }
}
