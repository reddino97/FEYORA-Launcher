using System;
using System.Collections.Generic;
using System.Text;
using System.Threading;
using LibreHardwareMonitor.Hardware;

namespace Feyora.PerformanceSensors
{
    internal sealed class SensorVisitor : IVisitor
    {
        public readonly Dictionary<string, object> Values = new Dictionary<string, object>();

        public void VisitComputer(IComputer computer) => computer.Traverse(this);

        public void VisitHardware(IHardware hardware)
        {
            hardware.Update();
            foreach (IHardware child in hardware.SubHardware) child.Accept(this);
            foreach (ISensor sensor in hardware.Sensors) VisitSensorValue(hardware, sensor);
        }

        private void VisitSensorValue(IHardware hardware, ISensor sensor)
        {
            if (!sensor.Value.HasValue) return;
            string name = sensor.Name.ToLowerInvariant();
            float value = sensor.Value.Value;

            if (hardware.HardwareType == HardwareType.Cpu && sensor.SensorType == SensorType.Load &&
                (name.Contains("total") || name.Contains("cpu total")))
                Values["cpu_percent"] = Math.Max(0, Math.Min(100, value));

            if (hardware.HardwareType == HardwareType.Memory && sensor.SensorType == SensorType.Data)
            {
                // LibreHardwareMonitor reports Memory Data sensors in GiB.
                if (name.Contains("used")) Values["ram_used_gb"] = Math.Max(0, value);
                if (name.Contains("available") || name.Contains("free")) Values["ram_free_gb"] = Math.Max(0, value);
            }

            bool gpu = hardware.HardwareType == HardwareType.GpuNvidia ||
                       hardware.HardwareType == HardwareType.GpuAmd ||
                       hardware.HardwareType == HardwareType.GpuIntel;
            if (!gpu) return;

            if (sensor.SensorType == SensorType.Load &&
                (name.Contains("core") || name.Contains("gpu core") || name.Contains("d3d")) &&
                !Values.ContainsKey("gpu_percent"))
                Values["gpu_percent"] = Math.Max(0, Math.Min(100, value));

            // Dedicated GPU memory sensors are preferred; shared D3D memory is not VRAM.
            bool dedicatedMemory = name.Contains("memory") && !name.Contains("shared") && !name.Contains("d3d");
            if (dedicatedMemory && (sensor.SensorType == SensorType.SmallData || sensor.SensorType == SensorType.Data))
            {
                double megabytes = sensor.SensorType == SensorType.SmallData ? value : value * 1024.0;
                if (name.Contains("used") && !Values.ContainsKey("vram_used_mb"))
                    Values["vram_used_mb"] = Math.Max(0, megabytes);
                if ((name.Contains("total") || name.Contains("available")) && !Values.ContainsKey("vram_total_mb"))
                    Values["vram_total_mb"] = Math.Max(0, megabytes);
            }
        }

        public void VisitSensor(ISensor sensor) { }
        public void VisitParameter(IParameter parameter) { }
    }

    internal static class Program
    {
        private static string ToJson(Dictionary<string, object> values)
        {
            var json = new StringBuilder("{");
            bool first = true;
            foreach (var item in values)
            {
                if (!first) json.Append(',');
                first = false;
                json.Append('"').Append(item.Key).Append("\":");
                if (item.Value is string)
                    json.Append('"').Append(((string)item.Value).Replace("\\", "\\\\").Replace("\"", "\\\"")).Append('"');
                else if (item.Value is bool)
                    json.Append((bool)item.Value ? "true" : "false");
                else
                    json.Append(Convert.ToString(item.Value, System.Globalization.CultureInfo.InvariantCulture));
            }
            return json.Append('}').ToString();
        }

        private static int Main()
        {
            Console.OutputEncoding = new UTF8Encoding(false);
            var computer = new Computer
            {
                IsCpuEnabled = true,
                IsGpuEnabled = true,
                IsMemoryEnabled = true,
            };

            try
            {
                computer.Open();
                while (true)
                {
                    var visitor = new SensorVisitor();
                    try
                    {
                        computer.Accept(visitor);
                        visitor.Values["ok"] = true;
                    }
                    catch (Exception ex)
                    {
                        visitor.Values["ok"] = false;
                        visitor.Values["error"] = ex.GetType().Name;
                    }
                    visitor.Values["time"] = DateTimeOffset.UtcNow.ToUnixTimeMilliseconds();
                    Console.WriteLine(ToJson(visitor.Values));
                    Console.Out.Flush();
                    Thread.Sleep(1000);
                }
            }
            catch (Exception ex)
            {
                Console.Error.WriteLine(ex.GetType().Name + ": " + ex.Message);
                return 1;
            }
            finally
            {
                computer.Close();
            }
        }
    }
}
