using CollimationAssistant.Core.Field;
using CollimationAssistant.Core.Image;

namespace CollimationAssistant.Core.Analysis;

public sealed record CollimationAnalysisResult(
    PixelImage Image,
    IReadOnlyList<StarMeasurement> Stars,
    FieldQualityResult Field,
    StarAnalysisDiagnostics Diagnostics);
