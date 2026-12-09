using System;
using Windows.System;
using Windows.UI.Xaml;
using Windows.UI.Xaml.Controls;
using Windows.UI.Xaml.Navigation;

namespace Feyora.FseHome
{
    public sealed partial class HomePage : Page
    {
        bool launchRequested;

        public HomePage() { InitializeComponent(); }

        protected override async void OnNavigatedTo(NavigationEventArgs e)
        {
            base.OnNavigatedTo(e);
            if (launchRequested) return;
            launchRequested = true;
            try
            {
                var launched = await Launcher.LaunchUriAsync(new Uri("feyora-hud://action/launcher"));
                if (launched)
                {
                    Application.Current.Exit();
                    return;
                }
                StatusText.Text = "Non riesco ad avviare FEYORA. Installa prima il launcher desktop.";
            }
            catch (Exception ex)
            {
                StatusText.Text = "FEYORA non è disponibile: " + ex.Message;
            }
        }
    }
}
