import datetime
from core.tools.calendar_agent import CalendarAgent

def test():
    agent = CalendarAgent()
    try:
        dt = agent._build_datetime("tomorrow", "6:30 am")
        print(f"Success! Result: {dt}")
    except Exception as e:
        import traceback
        print("Failed with exception:")
        traceback.print_exc()

if __name__ == "__main__":
    test()
