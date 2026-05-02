using System.ComponentModel.Composition;
using NINA.Plugin;
using NINA.Plugin.Interfaces;

namespace CollimationAssistant.NINAPlugin;

[Export(typeof(IPluginManifest))]
public sealed class NewtonianCollimationPlugin : PluginBase {
}
