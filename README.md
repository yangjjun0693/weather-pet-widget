# Weather Pet - Retro Pixel-Art Desktop Weather Widget

A lightweight Linux desktop widget featuring an animated pixel-art pet that reacts to real-time weather and provides outfit recommendations.

## Features

- **Real-time Weather**: Fetches data from Open-Meteo API (no API key required)
- **Auto Location**: IP-based geolocation via ip-api.com with manual city fallback
- **Animated Pixel Pet**: Cat-like mascot with idle, blink, bounce animations
- **Dynamic Accessories**: Pet wears scarf, coat, umbrella, sunglasses, sunhat based on weather
- **Weather-Reactive States**: Rain, snow, heat, wind, storm animations
- **Outfit Recommendations**: Click pet for detailed weather card with clothing advice
- **System Tray Integration**: AppIndicator3 support for GNOME/Unity
- **Transparent Window**: RGBA visual support for clean desktop integration
- **Low Memory**: ~15-25MB RAM usage

## System Requirements

### Ubuntu/Debian:
```bash
sudo apt update
sudo apt install python3-gi python3-requests gir1.2-gtk-4.0
# Optional (GTK3 only, for system tray):
sudo apt install gir1.2-appindicator3-0.1
```

### Fedora:
```bash
sudo dnf install python3-gobject python3-requests gtk4
# Optional (GTK3 only):
sudo dnf install libappindicator-gtk3
```

### Arch Linux:
```bash
sudo pacman -S python-gobject python-requests gtk4
# Optional (GTK3 only):
sudo pacman -S libappindicator-gtk3
```

### openSUSE:
```bash
sudo zypper install python3-gobject python3-requests gtk4
# Optional (GTK3 only):
sudo zypper install libappindicator-gtk3
```

## Installation

### Quick Install (User-level):
```bash
git clone <repo-url> weather-pet-widget
cd weather-pet-widget
chmod +x weather_pet.py
./weather_pet.py
```

### System-wide Install:
```bash
sudo cp weather_pet.py /usr/local/bin/weather-pet
sudo cp weather-pet.desktop /usr/share/applications/
```

### Autostart on Login (GNOME):
```bash
mkdir -p ~/.config/autostart
cp weather-pet.desktop ~/.config/autostart/
```

### Systemd User Service (Alternative):
```bash
mkdir -p ~/.config/systemd/user
cp weather-pet.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable weather-pet.service
systemctl --user start weather-pet.service
```

## Configuration

The widget stores config at `~/.config/weather_pet/config.json`:
```json
{
  "manual_city": "Tokyo"
}
```

Set a city name for manual location, or leave empty/null for auto IP detection.

Cache stored at `~/.cache/weather_pet/weather_cache.json`.

## Wayland vs X11

**On Wayland sessions**, window positioning is blocked by design (the compositor controls window placement). The install script provides a launcher that automatically uses **XWayland** (`GDK_BACKEND=x11`) which enables window positioning.

To force XWayland manually:
```bash
GDK_BACKEND=x11 weather-pet
```

For native Wayland positioning (no X11), install `gtk4-layer-shell` and integrate it into the script. GNOME Shell extensions are another option for true Wayland widgets.

## Usage

- **Click** the pet to show/hide weather popover with outfit recommendations
- **Right-click** system tray icon for menu (Show, Refresh, Quit)
- **Settings** button in popover to change manual city location
- Pet automatically updates weather every 3 minutes

## Weather Rules for Pet Appearance

| Condition | Accessory / State |
|-----------|-------------------|
| Temp < 5°C | Winter coat |
| Temp 5-10°C | Scarf |
| Rain probability > 40% | Umbrella |
| Rain probability > 70% | Raincoat |
| UV Index > 6 | Sunglasses |
| UV Index > 8 | Sun hat |
| Temp > 28°C | Hot/sweating animation |
| Wind > 20 km/h | Blown away animation |
| Thunderstorm | Storm animation with lightning |
| Snow | Snowflake animation |

## Architecture

```
weather_pet.py
├── WeatherService          # API calls, geolocation, caching
├── PixelPetWidget          # GTK DrawingArea with cairo rendering
├── WeatherPopover          # Click-activated recommendation card
├── SettingsDialog          # City configuration dialog
└── WeatherPetApp           # Main Gtk.Application with AppIndicator
```

## Pixel Art Assets

All pixel art is embedded as ASCII arrays in the source - no external image files needed. The pet is rendered via cairo text drawing with monospace font.

To customize pet appearance, modify `PIXEL_PET_FRAMES` and `ACCESSORY_PIXELS` dictionaries in the source.

## Troubleshooting

**Pet not showing**: Ensure compositor is running (GNOME Shell, Mutter, Picom, etc.)

**Transparent background issues**: Add to GTK settings:
```ini
# ~/.config/gtk-4.0/gtk.css
window { background-color: transparent; }
```

**Indicator not appearing**: The system tray indicator uses AppIndicator3 (GTK3 library). For GTK4, it's optional and may not work. Install `libappindicator-gtk3` and ensure `appindicator` GNOME extension is enabled. The widget works fully as a floating desktop window without the tray indicator.

**Location wrong**: Check `~/.config/weather_pet/config.json` or run with manual city.

## License

MIT License - Feel free to modify and distribute.

## Credits

- Weather data: [Open-Meteo](https://open-meteo.com/)
- Geolocation: [ip-api.com](https://ip-api.com/)
- Built with GTK4, PyGObject, Cairo