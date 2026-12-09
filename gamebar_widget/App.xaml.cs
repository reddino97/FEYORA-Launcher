using System;
using Windows.ApplicationModel.Activation;
using Windows.Foundation;
using Windows.Storage;
using Windows.UI.Xaml;
using Windows.UI.Xaml.Controls;
using Microsoft.Gaming.XboxGameBar;

namespace Feyora.GameBarWidget
{
    sealed partial class App : Application
    {
        private XboxGameBarWidget widget;

        public App() { InitializeComponent(); }

        protected override async void OnActivated(IActivatedEventArgs args)
        {
            var protocol = args as IProtocolActivatedEventArgs;
            var widgetArgs = protocol?.Uri.Scheme == "ms-gamebarwidget"
                ? args as XboxGameBarWidgetActivatedEventArgs : null;

            if (widgetArgs != null && widgetArgs.IsLaunchActivation)
            {
                var frame = new Frame();
                Window.Current.Content = frame;
                widget = new XboxGameBarWidget(widgetArgs, Window.Current.CoreWindow, frame);
                frame.Navigate(typeof(WidgetPage), widget);
                Window.Current.Closed += (s, e) => widget = null;
                Window.Current.Activate();
                // Migrate the old wide widget once; preserve later user resizing.
                if (!ApplicationData.Current.LocalSettings.Values.ContainsKey("VerticalLayoutVersion"))
                {
                    try
                    {
                        if (await widget.TryResizeWindowAsync(new Size(420, 700)))
                            ApplicationData.Current.LocalSettings.Values["VerticalLayoutVersion"] = 1;
                    }
                    catch { /* Game Bar may clamp size on compact displays. */ }
                }
                return;
            }

            base.OnActivated(args);
        }

        protected override void OnLaunched(LaunchActivatedEventArgs e)
        {
            var frame = Window.Current.Content as Frame ?? new Frame();
            Window.Current.Content = frame;
            if (frame.Content == null) frame.Navigate(typeof(MainPage));
            Window.Current.Activate();
        }
    }
}
