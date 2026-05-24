import datetime
import subprocess
import re
from pathlib import Path

from core.logger import logger


class FastQueryHandler:
    def __init__(self):
        pass

    def handle(self, text):
        if not text or not text.strip():
            return ""

        text = text.strip().lower()

        if any(w in text for w in ["weather", "temperature", "humidity", "rain", "wind", "forecast"]):
            return self._answer_weather(text)

        if re.search(r"\b(time|clock)\b", text):
            return self._answer_time()

        if re.search(r"\b(date|day)\b", text) or "today's date" in text:
            return self._answer_date()

        if any(text.startswith(p) for p in ["calculate", "what is", "what's", "whats"]) and any(c.isdigit() for c in text):
            result = self._calculate(text)
            if result:
                return result

        if re.search(r"\d+\s*(?:[+\-*/x×÷]|plus|minus|times|by|into|over|divided\s+by|multiplied\s+by)\s*\d+", text):
            result = self._calculate(text)
            if result:
                return result

        if "convert" in text:
            result = self._convert(text)
            if result:
                return result

        if any(w in text for w in ["system status", "cpu", "memory", "ram", "disk", "battery"]):
            return self._system_status(text)

        return None

    def _answer_weather(self, text):
        try:
            import requests
            # Match with prepositions first (e.g. weather in Delhi, humidity for London)
            m = re.search(r"(?:weather|temperature|humidity|rain|wind|forecast)\s+(?:in|at|for)\s+(.+?)(?:\?|\s*$)", text, re.IGNORECASE)
            if not m:
                # Match without prepositions but ignore time/non-location terms (e.g. humidity Greater Noida India)
                m = re.search(r"(?:weather|temperature|humidity|rain|wind|forecast)\s+(?!today|tomorrow|now|currently|this|like|levels?)(.+?)(?:\?|\s*$)", text, re.IGNORECASE)
            location = m.group(1).strip() if m else "Greater Noida"

            try:
                geo = requests.get(
                    "https://geocoding-api.open-meteo.com/v1/search",
                    params={"name": location, "count": 1},
                    timeout=5,
                )
                geo.raise_for_status()
                geo_data = geo.json()
                if not geo_data.get("results"):
                    words = location.split()
                    for i in range(len(words) - 1, 0, -1):
                        shorter = " ".join(words[:i])
                        geo = requests.get(
                            "https://geocoding-api.open-meteo.com/v1/search",
                            params={"name": shorter, "count": 1},
                            timeout=5,
                        )
                        geo.raise_for_status()
                        geo_data = geo.json()
                        if geo_data.get("results"):
                            break

                if geo_data.get("results"):
                    lat = geo_data["results"][0]["latitude"]
                    lon = geo_data["results"][0]["longitude"]
                    city = geo_data["results"][0].get("name", location)
                    country = geo_data["results"][0].get("country", "")
                else:
                    return f"I couldn't find a location named {location}."
            except Exception:
                return f"I had trouble finding coordinates for {location}."

            try:
                w = requests.get(
                    "https://api.open-meteo.com/v1/forecast",
                    params={
                        "latitude": lat,
                        "longitude": lon,
                        "current": ["temperature_2m", "relative_humidity_2m", "apparent_temperature", "weather_code", "wind_speed_10m"],
                        "timezone": "auto",
                    },
                    timeout=5,
                )
                w.raise_for_status()
                data = w.json().get("current", {})

                temp = data.get("temperature_2m", "?")
                feels_like = data.get("apparent_temperature", "?")
                humidity = data.get("relative_humidity_2m", "?")
                wind = data.get("wind_speed_10m", "?")
                weather_code = data.get("weather_code", 0)

                conditions = {
                    0: "Clear sky", 1: "Mainly clear", 2: "Partly cloudy", 3: "Overcast",
                    45: "Foggy", 48: "Depositing rime fog",
                    51: "Light drizzle", 53: "Moderate drizzle", 55: "Dense drizzle",
                    61: "Slight rain", 63: "Moderate rain", 65: "Heavy rain",
                    71: "Slight snow", 73: "Moderate snow", 75: "Heavy snow",
                    80: "Slight rain showers", 81: "Moderate rain showers", 82: "Violent rain showers",
                    95: "Thunderstorm", 96: "Thunderstorm with slight hail", 99: "Thunderstorm with heavy hail",
                }
                condition = conditions.get(weather_code, "Unknown")

                return (
                    f"In {city}, {country}, it's currently {temp} degrees Celsius, "
                    f"feels like {feels_like}. Condition: {condition}. "
                    f"Humidity is {humidity} percent, wind speed {wind} kilometers per hour."
                )

            except Exception:
                return f"I couldn't retrieve the weather for {city}."

        except ImportError:
            return "I need the requests library to check weather."

    def _answer_time(self, text=None):
        now = datetime.datetime.now()
        return f"The current time is {now.strftime('%I:%M %p').lstrip('0')}."

    def _answer_date(self, text=None):
        now = datetime.datetime.now()
        return f"Today is {now.strftime('%A, %B %d, %Y')}."

    def _calculate(self, text):
        text = text.replace("calculate", "").replace("what is", "").replace("what's", "").replace("whats", "").replace("=", "").strip()
        text = text.replace("multiplied by", "*").replace("times", "*").replace("x", "*")
        text = text.replace(" into ", "*")
        text = text.replace("divided by", "/").replace("over", "/")
        text = text.replace(" by ", "/")
        text = text.replace("plus", "+").replace("add", "+")
        text = text.replace("minus", "-").replace("subtract", "-")
        text = re.sub(r"[^0-9+\-*/().%\s]", "", text)
        text = text.strip()
        if not text:
            return None
        try:
            result = eval(text, {"__builtins__": {}}, {})
            if isinstance(result, float):
                result = round(result, 4)
                if result.is_integer():
                    result = int(result)
            return f"The answer is {result}."
        except Exception:
            return None

    def _convert(self, text):
        patterns = [
            (r"(\d+)\s*(?:usd|dollars?)\s*(?:to|in|->)\s*(?:inr|rupees?)", lambda m: f"{m.group(1)} USD is approximately {int(m.group(1)) * 85} INR."),
            (r"(\d+)\s*(?:inr|rupees?)\s*(?:to|in|->)\s*(?:usd|dollars?)", lambda m: f"{m.group(1)} INR is approximately {float(m.group(1)) / 85:.2f} USD."),
            (r"(\d+)\s*(?:c|°c|celsius)\s*(?:to|in|->)\s*(?:f|°f|fahrenheit)", lambda m: f"{m.group(1)}°C is {int(m.group(1)) * 9 // 5 + 32}°F."),
            (r"(\d+)\s*(?:f|°f|fahrenheit)\s*(?:to|in|->)\s*(?:c|°c|celsius)", lambda m: f"{m.group(1)}°F is {(int(m.group(1)) - 32) * 5 // 9}°C."),
            (r"(\d+)\s*(?:km|kilometers?)\s*(?:to|in|->)\s*(?:m|miles?)", lambda m: f"{m.group(1)} km is {float(m.group(1)) * 0.621371:.2f} miles."),
            (r"(\d+)\s*(?:m|miles?)\s*(?:to|in|->)\s*(?:km|kilometers?)", lambda m: f"{m.group(1)} miles is {float(m.group(1)) * 1.60934:.2f} km."),
            (r"(\d+)\s*(?:kg|kilograms?)\s*(?:to|in|->)\s*(?:lbs|pounds?)", lambda m: f"{m.group(1)} kg is {float(m.group(1)) * 2.20462:.2f} pounds."),
            (r"(\d+)\s*(?:lbs|pounds?)\s*(?:to|in|->)\s*(?:kg|kilograms?)", lambda m: f"{m.group(1)} pounds is {float(m.group(1)) / 2.20462:.2f} kg."),
        ]
        text_lower = text.lower()
        for pat, handler in patterns:
            m = re.search(pat, text_lower)
            if m:
                return handler(m)
        return None

    def _system_status(self, text):
        try:
            import psutil
            cpu = psutil.cpu_percent(interval=0.5)
            memory = psutil.virtual_memory()
            disk = psutil.disk_usage("/")
            parts = []

            if "system status" in text.lower():
                pass
            elif "cpu" in text.lower() or "system" in text.lower():
                parts.append(f"CPU usage is at {cpu} percent.")
            if any(w in text.lower() for w in ["memory", "ram"]):
                parts.append(f"RAM is at {memory.percent} percent, {memory.used // (1024**3)} of {memory.total // (1024**3)} gigabytes used.")
            if any(w in text.lower() for w in ["disk", "storage"]):
                parts.append(f"Disk is at {disk.percent} percent, {disk.used // (1024**3)} of {disk.total // (1024**3)} gigabytes used.")

            if not parts:
                parts.append(f"System status: CPU {cpu}%, RAM {memory.percent}%, Disk {disk.percent}%.")

            return " ".join(parts)

        except ImportError:
            return "System status requires the psutil library."

    def _fast_fact(self, text):
        topics = {
            "capital of": lambda: None,
        }
        return None
