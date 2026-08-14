#!/usr/bin/env python3
"""
Weather Pet - A lightweight desktop widget with a pixel-art pet that reacts to weather.
Requires: python3-gi, gir1.2-gtk-4.0, python3-requests
Optional: gir1.2-appindicator3-0.1 (for system tray, GTK3 only)
"""

import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Gdk', '4.0')
gi.require_version('GLib', '2.0')
gi.require_version('Gio', '2.0')

from gi.repository import Gtk, Gdk, GLib, GdkPixbuf, Gio
import cairo
import requests
import json
import os
import sys
import math
from threading import Thread
from dataclasses import dataclass
from typing import Optional, Dict, Any
from enum import Enum

# Optional AppIndicator3 (GTK3 only) - handle gracefully
try:
    gi.require_version('AppIndicator3', '0.1')
    from gi.repository import AppIndicator3
    HAS_APP_INDICATOR = True
except (ImportError, ValueError):
    HAS_APP_INDICATOR = False
    AppIndicator3 = None


class WeatherCode(Enum):
    CLEAR = 0
    MAINLY_CLEAR = 1
    PARTLY_CLOUDY = 2
    OVERCAST = 3
    FOG = 45
    DEPOSITING_RIME_FOG = 48
    LIGHT_DRIZZLE = 51
    MODERATE_DRIZZLE = 53
    DENSE_DRIZZLE = 55
    LIGHT_FREEZING_DRIZZLE = 56
    DENSE_FREEZING_DRIZZLE = 57
    SLIGHT_RAIN = 61
    MODERATE_RAIN = 63
    HEAVY_RAIN = 65
    LIGHT_FREEZING_RAIN = 66
    HEAVY_FREEZING_RAIN = 67
    SLIGHT_SNOW = 71
    MODERATE_SNOW = 73
    HEAVY_SNOW = 75
    SNOW_GRAINS = 77
    SLIGHT_RAIN_SHOWERS = 80
    MODERATE_RAIN_SHOWERS = 81
    VIOLENT_RAIN_SHOWERS = 82
    SLIGHT_SNOW_SHOWERS = 85
    HEAVY_SNOW_SHOWERS = 86
    THUNDERSTORM = 95
    THUNDERSTORM_HAIL = 96
    THUNDERSTORM_HEAVY_HAIL = 99


@dataclass
class WeatherData:
    temperature: float
    precipitation_probability: int
    uv_index: float
    wind_speed: float
    weather_code: int
    is_day: bool = True

    @property
    def condition_text(self) -> str:
        code_map = {
            0: "Clear sky", 1: "Mainly clear", 2: "Partly cloudy", 3: "Overcast",
            45: "Fog", 48: "Depositing rime fog",
            51: "Light drizzle", 53: "Moderate drizzle", 55: "Dense drizzle",
            56: "Light freezing drizzle", 57: "Dense freezing drizzle",
            61: "Slight rain", 63: "Moderate rain", 65: "Heavy rain",
            66: "Light freezing rain", 67: "Heavy freezing rain",
            71: "Slight snow", 73: "Moderate snow", 75: "Heavy snow", 77: "Snow grains",
            80: "Slight rain showers", 81: "Moderate rain showers", 82: "Violent rain showers",
            85: "Slight snow showers", 86: "Heavy snow showers",
            95: "Thunderstorm", 96: "Thunderstorm with hail", 99: "Thunderstorm with heavy hail"
        }
        return code_map.get(self.weather_code, "Unknown")


@dataclass
class Location:
    latitude: float
    longitude: float
    city: str
    country: str


class PetState(Enum):
    IDLE = "idle"
    BLINK = "blink"
    BOUNCE = "bounce"
    RAIN = "rain"
    SNOW = "snow"
    HOT = "hot"
    WINDY = "windy"
    STORM = "storm"


class PetAccessory(Enum):
    NONE = "none"
    SCARF = "scarf"
    UMBRELLA = "umbrella"
    RAINCOAT = "raincoat"
    SUNGLASSES = "sunglasses"
    SUNHAT = "sunhat"
    WINTER_COAT = "winter_coat"


# The pet used to be drawn from fixed-width ASCII/block-character frames
# (█ ▄ ▀ < >) filled in as flat rectangles - readable, but flat and blocky.
# It's now a fully vector-drawn character: a soft rounded body, floppy
# ears, big expressive eyes and a mouth/blush that change with the
# weather, built out of cairo bezier paths instead of a character grid.
# This gives it real detail (highlights, shading, squash-and-stretch)
# at any window size, and each weather state gets its own pose rather
# than a reused body with an icon bolted on.

OUTLINE      = (0.36, 0.27, 0.24)
BODY_DEFAULT = (0.99, 0.93, 0.80)   # warm cream (clear/idle)
BODY_RAIN    = (0.80, 0.86, 0.93)   # pale blue-grey
BODY_SNOW    = (0.90, 0.95, 1.00)   # icy white-blue
BODY_HOT     = (1.00, 0.83, 0.70)   # peachy blush
BODY_STORM   = (0.66, 0.64, 0.72)   # slate grey
BODY_WINDY   = (0.97, 0.90, 0.78)

EAR_INNER = (1.00, 0.74, 0.78)
BLUSH     = (1.00, 0.55, 0.60)
EYE_BLACK = (0.16, 0.13, 0.14)


def _darken(color, amt=0.15):
    return tuple(max(0, ch - amt) for ch in color)


def _body_color_for(state: 'PetState'):
    return {
        PetState.RAIN: BODY_RAIN,
        PetState.SNOW: BODY_SNOW,
        PetState.HOT: BODY_HOT,
        PetState.STORM: BODY_STORM,
        PetState.WINDY: BODY_WINDY,
    }.get(state, BODY_DEFAULT)


def _rounded_rect(cr, x, y, w, h, r):
    """Path a rounded rectangle without needing a real corner-radius API."""
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
    cr.close_path()


def _blob_path(cr, cx, cy, rx, ry):
    """Egg-shaped body: narrower crown, fuller belly - the base silhouette
    every pose is built on."""
    cr.move_to(cx - rx, cy)
    cr.curve_to(cx - rx, cy - ry * 1.02, cx - rx * 0.52, cy - ry * 1.22, cx, cy - ry * 1.22)
    cr.curve_to(cx + rx * 0.52, cy - ry * 1.22, cx + rx, cy - ry * 1.02, cx + rx, cy)
    cr.curve_to(cx + rx, cy + ry * 0.92, cx + rx * 0.62, cy + ry, cx, cy + ry)
    cr.curve_to(cx - rx * 0.62, cy + ry, cx - rx, cy + ry * 0.92, cx - rx, cy)
    cr.close_path()


def _draw_ear(cr, cx, cy, size, tilt, color):
    """One floppy rounded ear. tilt is in radians, 0 = straight up."""
    cr.save()
    cr.translate(cx, cy)
    cr.rotate(tilt)
    cr.move_to(0, 0)
    cr.curve_to(-size * 0.55, -size * 0.3, -size * 0.6, -size * 1.05, 0, -size * 1.35)
    cr.curve_to(size * 0.6, -size * 1.05, size * 0.55, -size * 0.3, 0, 0)
    cr.close_path()
    cr.set_source_rgb(*color)
    cr.fill_preserve()
    cr.set_source_rgb(*OUTLINE)
    cr.set_line_width(2.2)
    cr.stroke()
    cr.save()
    cr.translate(0, -size * 0.55)
    cr.scale(0.45, 0.6)
    cr.arc(0, 0, size * 0.42, 0, 2 * math.pi)
    cr.restore()
    cr.set_source_rgb(*EAR_INNER)
    cr.fill()
    cr.restore()


def _draw_eye(cr, x, y, r, closed, wide, look_dx=0.0):
    if closed:
        cr.set_source_rgb(*OUTLINE)
        cr.set_line_width(r * 0.5)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.move_to(x - r, y)
        cr.curve_to(x - r * 0.4, y + r * 0.7, x + r * 0.4, y + r * 0.7, x + r, y)
        cr.stroke()
        return
    rr = r * (1.18 if wide else 1.0)
    cr.arc(x, y, rr, 0, 2 * math.pi)
    cr.set_source_rgb(*EYE_BLACK)
    cr.fill()
    cr.set_source_rgba(1, 1, 1, 0.95)
    cr.arc(x - rr * 0.32 + look_dx, y - rr * 0.35, rr * 0.32, 0, 2 * math.pi)
    cr.fill()
    cr.set_source_rgba(1, 1, 1, 0.55)
    cr.arc(x + rr * 0.28 + look_dx, y + rr * 0.3, rr * 0.14, 0, 2 * math.pi)
    cr.fill()


def _draw_mouth(cr, cx, y, kind):
    cr.set_source_rgb(*OUTLINE)
    cr.set_line_width(2.0)
    cr.set_line_cap(cairo.LINE_CAP_ROUND)
    if kind == "smile":
        cr.move_to(cx - 6, y)
        cr.curve_to(cx - 3, y + 5, cx + 3, y + 5, cx + 6, y)
        cr.stroke()
    elif kind == "o":
        cr.arc(cx, y + 2, 3.4, 0, 2 * math.pi)
        cr.set_source_rgb(0.55, 0.2, 0.22)
        cr.fill()
    elif kind == "flat":
        cr.move_to(cx - 5, y)
        cr.line_to(cx + 5, y)
        cr.stroke()
    elif kind == "wavy":
        cr.move_to(cx - 6, y)
        cr.curve_to(cx - 3, y - 3, cx - 1, y + 3, cx + 2, y)
        cr.curve_to(cx + 4, y - 3, cx + 5, y + 2, cx + 6, y)
        cr.stroke()
    elif kind == "tongue":
        cr.arc(cx, y + 1, 3.6, 0, math.pi)
        cr.set_source_rgb(0.45, 0.18, 0.2)
        cr.fill()
        cr.set_source_rgb(0.92, 0.45, 0.5)
        cr.move_to(cx - 2.6, y + 3)
        cr.curve_to(cx - 2.6, y + 10, cx + 2.6, y + 10, cx + 2.6, y + 3)
        cr.close_path()
        cr.fill()


def draw_accessory(cr, accessory, cx, band_top, band_bottom, unit):
    """Draw an accessory as vector shapes, sized relative to `unit` (the
    body's horizontal radius) so it stays in proportion with the pet.
    Sunglasses are drawn separately, over the face - see draw_sunglasses()."""
    u = unit
    if accessory == PetAccessory.SCARF:
        cr.set_source_rgb(0.82, 0.27, 0.27)
        _rounded_rect(cr, cx - u * 0.85, band_bottom - u * 0.30, u * 1.7, u * 0.30, u * 0.10)
        cr.fill()
        for fxs in (-1, 1):
            fx = cx + fxs * u * 0.75
            cr.move_to(fx - u * 0.09, band_bottom)
            cr.line_to(fx + u * 0.09, band_bottom)
            cr.line_to(fx + u * 0.05, band_bottom + u * 0.28)
            cr.close_path()
            cr.fill()

    elif accessory == PetAccessory.WINTER_COAT:
        cr.set_source_rgb(0.52, 0.34, 0.20)
        _rounded_rect(cr, cx - u * 1.0, band_bottom - u * 0.55, u * 2.0, u * 0.55, u * 0.18)
        cr.fill()
        cr.set_source_rgb(0.33, 0.20, 0.10)
        cr.set_line_width(2)
        cr.move_to(cx, band_bottom - u * 0.55)
        cr.line_to(cx, band_bottom)
        cr.stroke()
        for bxs in (-1, 1):
            cr.set_source_rgb(0.85, 0.72, 0.45)
            cr.arc(cx + bxs * u * 0.32, band_bottom - u * 0.2, u * 0.06, 0, 2 * math.pi)
            cr.fill()

    elif accessory == PetAccessory.RAINCOAT:
        cr.set_source_rgb(0.95, 0.80, 0.15)
        _rounded_rect(cr, cx - u * 0.95, band_bottom - u * 0.45, u * 1.9, u * 0.45, u * 0.18)
        cr.fill()
        cr.move_to(cx - u * 0.5, band_bottom - u * 0.42)
        cr.curve_to(cx - u * 0.5, band_top, cx + u * 0.5, band_top, cx + u * 0.5, band_bottom - u * 0.42)
        cr.close_path()
        cr.fill()

    elif accessory == PetAccessory.SUNHAT:
        cr.save()
        cr.translate(cx, band_bottom - u * 0.12)
        cr.scale(1, 0.30)
        cr.arc(0, 0, u * 1.05, 0, 2 * math.pi)
        cr.restore()
        cr.set_source_rgb(0.88, 0.72, 0.35)
        cr.fill()
        cr.set_source_rgb(0.74, 0.57, 0.22)
        _rounded_rect(cr, cx - u * 0.42, band_top + u * 0.18, u * 0.84, u * 0.42, u * 0.14)
        cr.fill()
        cr.set_source_rgb(0.55, 0.22, 0.22)
        cr.rectangle(cx - u * 0.42, band_top + u * 0.48, u * 0.84, u * 0.09)
        cr.fill()

    elif accessory == PetAccessory.UMBRELLA:
        cr.set_source_rgb(0.80, 0.24, 0.30)
        cr.move_to(cx - u * 0.85, band_bottom - u * 0.05)
        cr.arc(cx, band_bottom - u * 0.05, u * 0.85, math.pi, 2 * math.pi)
        cr.close_path()
        cr.fill()
        cr.set_source_rgb(0.97, 0.97, 0.95)
        cr.set_line_width(1.3)
        for i in range(1, 4):
            px = cx - u * 0.85 + i * (u * 1.7 / 4)
            cr.move_to(px, band_bottom - u * 0.05)
            cr.line_to(cx, band_top + u * 0.15)
        cr.stroke()
        cr.set_source_rgb(0.42, 0.30, 0.20)
        cr.set_line_width(2.2)
        cr.move_to(cx, band_bottom - u * 0.05)
        cr.line_to(cx, band_bottom + u * 0.55)
        cr.stroke()


def draw_sunglasses(cr, cx, eye_y, unit):
    u = unit
    cr.set_source_rgb(0.08, 0.08, 0.10)
    for sxs in (-1, 1):
        lx = cx + sxs * u * 0.32
        cr.save()
        cr.translate(lx, eye_y)
        _rounded_rect(cr, -u * 0.17, -u * 0.11, u * 0.34, u * 0.22, u * 0.06)
        cr.restore()
        cr.fill()
    cr.set_line_width(u * 0.05)
    cr.move_to(cx - u * 0.06, eye_y)
    cr.line_to(cx + u * 0.06, eye_y)
    cr.stroke()


def draw_pet(cr, state: 'PetState', frame_index: int, accessory: 'PetAccessory', width: int, height: int):
    """Draws the full pet - body, ears, face and (if any) accessory -
    with a pose/expression driven by the current weather state and the
    animation frame. Tuned for a canvas of roughly 140x170."""
    cx = width / 2
    base_cy = height * 0.60
    rx, ry = width * 0.27, height * 0.225

    tilt = 0.0
    dx = dy = 0.0
    sx = sy = 1.0
    eyes_closed = False
    eyes_wide = False
    mouth = "smile"
    ear_tilt = 0.28
    look_dx = 0.0
    t = frame_index

    if state == PetState.IDLE:
        dy = -2.0 if t % 4 in (1, 2) else 0.0
    elif state == PetState.BLINK:
        eyes_closed = True
    elif state == PetState.BOUNCE:
        phase = t % 3
        if phase == 0:
            sx, sy = 1.08, 0.90
        elif phase == 1:
            dy = -14.0
            sx, sy = 0.94, 1.08
        else:
            dy = -4.0
    elif state == PetState.RAIN:
        mouth = "wavy"
        dy = -1.0 if t % 2 else 0.0
    elif state == PetState.SNOW:
        mouth = "wavy"
        tilt = 0.05 if t % 2 == 0 else -0.05
    elif state == PetState.HOT:
        mouth = "tongue"
        eyes_closed = (t % 2 == 1)
        ear_tilt = 0.5
    elif state == PetState.WINDY:
        tilt = 0.10 if t % 2 == 0 else 0.04
        ear_tilt = 0.75
        look_dx = 1.0
    elif state == PetState.STORM:
        eyes_wide = True
        mouth = "o"
        dx = -2.0 if t % 2 == 0 else 2.0
        tilt = -0.04 if t % 2 == 0 else 0.04

    body = _body_color_for(state)
    foot = _darken(body, 0.22)

    cr.save()
    cr.translate(cx + dx, base_cy + dy)
    cr.rotate(tilt)
    cr.scale(sx, sy)

    # feet, drawn first so they peek out from behind the body
    for fx in (-rx * 0.42, rx * 0.42):
        cr.save()
        cr.translate(fx, ry * 0.92)
        cr.scale(1.0, 0.6)
        cr.arc(0, 0, rx * 0.28, 0, 2 * math.pi)
        cr.restore()
        cr.set_source_rgb(*foot)
        cr.fill_preserve()
        cr.set_source_rgb(*OUTLINE)
        cr.set_line_width(2.0)
        cr.stroke()

    # ears, tucked behind the top of the head
    _draw_ear(cr, -rx * 0.5, -ry * 0.85, rx * 0.55, -ear_tilt, body)
    _draw_ear(cr, rx * 0.5, -ry * 0.85, rx * 0.55, ear_tilt, body)

    # body
    _blob_path(cr, 0, 0, rx, ry)
    cr.set_source_rgb(*body)
    cr.fill_preserve()
    cr.set_source_rgb(*OUTLINE)
    cr.set_line_width(2.6)
    cr.stroke()

    # soft belly highlight
    cr.save()
    cr.translate(0, ry * 0.35)
    cr.scale(1.0, 0.62)
    cr.arc(0, 0, rx * 0.55, 0, 2 * math.pi)
    cr.restore()
    cr.set_source_rgba(1, 1, 1, 0.35)
    cr.fill()

    # blush
    for bxs in (-1, 1):
        cr.save()
        cr.translate(bxs * rx * 0.52, -ry * 0.02)
        cr.scale(1.0, 0.65)
        cr.arc(0, 0, rx * 0.16, 0, 2 * math.pi)
        cr.restore()
        cr.set_source_rgba(*BLUSH, 0.55)
        cr.fill()

    # eyes
    eye_y = -ry * 0.12
    eye_r = rx * 0.15
    _draw_eye(cr, -rx * 0.32, eye_y, eye_r, eyes_closed, eyes_wide, look_dx)
    _draw_eye(cr, rx * 0.32, eye_y, eye_r, eyes_closed, eyes_wide, look_dx)

    # mouth
    _draw_mouth(cr, 0, ry * 0.22, mouth)

    if accessory == PetAccessory.SUNGLASSES:
        draw_sunglasses(cr, 0, eye_y, rx)

    cr.restore()

    if accessory not in (PetAccessory.NONE, PetAccessory.SUNGLASSES):
        # scarves/coats sit low, right at the hairline (this body has no
        # separate neck); hats and the umbrella sit above the ear tips.
        if accessory in (PetAccessory.SCARF, PetAccessory.WINTER_COAT):
            band_bottom = base_cy - ry * 1.05
        else:
            band_bottom = base_cy - ry * 1.55
        draw_accessory(cr, accessory, cx, 2, band_bottom, rx)


def draw_state_icon(cr, state, frame_index, x, y):
    """Small vector weather icon drawn in the corner - replaces the
    emoji that used to be appended to the pet's frame text."""
    if state == PetState.RAIN:
        color = (0.35, 0.65, 0.95)
        offsets = [(0, 0), (6, 4)] if frame_index == 0 else [(0, 3), (6, 7)]
        for dx, dy in offsets:
            cr.move_to(x + dx, y + dy)
            cr.curve_to(x + dx - 3, y + dy + 5, x + dx - 3, y + dy + 9, x + dx, y + dy + 10)
            cr.curve_to(x + dx + 3, y + dy + 9, x + dx + 3, y + dy + 5, x + dx, y + dy)
            cr.close_path()
            cr.set_source_rgb(*color)
            cr.fill()

    elif state == PetState.SNOW:
        cr.set_source_rgb(0.85, 0.9, 1.0)
        cx_, cy_ = x + 6, y + 6
        r = 6
        for i in range(6):
            angle = i * math.pi / 3 + (0.3 if frame_index else 0)
            cr.move_to(cx_, cy_)
            cr.line_to(cx_ + r * math.cos(angle), cy_ + r * math.sin(angle))
        cr.set_line_width(1.4)
        cr.stroke()

    elif state == PetState.HOT:
        if frame_index == 0:
            cr.set_source_rgb(1.0, 0.75, 0.2)
            cr.arc(x + 6, y + 6, 4.5, 0, 2 * math.pi)
            cr.fill()
            for i in range(8):
                angle = i * math.pi / 4
                cr.move_to(x + 6 + 6 * math.cos(angle), y + 6 + 6 * math.sin(angle))
                cr.line_to(x + 6 + 10 * math.cos(angle), y + 6 + 10 * math.sin(angle))
            cr.set_line_width(1.3)
            cr.stroke()
        else:
            cr.set_source_rgb(0.4, 0.7, 1.0)
            cr.move_to(x + 6, y)
            cr.curve_to(x + 2, y + 7, x + 2, y + 11, x + 6, y + 13)
            cr.curve_to(x + 10, y + 11, x + 10, y + 7, x + 6, y)
            cr.close_path()
            cr.fill()

    elif state == PetState.WINDY:
        cr.set_source_rgba(0.8, 0.85, 0.9, 0.9)
        cr.set_line_width(1.4)
        for yy in (y, y + 5, y + 10):
            cr.move_to(x, yy)
            cr.curve_to(x + 5, yy - 4, x + 9, yy + 4, x + 15, yy)
        cr.stroke()

    elif state == PetState.STORM:
        cr.set_source_rgb(1.0, 0.9, 0.3)
        cr.move_to(x + 8, y)
        cr.line_to(x + 2, y + 8)
        cr.line_to(x + 7, y + 8)
        cr.line_to(x + 1, y + 17)
        cr.line_to(x + 11, y + 7)
        cr.line_to(x + 7, y + 7)
        cr.line_to(x + 11, y)
        cr.close_path()
        cr.fill()


class WeatherService:
    OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"
    GEOLOCATION_URL = "http://ip-api.com/json/"

    def __init__(self):
        self.cache_file = os.path.expanduser("~/.cache/weather_pet/weather_cache.json")
        self.config_file = os.path.expanduser("~/.config/weather_pet/config.json")
        os.makedirs(os.path.dirname(self.cache_file), exist_ok=True)
        os.makedirs(os.path.dirname(self.config_file), exist_ok=True)

    def get_location(self) -> Location:
        config = self._load_config()
        if config and config.get("manual_city"):
            return self._geocode_city(config["manual_city"])
        return self._get_ip_location()

    def _get_ip_location(self) -> Location:
        try:
            resp = requests.get(self.GEOLOCATION_URL, timeout=5)
            data = resp.json()
            if data.get("status") == "success":
                return Location(
                    latitude=data["lat"],
                    longitude=data["lon"],
                    city=data.get("city", "Unknown"),
                    country=data.get("country", "Unknown")
                )
        except Exception:
            pass
        return Location(51.5074, -0.1278, "London", "UK")

    def _geocode_city(self, city: str) -> Location:
        try:
            url = "https://geocoding-api.open-meteo.com/v1/search"
            resp = requests.get(url, params={"name": city, "count": 1}, timeout=5)
            data = resp.json()
            if data.get("results"):
                r = data["results"][0]
                return Location(
                    latitude=r["latitude"],
                    longitude=r["longitude"],
                    city=r.get("name", city),
                    country=r.get("country", "")
                )
        except Exception:
            pass
        return Location(51.5074, -0.1278, city, "")

    def fetch_weather(self, location: Location) -> Optional[WeatherData]:
        try:
            params = {
                "latitude": location.latitude,
                "longitude": location.longitude,
                "current": "temperature_2m,precipitation_probability,uv_index,wind_speed_10m,weather_code,is_day",
                "timezone": "auto"
            }
            resp = requests.get(self.OPEN_METEO_URL, params=params, timeout=10)
            data = resp.json()
            current = data.get("current", {})
            return WeatherData(
                temperature=current.get("temperature_2m", 0),
                precipitation_probability=current.get("precipitation_probability", 0),
                uv_index=current.get("uv_index", 0),
                wind_speed=current.get("wind_speed_10m", 0),
                weather_code=current.get("weather_code", 0),
                is_day=current.get("is_day", 1) == 1
            )
        except Exception as e:
            print(f"Weather fetch error: {e}")
            return self._load_cached_weather()

    def _load_cached_weather(self) -> Optional[WeatherData]:
        try:
            with open(self.cache_file, 'r') as f:
                data = json.load(f)
                return WeatherData(**data)
        except Exception:
            return None

    def cache_weather(self, weather: WeatherData):
        try:
            with open(self.cache_file, 'w') as f:
                json.dump({
                    "temperature": weather.temperature,
                    "precipitation_probability": weather.precipitation_probability,
                    "uv_index": weather.uv_index,
                    "wind_speed": weather.wind_speed,
                    "weather_code": weather.weather_code,
                    "is_day": weather.is_day
                }, f)
        except Exception:
            pass

    def _load_config(self) -> Optional[Dict]:
        try:
            with open(self.config_file, 'r') as f:
                return json.load(f)
        except Exception:
            return None

    def save_config(self, manual_city: Optional[str] = None):
        config = {"manual_city": manual_city}
        try:
            with open(self.config_file, 'w') as f:
                json.dump(config, f)
        except Exception:
            pass


class PixelPetWidget(Gtk.DrawingArea):
    def __init__(self, weather_service: WeatherService):
        super().__init__()
        self.weather_service = weather_service
        self.weather_data: Optional[WeatherData] = None
        self.location: Optional[Location] = None
        self.current_state = PetState.IDLE
        self.current_accessory = PetAccessory.NONE
        self.frame_index = 0
        self.animation_timer = 0
        self.blink_timer = 0
        self.set_content_width(130)
        self.set_content_height(145)
        self.set_draw_func(self.on_draw)
        GLib.timeout_add(200, self.on_animation_tick)
        GLib.timeout_add(180000, self.update_weather)

    def on_animation_tick(self):
        self.animation_timer += 1
        self.blink_timer += 1

        if self.blink_timer >= 15:
            self.current_state = PetState.BLINK
            self.frame_index = (self.frame_index + 1) % 2
            if self.blink_timer >= 17:
                self.blink_timer = 0
                self.current_state = self._get_weather_state()
        elif self.animation_timer % 10 == 0:
            self.frame_index = (self.frame_index + 1) % 4

        self.queue_draw()
        return True

    def _get_weather_state(self) -> PetState:
        if not self.weather_data:
            return PetState.IDLE

        w = self.weather_data
        if w.weather_code in (95, 96, 99):
            return PetState.STORM
        if w.weather_code in (61, 63, 65, 66, 67, 80, 81, 82) or w.precipitation_probability > 40:
            return PetState.RAIN
        if w.weather_code in (71, 73, 75, 77, 85, 86):
            return PetState.SNOW
        if w.temperature > 28 or w.uv_index > 7:
            return PetState.HOT
        if w.wind_speed > 20:
            return PetState.WINDY
        if self.animation_timer % 30 < 25:
            return PetState.IDLE
        return PetState.BOUNCE

    def _get_accessory(self) -> PetAccessory:
        if not self.weather_data:
            return PetAccessory.NONE

        w = self.weather_data
        if w.temperature < 10:
            return PetAccessory.WINTER_COAT if w.temperature < 5 else PetAccessory.SCARF
        if w.weather_code in (61, 63, 65, 66, 67, 80, 81, 82) or w.precipitation_probability > 40:
            return PetAccessory.UMBRELLA if w.precipitation_probability < 70 else PetAccessory.RAINCOAT
        if w.uv_index > 6 or (w.weather_code in (0, 1) and w.temperature > 22):
            return PetAccessory.SUNHAT if w.uv_index > 8 else PetAccessory.SUNGLASSES
        return PetAccessory.NONE

    def update_weather(self):
        def fetch():
            self.location = self.weather_service.get_location()
            weather = self.weather_service.fetch_weather(self.location)
            if weather:
                self.weather_service.cache_weather(weather)
                GLib.idle_add(self._on_weather_received, weather)

        Thread(target=fetch, daemon=True).start()
        return True

    def _on_weather_received(self, weather: WeatherData):
        self.weather_data = weather
        self.current_state = self._get_weather_state()
        self.current_accessory = self._get_accessory()
        self.queue_draw()

    def on_draw(self, area: Gtk.DrawingArea, cr: cairo.Context, width: int, height: int):
        cr.set_source_rgba(0, 0, 0, 0)
        cr.paint()

        draw_pet(cr, self.current_state, self.frame_index, self.current_accessory, width, height)

        if self.current_state in (PetState.RAIN, PetState.SNOW, PetState.HOT,
                                   PetState.WINDY, PetState.STORM):
            draw_state_icon(cr, self.current_state, self.frame_index % 2, width - 22, 4)


class WeatherDialog(Gtk.Window):
    """Simple dialog window for showing weather info - more reliable than Popover in GTK4"""
    def __init__(self, parent_window, weather_service, pet_widget):
        super().__init__()
        self.weather_service = weather_service
        self.pet_widget = pet_widget
        self.set_title("Weather Pet - Outfit Recommendation")
        self.set_default_size(320, 280)
        self.set_resizable(False)
        self.set_transient_for(parent_window)
        self.set_modal(False)
        self.set_destroy_with_parent(False)
        # CSS class for solid dark background (not transparent like main window)
        self.add_css_class("weather-dialog")
        # Hide on close instead of destroying - prevents "shown after destroyed" warnings
        self.connect("close-request", self._on_close_request)
        self._build_ui()

    def _on_close_request(self, window):
        window.hide()
        return True

    def _build_ui(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.set_margin_top(12)
        box.set_margin_bottom(12)
        box.set_margin_start(12)
        box.set_margin_end(12)
        self.set_child(box)

        self.temp_label = Gtk.Label()
        self.temp_label.set_markup("<span size='x-large' weight='bold'>--°C</span>")
        self.temp_label.set_halign(Gtk.Align.CENTER)
        box.append(self.temp_label)

        self.condition_label = Gtk.Label()
        self.condition_label.set_halign(Gtk.Align.CENTER)
        box.append(self.condition_label)

        close_btn = Gtk.Button(label="Close")
        close_btn.connect("clicked", lambda _: self.close())
        box.append(close_btn)

    def update_display(self, weather: WeatherData, location: Location):
        self.temp_label.set_markup(f"<span size='x-large' weight='bold'>{weather.temperature:.0f}°C</span>")
        self.condition_label.set_text(weather.condition_text)


# Keep WeatherPopover class for backward compatibility but use WeatherDialog instead
class WeatherPopover(WeatherDialog):
    """Deprecated - use WeatherDialog instead"""
    def __init__(self, parent, weather_service, widget):
        # parent here is the pet_widget, need to get the actual window
        super().__init__(parent.get_root() if hasattr(parent, 'get_root') else parent,
                         weather_service, widget)

    def popup(self):
        """Show the dialog instead of popup"""
        self.update_display(self.pet_widget.weather_data, self.pet_widget.location)
        self.present()


class SettingsDialog(Gtk.Dialog):
    def __init__(self, parent: Gtk.Window, weather_service: WeatherService, pet_widget: PixelPetWidget):
        super().__init__()
        self.set_title("Weather Pet Settings")
        self.set_transient_for(parent)
        self.set_modal(True)
        self.set_default_size(350, 200)
        self.weather_service = weather_service
        self.pet_widget = pet_widget

        content = self.get_content_area()
        content.set_margin_top(16)
        content.set_margin_bottom(16)
        content.set_margin_start(16)
        content.set_margin_end(16)
        content.set_spacing(12)

        config = weather_service._load_config() or {}
        current_city = config.get("manual_city", "")

        label = Gtk.Label(label="Enter city name for manual location (leave empty for auto IP detection):")
        label.set_wrap(True)
        label.set_halign(Gtk.Align.START)
        content.append(label)

        self.city_entry = Gtk.Entry()
        self.city_entry.set_text(current_city)
        self.city_entry.set_placeholder_text("e.g., Tokyo, New York, London")
        content.append(self.city_entry)

        self.add_button("Cancel", Gtk.ResponseType.CANCEL)
        self.add_button("Save", Gtk.ResponseType.OK)
        self.connect("response", self.on_response)
        self.present()

    def on_response(self, dialog, response):
        if response == Gtk.ResponseType.OK:
            city = self.city_entry.get_text().strip()
            self.weather_service.save_config(city if city else None)
            self.pet_widget.update_weather()
        dialog.destroy()


class WeatherPetApp(Gtk.Application):
    def __init__(self):
        super().__init__(application_id="com.weatherpet.widget", flags=Gio.ApplicationFlags.FLAGS_NONE)
        self.weather_service = WeatherService()
        self.pet_widget: Optional[PixelPetWidget] = None
        self.popover: Optional[WeatherPopover] = None
        self.indicator: Optional[AppIndicator3.Indicator] = None
        self.window: Optional[Gtk.Window] = None

    def do_activate(self):
        self._setup_window()
        self._setup_indicator()
        self._apply_css()
        self.pet_widget.update_weather()

    def _setup_window(self):
        self.window = Gtk.ApplicationWindow(application=self)
        self.window.set_title("Weather Pet")
        self.window.set_default_size(150, 165)
        # Keep window decorated but remove titlebar for compact look
        self.window.set_decorated(False)
        self.window.set_resizable(False)
        self.window.set_focus_visible(False)
        self.window.set_can_focus(True)
        # CSS class for transparent background
        self.window.add_css_class("app-window")

        # GTK4: all window hints and positioning via surface after realize
        def on_realize(window):
            surface = window.get_surface()
            if surface:
                # Try to set keep_above (X11-specific, may not exist on Wayland)
                try:
                    surface.set_keep_above(True)
                except (AttributeError, Exception):
                    pass

                # Position at top-right of primary monitor
                display = Gdk.Display.get_default()
                monitor = display.get_primary_monitor()
                if not monitor:
                    monitors = display.get_monitors()
                    if monitors.get_n_items() > 0:
                        monitor = monitors.get_item(0)
                if monitor:
                    geometry = monitor.get_geometry()
                    try:
                        surface.move(geometry.width - 170, 20)
                    except (AttributeError, Exception):
                        pass  # Wayland blocks client positioning

        self.window.connect("realize", on_realize)
        # Prevent window from being deleted when closed - hide instead
        self.window.connect("close-request", self.on_close_request)

        self.pet_widget = PixelPetWidget(self.weather_service)
        self.window.set_child(self.pet_widget)

        # Create popover lazily when needed (after window is realized)
        self.popover = None

        gesture = Gtk.GestureClick.new()
        gesture.connect("released", self.on_click)
        self.pet_widget.add_controller(gesture)

        self.window.present()

        # Re-present after a short delay to ensure visibility
        GLib.timeout_add(500, self._keep_visible)

        # Periodic check to ensure window stays visible
        GLib.timeout_add_seconds(5, self._periodic_check)

    def _periodic_check(self):
        """Periodically ensure window stays visible"""
        if self.window and not self.window.get_visible():
            self.window.present()
        return True  # Keep running

    def _keep_visible(self):
        """Ensure window stays visible - some WMs auto-hide unfocused windows"""
        if self.window and not self.window.get_visible():
            self.window.present()
        return False  # Run once

    def on_close_request(self, window):
        # Hide window instead of closing it - keep app running
        window.hide()
        return True  # Prevent default close behavior

    def _setup_indicator(self):
        if not HAS_APP_INDICATOR:
            print("Note: System tray indicator unavailable (GTK4 incompatible).")
            print("      The floating pet window will still appear at top-right of your screen.")
            print("      To quit the app, use 'pkill -f weather-pet' or the system tray if available.")
            return
        try:
            self.indicator = AppIndicator3.Indicator.new(
                "weather-pet",
                "weather-clear-symbolic",
                AppIndicator3.IndicatorCategory.SYSTEM_SERVICES
            )
            self.indicator.set_status(AppIndicator3.IndicatorStatus.ACTIVE)

            menu = Gtk.Menu()
            show_item = Gtk.MenuItem(label="Show Pet")
            show_item.connect("activate", lambda _: self.window.present())
            menu.append(show_item)

            refresh_item = Gtk.MenuItem(label="Refresh Weather")
            refresh_item.connect("activate", lambda _: self.pet_widget.update_weather())
            menu.append(refresh_item)

            quit_item = Gtk.MenuItem(label="Quit")
            quit_item.connect("activate", lambda _: self.quit())
            menu.append(quit_item)

            menu.show_all()
            self.indicator.set_menu(menu)
        except Exception as e:
            print(f"Indicator not available: {e}")

    def _apply_css(self):
            css = """
            /* Main pet window - transparent background */
            window.app-window {
                background-color: transparent;
            }
            drawingarea {
                background-color: transparent;
            }
            /* Dialog - monochrome dark */
            .weather-dialog {
                background-color: #1a1a1a;
                border-radius: 8px;
                border: 1px solid #333;
            }
            label {
                color: #fff;
            }
            button {
                background-color: #2a2a2a;
                color: #fff;
                border: 1px solid #444;
                border-radius: 4px;
                padding: 8px 16px;
            }
            button:hover {
                background-color: #3a3a3a;
                border-color: #555;
            }
            button:active {
                background-color: #1a1a1a;
            }
            entry {
                background-color: #1a1a1a;
                color: #fff;
                border: 1px solid #444;
                border-radius: 4px;
                padding: 8px;
            }
            separator {
                color: #333;
            }
            """
            provider = Gtk.CssProvider()
            provider.load_from_data(css.encode())
            display = Gdk.Display.get_default()
            Gtk.StyleContext.add_provider_for_display(display, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

    def on_click(self, gesture, n_press, x, y):
        if not self.weather_data:
            return
        if self.popover is None:
            self.popover = WeatherPopover(self.pet_widget, self.weather_service, self.pet_widget)
        self.popover.update_display(self.pet_widget.weather_data, self.pet_widget.location)
        self.popover.popup()

    @property
    def weather_data(self):
        return self.pet_widget.weather_data if self.pet_widget else None


def _ensure_xwayland():
    """Wayland compositors disallow client-side window positioning by
    protocol design - there's no fixing that from inside GTK. The best
    available workaround is running under XWayland (GDK_BACKEND=x11),
    where positioning is at least *possible* (some compositors still
    ignore it). This used to only happen if you launched through
    weather-pet-launcher; running the script directly skipped it
    entirely. Re-exec unconditionally so it applies no matter how the
    app is started. For guaranteed native-Wayland positioning, install
    gtk4-layer-shell instead - see README.
    """
    if os.environ.get("XDG_SESSION_TYPE") == "wayland" and os.environ.get("GDK_BACKEND") != "x11":
        os.environ["GDK_BACKEND"] = "x11"
        os.execvpe(sys.executable, [sys.executable] + sys.argv, os.environ)


def main():
    _ensure_xwayland()
    app = WeatherPetApp()
    return app.run(sys.argv)


if __name__ == "__main__":
    main()
