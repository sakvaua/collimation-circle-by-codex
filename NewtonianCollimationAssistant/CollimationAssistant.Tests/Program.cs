using CollimationAssistant.Core.Analysis;
using CollimationAssistant.Core.Field;
using CollimationAssistant.Core.Synthetic;

var tests = new (string Name, Action Run)[] {
    ("eccentricity calculation", EccentricityCalculation),
    ("direction formatting", DirectionFormatting),
    ("grid aggregation", GridAggregation),
    ("local outlier filtering", LocalOutlierFiltering),
    ("synthetic roundest-region estimation", SyntheticRoundestRegion)
};

var failures = 0;
foreach (var test in tests) {
    try {
        test.Run();
        Console.WriteLine($"PASS {test.Name}");
    } catch (Exception ex) {
        failures++;
        Console.WriteLine($"FAIL {test.Name}: {ex.Message}");
    }
}

return failures == 0 ? 0 : 1;

static void EccentricityCalculation() {
    var eccentricity = StarShapeAnalyzer.CalculateEccentricity(5, 3);
    AssertNear(0.8, eccentricity, 1e-9, "Expected sqrt(1 - 3^2 / 5^2).");
}

static void DirectionFormatting() {
    AssertEqual("upper-left", DirectionFormatter.Format(-100, -100, 1000, 800));
    AssertEqual("upper", DirectionFormatter.Format(2, -100, 1000, 800));
    AssertEqual("right", DirectionFormatter.Format(100, 2, 1000, 800));
    AssertEqual("centered", DirectionFormatter.Format(10, 10, 1000, 800));
}

static void GridAggregation() {
    var stars = new List<StarMeasurement>();
    AddBinStars(stars, 100, 80, 0.08, 2.0);
    AddBinStars(stars, 500, 80, 0.35, 2.1);
    AddBinStars(stars, 100, 500, 0.40, 2.0);
    AddBinStars(stars, 500, 500, 0.45, 1.8);

    var model = new FieldQualityModel();
    var result = model.Estimate(600, 600, stars, new FieldQualityOptions {
        GridColumns = 3,
        GridRows = 3,
        MinimumStarsPerBin = 2
    });

    AssertEqual("upper-left", result.Direction);
    AssertTrue(result.RoundestCenterX < 300 && result.RoundestCenterY < 300, "Roundest bin should be in the upper-left quadrant.");
}

static void LocalOutlierFiltering() {
    var stars = new List<StarMeasurement>();
    for (var i = 0; i < 14; i++) {
        stars.Add(new StarMeasurement(100 + i * 8, 100 + i * 2, 4.2, 2.1, 4, 3.8, 0.31, 0, 0.32, 1000, 100));
    }

    stars.Add(new StarMeasurement(150, 108, 14, 7, 15, 4, 0.96, 0, 1.1, 1000, 100));
    var filtered = StarShapeAnalyzer.FilterLocalOutliers(stars, new StarDetectionOptions {
        LocalOutlierRejectionStrength = 5,
        LocalOutlierNeighborCount = 8
    });

    AssertEqual(14, filtered.Count);
}

static void SyntheticRoundestRegion() {
    var image = new SyntheticImageGenerator().GenerateQuadrantField(320, 240, "upper-left");
    var analyzer = new CollimationAnalyzer();
    var result = analyzer.Analyze(
        image,
        new StarDetectionOptions {
            ThresholdSigma = 4,
            MinSnr = 6,
            ApertureRadiusPixels = 8,
            EdgeMarginPixels = 12,
            MaxEccentricity = 0.9
        },
        new FieldQualityOptions {
            GridColumns = 4,
            GridRows = 4,
            MinimumStarsPerBin = 1
        });

    AssertTrue(result.Stars.Count > 12, "Synthetic image should produce a useful star sample.");
    AssertEqual("upper-left", result.Field.Direction);
}

static void AddBinStars(List<StarMeasurement> stars, double x, double y, double eccentricity, double hfr) {
    for (var i = 0; i < 4; i++) {
        stars.Add(new StarMeasurement(x + i * 5, y + i * 3, hfr * 2, hfr, 4, 4 * Math.Sqrt(1 - eccentricity * eccentricity), eccentricity, 0, eccentricity, 1000, 100));
    }
}

static void AssertNear(double expected, double actual, double tolerance, string message) {
    if (Math.Abs(expected - actual) > tolerance) {
        throw new InvalidOperationException($"{message} Expected {expected}, got {actual}.");
    }
}

static void AssertEqual<T>(T expected, T actual) where T : notnull {
    if (!EqualityComparer<T>.Default.Equals(expected, actual)) {
        throw new InvalidOperationException($"Expected {expected}, got {actual}.");
    }
}

static void AssertTrue(bool condition, string message) {
    if (!condition) {
        throw new InvalidOperationException(message);
    }
}
