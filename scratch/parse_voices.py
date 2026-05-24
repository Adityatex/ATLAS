import json

with open("scratch/voices.json", "r", encoding="utf-8") as f:
    voices = json.load(f)

print("All en_GB voices:")
for voice_id, details in voices.items():
    if details['language']['code'] == 'en_GB':
         print(f"{voice_id}: {details['name']} ({details.get('quality', 'unknown')})")
