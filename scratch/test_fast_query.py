import os
import sys

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from core.tools.fast_query import FastQueryHandler


def build_handler():
    handler = FastQueryHandler()
    handler._answer_weather = lambda text: "Weather stub"
    handler._answer_instant_fact = lambda text: "Fact stub"
    handler._fallback_llm_answer = lambda text: "LLM stub"
    return handler


def test_weather_routes_to_fast_weather():
    handler = build_handler()
    assert handler.handle("What's the weather today in Greater Noida?") == "Weather stub"
    assert handler.handle("What are the humidity levels in Greater Noida, India?") == "Weather stub"
    assert handler.handle("humidity Greater Noida India") == "Weather stub"
    assert handler.handle("temperature in Delhi") == "Weather stub"


def test_calculation_answer():
    handler = build_handler()
    assert handler.handle("Calculate 12 times 8") == "The answer is 96."


def test_system_status_answer():
    handler = build_handler()
    result = handler.handle("What is the system status?")
    assert "System status:" in result


def test_non_fast_query_returns_none():
    # Factual queries should return None, letting the main pipeline route to the LLM Brain
    handler = build_handler()
    assert handler.handle("Who is Ada Lovelace?") is None


if __name__ == "__main__":
    for test in (
        test_weather_routes_to_fast_weather,
        test_calculation_answer,
        test_system_status_answer,
        test_non_fast_query_returns_none,
    ):
        test()
        print(f"{test.__name__}: PASS")
