using CollimationAssistant.Core.Field;
using CollimationAssistant.Core.Image;

namespace CollimationAssistant.Core.Analysis;

public sealed class CollimationAnalyzer {
    private readonly StarShapeAnalyzer starShapeAnalyzer;
    private readonly FieldQualityModel fieldQualityModel;

    public CollimationAnalyzer() : this(new StarShapeAnalyzer(), new FieldQualityModel()) {
    }

    public CollimationAnalyzer(StarShapeAnalyzer starShapeAnalyzer, FieldQualityModel fieldQualityModel) {
        this.starShapeAnalyzer = starShapeAnalyzer;
        this.fieldQualityModel = fieldQualityModel;
    }

    public CollimationAnalysisResult Analyze(PixelImage image, StarDetectionOptions? starOptions = null, FieldQualityOptions? fieldOptions = null) {
        starOptions ??= new StarDetectionOptions();
        var diagnostics = new StarAnalysisDiagnostics {
            ImageWidth = image.Width,
            ImageHeight = image.Height
        };
        var stars = starShapeAnalyzer.Analyze(image, starOptions, diagnostics);
        var field = fieldQualityModel.Estimate(image.Width, image.Height, stars, fieldOptions);
        diagnostics.FinalStars = stars.Count;
        return new CollimationAnalysisResult(image, stars, field, diagnostics);
    }
}
