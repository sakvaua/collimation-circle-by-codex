using System.ComponentModel.Composition;
using System.Windows;

namespace CollimationAssistant.NINAPlugin.Views;

[Export(typeof(ResourceDictionary))]
public partial class NewtonianCollimationResourceDictionary : ResourceDictionary {
    public NewtonianCollimationResourceDictionary() {
        InitializeComponent();
    }
}
