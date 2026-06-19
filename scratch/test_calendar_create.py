from core.tools.calendar_agent import CalendarAgent

def test():
    agent = CalendarAgent()
    data = {
        'action': 'create_event',
        'summary': 'South Korea vs Mexico match',
        'date': 'tomorrow',
        'time': '6:30 am',
        'duration_minutes': None,
        'attendees': None,
        'recurrence': None
    }
    print("Testing CalendarAgent._create_event with null values...")
    result = agent.run_command("Schedule South Korea vs Mexico", confirmed=False, data_override=data)
    print(f"Result OK: {result.ok}")
    print(f"User Message: {result.user_message}")
    print(f"Requires Confirmation: {result.requires_confirmation}")

if __name__ == "__main__":
    test()
