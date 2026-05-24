import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.tools.desktop_agent import DesktopToolWrapper


agent = DesktopToolWrapper()

examples = [
    "Open calculator",
    "Set volume to 30 percent",
    "Press copy",
    "Press paste",
    "Create folder named desktop-test",
    "Delete file named scratch/test.txt",
    "Launch workflow quick note",
]

for command in examples:
    print(f"\n--- {command} ---")
    result = agent.run_command(command)
    print(result)
