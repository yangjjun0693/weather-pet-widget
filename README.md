# Weather Pet - Desktop Weather Widget

A lightweight Linux desktop widget with an animated vector-drawn pet that reacts to real-time weather.

## Features

- **Real-time Weather**: Fetches data from Open-Meteo API (no API key required)
- **Auto Location**: IP-based geolocation via ip-api.com with manual city fallback
- **Animated Vector Pet**: Soft rounded body with ears, expressive eyes, and mouth
- **Dynamic Accessories**: Scarf, coat, umbrella, sunglasses, sunhat based on weather
- **Weather-Reactive States**: Rain, snow, heat, wind, storm animations
- **Minimal Weather Dialog**: Click pet to see temperature and condition
- **Transparent Window**: Clean desktop integration

## System Requirements

### Ubuntu/Debian:
```bash
sudo apt update
sudo apt install python3-gi python3-requests gir1.2-gtk-4.0
```

### Fedora:
```bash
sudo dnf install python3-gobject python3-requests gtk4
```

### Arch Linux:
```bash
sudo pacman -S python-gobject python-requests gtk4
```

### openSUSE:
```bash
sudo zypper install python3-gobject python3-requests gtk4
```

## Installation

```bash
git clone https://github.com/yangjjun0693/weather-pet-widget
cd weather-pet-widget
chmod +x weather_pet.py
./weather_pet.py
```

## Configuration

Config at `~/.config/weather_pet/config.json`:
```json
{ "manual_city": "Tokyo" }
```

Set a city name or leave empty for auto IP detection.

Cache at `~/.cache/weather_pet/weather_cache.json`.

## Wayland vs X11

On Wayland, window positioning is blocked by the compositor. The app auto-detects Wayland and re-executes under XWayland (`GDK_BACKEND=x11`) for positioning.

Force manually:
```bash
GDK_BACKEND=x11 ./weather_pet.py
```

## Usage

- **Click** pet → shows minimal weather dialog (temp + condition)
- **Middle-click** pet → refresh weather
- Pet updates weather every 3 minutes

## Weather Rules for Pet Appearance

| Condition | Accessory / State |
|-----------|-------------------|
| Temp < 5°C | Winter coat |
| Temp 5-10°C | Scarf |
| Rain prob > 40% | Umbrella |
| Rain prob > 70% | Raincoat |
| UV Index > 6 | Sunglasses |
| UV Index > 8 | Sun hat |
| Temp > 28°C | Hot/sweating |
| Wind > 20 km/h | Blown away |
| Thunderstorm | Storm w/ lightning |
| Snow | Snowflake |

## Architecture

```
weather_pet.py
├── WeatherService        # API calls, geolocation, caching
├── PixelPetWidget        # GTK DrawingArea with cairo vector rendering
├── WeatherDialog         # Click-activated minimal weather card
├── SettingsDialog        # City configuration
��── WeatherPetApp         # Main Gtk.Application
```

## Troubleshooting

**Pet not showing**: Ensure compositor is running (GNOME Shell, Mutter, Picom, etc.)

**Transparent background issues**: Add to GTK settings:
```ini
# ~/.config/gtk-4.0/gtk.css
window { background-color: transparent; }
```

**Location wrong**: Check `~/.config/weather_pet/config.json` or set manual city.

## License

MIT License

## Credits

- Weather data: [Open-Meteo](https://open-meteo.com/)
- Geolocation: [ip-api.com](https://ip-api.com/)
- Built with GTK4, PyGObject, Cairo