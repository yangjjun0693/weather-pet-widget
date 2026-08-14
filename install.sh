#!/bin/bash
# Weather Pet - Quick Install Script

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
INSTALL_DIR="$HOME/.local/bin"
DESKTOP_DIR="$HOME/.local/share/applications"
AUTOSTART_DIR="$HOME/.config/autostart"

echo "=== Weather Pet Installer ==="
echo ""

# Detect distribution
if [ -f /etc/os-release ]; then
    . /etc/os-release
    DISTRO=$ID
else
    DISTRO="unknown"
fi

echo "Detected distribution: $DISTRO"
echo ""

# Install dependencies
echo "Installing system dependencies..."
case $DISTRO in
    ubuntu|debian|linuxmint|pop)
        sudo apt update && sudo apt install -y python3-gi python3-requests gir1.2-gtk-4.0
        # Optional: System tray indicator (GTK3 only)
        sudo apt install -y gir1.2-appindicator3-0.1 2>/dev/null || true
        ;;
    fedora|rhel|centos|rocky|almalinux)
        sudo dnf install -y python3-gobject python3-requests gtk4
        # Optional: System tray indicator (GTK3 only)
        sudo dnf install -y libappindicator-gtk3 2>/dev/null || true
        ;;
    arch|manjaro|endeavouros)
        sudo pacman -S --needed python-gobject python-requests gtk4
        # Optional: System tray indicator (GTK3 only)
        sudo pacman -S --needed libappindicator-gtk3 2>/dev/null || true
        ;;
    opensuse*)
        sudo zypper install -y python3-gobject python3-requests gtk4
        # Optional: System tray indicator (GTK3 only)
        sudo zypper install -y libappindicator-gtk3 2>/dev/null || true
        ;;
    *)
        echo "Unknown distribution. Please install manually:"
        echo "  python3-gi, python3-requests, gir1.2-gtk-4.0"
        echo "  Optional (for system tray, GTK3 only): gir1.2-appindicator3-0.1"
        echo ""
        read -p "Continue anyway? (y/N) " -n 1 -r
        echo ""
        if [[ ! $REPLY =~ ^[Yy]$ ]]; then
            exit 1
        fi
        ;;
esac

# Create directories
mkdir -p "$INSTALL_DIR" "$DESKTOP_DIR" "$AUTOSTART_DIR"

# Copy files
echo "Installing Weather Pet..."
cp "$SCRIPT_DIR/weather_pet.py" "$INSTALL_DIR/weather-pet"
chmod +x "$INSTALL_DIR/weather-pet"

# Create launcher that handles Wayland/X11
cat > "$INSTALL_DIR/weather-pet-launcher" << 'LAUNCHER_EOF'
#!/bin/bash
# Weather Pet launcher - uses XWayland on Wayland sessions for window positioning

if [ "$XDG_SESSION_TYPE" = "wayland" ]; then
    export GDK_BACKEND=x11
fi

exec /home/user/.local/bin/weather-pet "$@"
LAUNCHER_EOF
chmod +x "$INSTALL_DIR/weather-pet-launcher"

# Update desktop file with launcher path
sed "s|Exec=.*|Exec=$INSTALL_DIR/weather-pet-launcher|" "$SCRIPT_DIR/weather-pet.desktop" > "$DESKTOP_DIR/weather-pet.desktop"

# Install autostart
cp "$DESKTOP_DIR/weather-pet.desktop" "$AUTOSTART_DIR/weather-pet.desktop"

echo ""
echo "=== Installation Complete ==="
echo ""
echo "Weather Pet installed to: $INSTALL_DIR/weather-pet"
echo "Desktop entry: $DESKTOP_DIR/weather-pet.desktop"
echo "Autostart enabled: $AUTOSTART_DIR/weather-pet.desktop"
echo ""
echo "To run now: weather-pet"
echo "To run on next login: Automatic (autostart enabled)"
echo ""
echo "Configuration: ~/.config/weather_pet/config.json"
echo "Cache: ~/.cache/weather_pet/weather_cache.json"
echo ""
echo "Note: On Wayland sessions, the launcher automatically uses XWayland"
echo "      to enable window positioning. For native Wayland layer-shell,"
echo "      install 'gtk4-layer-shell' and modify the script."